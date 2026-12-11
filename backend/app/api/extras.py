"""Onboarding plan, render-time estimates, brand checks, proxy media and a 'why is it slow' report."""
from __future__ import annotations

import hashlib
import re
import statistics
from datetime import datetime

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.errors import AppError, NotFound
from ..core.proc import run
from ..db.models import Asset, BrandKit, Job, ModelRecord
from ..db.session import get_db
from ..jobs.manager import manager
from ..media import ffmpeg as F
from ..media import imageops
from ..services import hardware, prefs, resources, storage
from . import models as models_api

router = APIRouter()

GOALS = {
    "writing": {"label": "Write scripts, posts and captions", "tasks": ["instruction"]},
    "video": {"label": "Edit video and make short clips", "tasks": ["speech_recognition", "instruction"]},
    "voice": {"label": "Create voiceovers", "tasks": ["text_to_speech"]},
    "images": {"label": "Generate images", "tasks": ["image_generation"]},
}


@router.get("/onboarding/plan")
def onboarding_plan(goals: str = "", db: Session = Depends(get_db)):
    chosen = [g for g in goals.split(",") if g in GOALS]
    hw = hardware.profile()
    cat = models_api.catalog(db)
    entries = cat["entries"] if isinstance(cat, dict) else cat
    have = {m.task for m in db.query(ModelRecord).filter(ModelRecord.status == "ready").all()}
    steps, seen = [], set()
    for g in chosen:
        for t in GOALS[g]["tasks"]:
            if t in seen:
                continue
            seen.add(t)
            cands = [e for e in entries if e["task"] == t and e.get("fit") != "no"]
            cands.sort(key=lambda e: (not e.get("recommended"), e["approx_mb"]))
            steps.append({"task": t, "installed": t in have, "pick": cands[0] if cands else None,
                          "note": None if cands else "Nothing in the starter catalog fits this machine well. Use Model Center search for a smaller model."})
    free = storage.shutil.disk_usage(get_settings().data_root).free
    need = sum(s["pick"]["approx_mb"] for s in steps if s["pick"] and not s["installed"]) * 2**20
    return {"hardware": {"gpu": hw["gpus"][0]["name"] if hw["gpus"] else None, "vram_mb": hw["gpus"][0]["vram_total_mb"] if hw["gpus"] else 0, "ram_mb": hw["ram_total_mb"], "tier": hw.get("tier")},
            "steps": steps, "download_bytes": need, "free_bytes": free, "goals": {k: v["label"] for k, v in GOALS.items()},
            "tools": {"ffmpeg": bool(F.find_exe("ffmpeg"))}}


@router.get("/video/estimate")
def render_estimate(seconds: float, db: Session = Depends(get_db)):
    """Estimate from how long this PC took on its previous renders (wall seconds per output second)."""
    ratios = []
    for j in db.query(Job).filter(Job.type.in_(("video.render", "video.clips_render")), Job.status == "succeeded").order_by(Job.id.desc()).limit(30).all():
        if not (j.started_at and j.finished_at):
            continue
        ids = [j.result.get("asset_id")] if j.result.get("asset_id") else j.result.get("asset_ids", [])
        out = sum((db.get(Asset, i).duration or 0) for i in ids if i and db.get(Asset, i))
        if out > 1:
            ratios.append((j.finished_at - j.started_at).total_seconds() / out)
    if not ratios:
        return {"seconds": None, "basis": "No renders yet on this PC, so no estimate is available."}
    r = statistics.median(ratios)
    return {"seconds": round(r * seconds, 1), "basis": f"Based on your last {len(ratios)} render(s) (about {r:.2f}s of work per second of video). Real time varies with effects and resolution."}


