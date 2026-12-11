from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..ai import image as comfy
from ..ai import llm as L
from ..ai import stt, tts
from ..core.config import get_settings
from ..core.errors import AppError
from ..core.logging import redact
from ..db.models import AppLog, Asset, BrandKit, CalendarEntry, ContentDraft, ExportRecord, Generation, Job, ModelRecord, Project, now
from ..db.session import get_db
from ..jobs.bus import bus
from ..jobs.manager import manager
from ..services import backup, hardware, prefs, resources, storage
from .common import to_dict

router = APIRouter()
VERSION = "1.0.0"


@router.get("/health")
def health():
    return {"ok": True, "version": VERSION}


@router.get("/system/hardware")
def get_hardware():
    p = hardware.profile()
    p["tools"]["ollama"] = bool(L.ollama_models())
    p["tools"]["comfyui"] = comfy.is_up()
    p["tools"]["piper"] = p["tools"]["piper"] or tts.engine_cmd() is not None
    p["engines"] = L.engines_status()
    p["resources"] = resources.manager.status()
    p["nvenc"] = None
    return p


@router.get("/system/live")
def live():
    return {**hardware.live(), **resources.manager.status()}


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db)):
    def rows(q, n):
        return [to_dict(r) for r in q.limit(n).all()]

    models = db.query(ModelRecord).all()
    by_task = {}
    for m in models:
        by_task.setdefault(m.task, []).append({"id": m.id, "name": m.name, "default": m.is_default, "status": m.status})
    start = now()
    return {
        "projects": rows(db.query(Project).order_by(Project.updated_at.desc()), 6),
        "generations": rows(db.query(Generation).order_by(Generation.id.desc()), 6),
        "jobs": rows(db.query(Job).order_by(Job.id.desc()), 8),
        "drafts": rows(db.query(ContentDraft).order_by(ContentDraft.updated_at.desc()), 6),
        "exports": [to_dict(a) for a in db.query(Asset).filter(Asset.origin == "export", Asset.deleted == False).order_by(Asset.id.desc()).limit(6).all()],  # noqa: E712
        "calendar": rows(db.query(CalendarEntry).filter(CalendarEntry.planned_at >= start.replace(hour=0, minute=0, second=0)).order_by(CalendarEntry.planned_at), 8),
        "models_by_task": by_task,
        "storage": storage.storage_usage(db),
        "favorite_tools": prefs.get("favorite_tools", db),
        "activity": _activity(db),
        "counts": {"projects": db.query(func.count(Project.id)).scalar(), "assets": db.query(func.count(Asset.id)).filter(Asset.deleted == False).scalar(), "drafts": db.query(func.count(ContentDraft.id)).scalar()},  # noqa: E712
    }


def _activity(db: Session) -> list[dict]:
    ev = []
    for p in db.query(Project).order_by(Project.updated_at.desc()).limit(6):
        ev.append({"at": p.updated_at.isoformat(), "text": f"Project “{p.name}” updated", "link": f"/projects/{p.id}"})
    for g in db.query(Generation).order_by(Generation.id.desc()).limit(6):
        ev.append({"at": g.created_at.isoformat(), "text": f"Generated {g.kind}: {g.title[:60]}", "link": "/create"})
    for a in db.query(Asset).filter(Asset.deleted == False).order_by(Asset.id.desc()).limit(6):  # noqa: E712
        ev.append({"at": a.created_at.isoformat(), "text": f"{a.origin.title()} {a.kind}: {a.name[:50]}", "link": "/library"})
    return sorted(ev, key=lambda e: e["at"], reverse=True)[:10]


# ------------------------------------------------------------------ settings
class SettingsIn(BaseModel):
    values: dict


@router.get("/settings")
def get_settings_api(db: Session = Depends(get_db)):
    s = get_settings()
    return {"values": prefs.get_all(db), "paths": {k: str(getattr(s, k)) for k in ("data_root", "models_dir", "projects_dir", "library_dir", "backups_dir", "bin_dir")}, "version": VERSION, "hf_endpoint": s.hf_endpoint}


ENUMS = {"device": ("auto", "cpu", "gpu"), "quality": ("draft", "balanced", "high"), "llm_engine": ("auto", "llama_server", "ollama"), "theme": ("light", "dark")}
INT_RANGE = {"cpu_concurrency": (1, 4), "download_concurrency": (1, 4), "keep_warm_minutes": (0, 240)}
BOOLS = ("low_memory", "offline_mode", "onboarded")
STRS = ("llm_base_url", "ollama_url", "comfyui_url", "comfyui_path", "hf_token", "default_language")


def validate_settings(values: dict) -> dict:
    """The one place settings are validated, for both PUT /settings and settings import: a settings file
    must not be able to do anything the Settings page cannot (for example, point an engine at a remote host)."""
    v = {k: x for k, x in values.items() if k in prefs.DEFAULTS}
    for k, (lo, hi) in INT_RANGE.items():
        if k in v:
            if isinstance(v[k], bool) or not isinstance(v[k], (int, float)) or v[k] != v[k] or int(v[k]) != v[k] or not lo <= v[k] <= hi:
                raise AppError(f"{k.replace('_', ' ').capitalize()} must be a whole number between {lo} and {hi}", 400, "invalid_setting")
            v[k] = int(v[k])
    for k in BOOLS:
        if k in v and not isinstance(v[k], bool):
            raise AppError(f"{k} must be true or false", 400, "invalid_setting")
    for k, allowed in ENUMS.items():
        if k in v and v[k] not in allowed:
            raise AppError(f"Invalid {k}", 400, "invalid_setting")
    for k in STRS:
        if k in v and (not isinstance(v[k], str) or len(v[k]) > 2000 or "\x00" in v[k]):
            if k == "hf_token" and isinstance(v[k], bool):
                continue  # the masked value echoed back by the UI; dropped below
            raise AppError(f"{k} must be text", 400, "invalid_setting")
    if "max_upload_gb" in v:
        g = v["max_upload_gb"]
        if isinstance(g, bool) or not isinstance(g, (int, float)) or not (g == g and 0.00001 <= g <= 4096):
            raise AppError("Upload limit must be a number of GB between 0.00001 and 4096", 400, "invalid_setting")
    if "gpu_index" in v:
        gi = v["gpu_index"]
        if isinstance(gi, bool) or not isinstance(gi, int) or gi < -1 or gi >= max(len(hardware.gpus()), 0) and gi != -1:
            raise AppError("That GPU was not detected", 400, "invalid_setting")
    if "active_brand_kit_id" in v and v["active_brand_kit_id"] is not None and (isinstance(v["active_brand_kit_id"], bool) or not isinstance(v["active_brand_kit_id"], int)):
        raise AppError("Invalid brand kit", 400, "invalid_setting")
    if "favorite_tools" in v and (not isinstance(v["favorite_tools"], list) or len(v["favorite_tools"]) > 300 or not all(isinstance(t, str) and len(t) < 80 for t in v["favorite_tools"])):
        raise AppError("Invalid favourite tools", 400, "invalid_setting")
    for k in ("llm_base_url", "comfyui_url", "ollama_url"):
        if v.get(k):
            L.assert_loopback(v[k])
    if isinstance(v.get("hf_token"), bool):
        v.pop("hf_token")  # masked value echoed back by the UI
    return v


@router.put("/settings")
def put_settings(body: SettingsIn, db: Session = Depends(get_db)):
    prefs.set_many(db, validate_settings(dict(body.values)))
    return {"values": prefs.get_all(db)}


class PathsIn(BaseModel):
    models_dir: str | None = None
    projects_dir: str | None = None
    library_dir: str | None = None
    backups_dir: str | None = None


@router.put("/settings/paths")
def set_paths(body: PathsIn):
    s = get_settings()
    changed = {}
    for k, v in body.model_dump().items():
        if v:
            p = Path(v).expanduser()
            try:
                p.mkdir(parents=True, exist_ok=True)
                t = p / ".write-test"
                t.write_text("x")
                t.unlink()
            except Exception:
                raise AppError(f"Cannot write to {p}", 400)
            changed[k] = str(p.resolve())
    s.set_bootstrap(**changed)
    return {"paths": {k: str(getattr(s, k)) for k in ("models_dir", "projects_dir", "library_dir", "backups_dir")}, "note": "New files use the new locations. Existing files stay where they are and keep working."}


@router.get("/settings/export")
def export_settings(db: Session = Depends(get_db)):
    return {"app": "creatorhub", "version": 1, "preferences": {k: v for k, v in prefs.get_all(db, mask=False).items() if k not in prefs.SECRET_KEYS}}