# ------------------------------------------------------------------ brand check
def _hex_rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _dist(a, b) -> float:
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def _logo_found(image_path, logo_path) -> tuple[bool, float]:
    import cv2
    import numpy as np

    img = cv2.cvtColor(np.array(imageops.open_rgb(image_path)), cv2.COLOR_RGB2GRAY)
    logo = cv2.cvtColor(np.array(imageops.open_rgb(logo_path)), cv2.COLOR_RGB2GRAY)
    best = 0.0
    for frac in (0.06, 0.09, 0.13, 0.18, 0.25, 0.35):
        w = int(img.shape[1] * frac)
        h = int(logo.shape[0] * w / logo.shape[1])
        if w < 12 or h < 12 or h >= img.shape[0] or w >= img.shape[1]:
            continue
        t = cv2.resize(logo, (w, h), interpolation=cv2.INTER_AREA)
        best = max(best, float(cv2.matchTemplate(img, t, cv2.TM_CCOEFF_NORMED).max()))
    return best >= 0.55, round(best, 2)


def _lufs(path) -> float | None:
    try:
        r = run([F.ff(), "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", "ebur128", "-f", "null", "-"], check=False, timeout=300)
        m = re.findall(r"I:\s+(-?\d+\.\d+) LUFS", r.stderr)
        return float(m[-1]) if m else None
    except Exception:
        return None


@router.post("/brand/{kid}/check")
def brand_check(kid: int, body: dict, db: Session = Depends(get_db)):
    k = db.get(BrandKit, kid)
    if not k:
        raise NotFound("Brand kit")
    a = storage.get_asset(db, int(body.get("asset_id", 0)))
    if a.kind not in ("image", "video"):
        raise AppError("Choose an image or a video to check", 400)
    src = storage.abs_path(a)
    checks = []
    frame = src
    if a.kind == "video":
        frame = get_settings().tmp_dir / f"brandcheck_{a.id}.jpg"
        F.extract_frame(src, (a.duration or 2) / 2, frame, 960)
    if k.colors:
        pal = imageops.palette(frame, 6)
        cols = [_hex_rgb(c) for c in k.colors if re.fullmatch(r"#[0-9a-fA-F]{6}", c)]
        near = [min(_dist(_hex_rgb(p["hex"]), c) for c in cols) for p in pal[:4]] if cols else []
        hit = sum(1 for d in near if d < 60)
        checks.append({"id": "palette", "label": "Brand colors", "ok": hit >= 1, "detail": f"{hit} of the 4 most common colors are close to your brand colors." if cols else "No valid brand colors set.",
                       "fix": "Use your brand colors for backgrounds, text or accents." if hit < 1 else None, "palette": [p["hex"] for p in pal[:5]]})
    if k.logo_asset_id:
        try:
            logo = storage.get_asset(db, k.logo_asset_id)
            ok, score = _logo_found(frame, storage.abs_path(logo))
            checks.append({"id": "logo", "label": "Logo present", "ok": ok, "detail": f"Match score {score} (0.55+ counts as found; this works best for an unrotated, unobstructed logo).", "fix": None if ok else "Add your logo, or check it isn't rotated or heavily covered."})
        except NotFound:
            checks.append({"id": "logo", "label": "Logo present", "ok": False, "detail": "The logo file in your brand kit was removed.", "fix": "Choose a logo in Brand Kit."})
    else:
        checks.append({"id": "logo", "label": "Logo present", "ok": None, "detail": "No logo set in this brand kit, so this wasn't checked.", "fix": None})
    if a.width and a.height:
        pref = (k.export_prefs or {}).get("aspect")
        ratio = a.width / a.height
        names = {"16:9": 16 / 9, "9:16": 9 / 16, "1:1": 1, "4:5": 0.8}
        common = min(names, key=lambda n: abs(names[n] - ratio))
        std = abs(names[common] - ratio) < 0.03
        checks.append({"id": "aspect", "label": "Standard aspect ratio", "ok": std and (not pref or pref == common), "detail": f"{a.width}×{a.height} (closest standard: {common})." + (f" Your brand kit prefers {pref}." if pref else ""), "fix": None if std else "Export with a preset such as 16:9, 9:16, 1:1 or 4:5."})
    if a.kind == "video":
        l = _lufs(src)
        target = float((k.export_prefs or {}).get("lufs", -16))
        if l is None:
            checks.append({"id": "loudness", "label": "Loudness", "ok": None, "detail": "Couldn't measure loudness (the file may have no audio).", "fix": None})
        else:
            checks.append({"id": "loudness", "label": "Loudness", "ok": abs(l - target) <= 2, "detail": f"{l:.1f} LUFS (target {target:g}).", "fix": None if abs(l - target) <= 2 else "Use Normalize loudness when exporting."})
    scored = [c for c in checks if c["ok"] is not None]
    return {"asset": a.name, "checks": checks, "passed": sum(1 for c in scored if c["ok"]), "total": len(scored)}


# ------------------------------------------------------------------ proxy media
def proxy_path(a: Asset):
    d = get_settings().tmp_dir / "proxy"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{a.sha256 or hashlib.sha1(a.path.encode()).hexdigest()}_540p.mp4"


@router.get("/assets/{aid}/proxy-status")
def proxy_status(aid: int, db: Session = Depends(get_db)):
    a = storage.get_asset(db, aid)
    p = proxy_path(a)
    return {"ready": p.exists() and p.stat().st_size > 0, "size": p.stat().st_size if p.exists() else 0}


@router.post("/assets/{aid}/proxy")
def make_proxy(aid: int, db: Session = Depends(get_db)):
    a = storage.get_asset(db, aid)
    if a.kind != "video":
        raise AppError("Only videos have preview proxies", 400)
    if proxy_path(a).exists():
        return {"ready": True}
    return {"job_id": manager.submit("media.proxy", {"asset_id": aid}, f"Preview copy: {a.name}", a.project_id)}


@router.get("/assets/{aid}/proxy")
def get_proxy(aid: int, db: Session = Depends(get_db)):
    a = storage.get_asset(db, aid)
    p = proxy_path(a)
    if not p.exists():
        raise NotFound("Proxy")
    return FileResponse(p, media_type="video/mp4", content_disposition_type="inline")


# ------------------------------------------------------------------ why is it slow
@router.get("/system/performance")
def performance(db: Session = Depends(get_db)):
    hw = hardware.profile()
    jobs = db.query(Job).filter(Job.status == "succeeded", Job.started_at.isnot(None), Job.finished_at.isnot(None)).order_by(Job.id.desc()).limit(200).all()
    by: dict[str, list[float]] = {}
    waits: list[float] = []
    for j in jobs:
        by.setdefault(j.type, []).append((j.finished_at - j.started_at).total_seconds())
        waits.append(max(0.0, (j.started_at - j.created_at).total_seconds()))
    rows = [{"type": t, "runs": len(v), "median_s": round(statistics.median(v), 1), "max_s": round(max(v), 1)} for t, v in sorted(by.items(), key=lambda x: -sum(x[1]))]
    tips = []
    if not hw["gpus"]:
        tips.append("No NVIDIA GPU was detected, so models run on the CPU. Small models (1–3B for writing, tiny/base for Whisper) will feel much faster.")
    if hw["ram_available_mb"] < 2500:
        tips.append(f"Only {hw['ram_available_mb']} MB of RAM is free. Close other programs or turn on Low-memory mode.")
    if not prefs.get("low_memory") and hw["ram_total_mb"] <= 8200:
        tips.append("This PC has about 8 GB of RAM; Low-memory mode is recommended (Settings → Engines & performance).")
    if waits and statistics.median(waits) > 20:
        tips.append("Jobs often wait in the queue. GPU jobs run one at a time by design; cancel jobs you no longer need.")
    if prefs.get("device") == "cpu" and hw["gpus"]:
        tips.append("Device is set to CPU only even though a GPU is available.")
    if not F.nvenc_available():
        tips.append("Hardware video encoding (NVENC) isn't available, so exports use the slower software encoder. Editing with preview copies helps.")
    queued = db.query(Job).filter(Job.status == "queued").count()
    return {"ram_available_mb": hw["ram_available_mb"], "ram_total_mb": hw["ram_total_mb"], "gpu": hw["gpus"][0]["name"] if hw["gpus"] else None, "loaded_model": resources.manager.status().get("loaded"),
            "queued_jobs": queued, "median_wait_s": round(statistics.median(waits), 1) if waits else 0, "job_stats": rows[:12], "tips": tips, "nvenc": F.nvenc_available()}