@router.post("/settings/import")
def import_settings(body: dict, db: Session = Depends(get_db)):
    if body.get("app") != "creatorhub" or not isinstance(body.get("preferences"), dict):
        raise AppError("Not a Creator Hub settings file", 400)
    prefs.set_many(db, validate_settings({k: v for k, v in body["preferences"].items() if k not in prefs.SECRET_KEYS}))
    return {"values": prefs.get_all(db)}


# ------------------------------------------------------------------ logs / reports / backups
@router.get("/logs")
def logs(level: str | None = None, limit: int = 200, db: Session = Depends(get_db)):
    q = db.query(AppLog).order_by(AppLog.id.desc())
    if level:
        q = q.filter(AppLog.level == level.upper())
    return [to_dict(r) for r in q.limit(min(limit, 1000)).all()]


@router.post("/logs/report")
def error_report(db: Session = Depends(get_db)):
    """Writes a local diagnostics file. Nothing is sent anywhere; the user decides whether to share it."""
    s = get_settings()
    hw = hardware.profile()
    recent = db.query(AppLog).filter(AppLog.level.in_(("WARNING", "ERROR", "CRITICAL"))).order_by(AppLog.id.desc()).limit(100).all()
    failed = db.query(Job).filter(Job.status == "failed").order_by(Job.id.desc()).limit(20).all()
    text = json.dumps({"version": VERSION, "created": now().isoformat(), "os": hw["os"], "cpu": hw["cpu"], "ram_total_mb": hw["ram_total_mb"], "gpus": hw["gpus"], "tools": hw["tools"],
                       "errors": [{"ts": r.ts.isoformat(), "level": r.level, "msg": redact(r.message)} for r in recent], "failed_jobs": [{"id": j.id, "type": j.type, "error": redact(j.error)} for j in failed]}, indent=2)
    f = s.logs_dir / f"error-report-{time.strftime('%Y%m%d-%H%M%S')}.json"
    f.write_text(text, "utf-8")
    return {"path": str(f), "preview": text[:4000]}


class BackupIn(BaseModel):
    include_media: bool = False


@router.post("/backups")
def make_backup(body: BackupIn):
    return {"job_id": manager.submit("backup.create", {"include_media": body.include_media}, "Create backup")}


@router.get("/backups")
def list_backups():
    return backup.list_backups()


@router.post("/backups/{name}/restore")
def restore_backup(name: str):
    backup.stage_restore(name)
    return {"ok": True, "message": "Restore is staged. Restart Creator Hub to apply it. Your current database is kept as creatorhub.pre-restore.sqlite."}


# ------------------------------------------------------------------ jobs
@router.get("/jobs")
def list_jobs(status: str | None = None, limit: int = 50, db: Session = Depends(get_db)):
    q = db.query(Job).order_by(Job.id.desc())
    if status:
        q = q.filter(Job.status.in_(status.split(",")))
    return [to_dict(j) for j in q.limit(min(limit, 200)).all()]


@router.get("/jobs/{jid}")
def get_job(jid: int, db: Session = Depends(get_db)):
    j = db.get(Job, jid)
    if not j:
        raise AppError("Job not found", 404)
    return to_dict(j)


@router.post("/jobs/{jid}/{action}")
def job_action(jid: int, action: str):
    fn = {"cancel": manager.cancel, "retry": manager.retry, "pause": manager.pause, "resume": manager.resume}.get(action)
    if not fn:
        raise AppError("Unknown action", 400)
    r = fn(jid)
    return {"ok": True if r is None else bool(r)}


@router.post("/jobs/clear-finished")
def clear_jobs(db: Session = Depends(get_db)):
    n = db.query(Job).filter(Job.status.in_(("succeeded", "failed", "cancelled", "interrupted"))).delete(synchronize_session=False)
    return {"deleted": n}


# ------------------------------------------------------------------ websocket
ws_router = APIRouter()


@ws_router.websocket("/ws")
async def ws(sock: WebSocket):
    await sock.accept()
    bus.bind(asyncio.get_running_loop())
    q = bus.subscribe()

    async def ticker():
        while True:
            await sock.send_json({"type": "system", **hardware.live(), **resources.manager.status()})
            await asyncio.sleep(2)

    t = asyncio.create_task(ticker())
    try:
        while True:
            ev = await q.get()
            await sock.send_json(ev)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        t.cancel()
        bus.unsubscribe(q)
