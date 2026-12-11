from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..ai import llm as L
from ..core.config import get_settings
from ..core.errors import AppError, NotFound
from ..db.models import ModelDownload, ModelRecord
from ..db.session import get_db
from ..jobs.manager import manager
from ..models_center import downloader as D
from ..models_center import hf, registry
from ..services import estimator, hardware
from .common import to_dict

router = APIRouter(prefix="/models")


def _model_out(m: ModelRecord) -> dict:
    return to_dict(m)


@router.get("/tasks")
def tasks():
    return [{"id": k, **{x: v[x] for x in ("label", "runtime", "note")}} for k, v in hf.MODEL_TASKS.items()]


@router.get("/installed")
def installed(db: Session = Depends(get_db)):
    registry.verify_present(db)
    return [_model_out(m) for m in db.query(ModelRecord).order_by(ModelRecord.task, ModelRecord.id).all()]


@router.get("/search")
def search(q: str = "", task: str | None = None, library: str | None = None, license: str | None = None, sort: str = "downloads", max_params_b: float | None = None,
           quantization: str | None = None, limit: int = 24):
    results = hf.search(q, task, library, sort, limit, license, max_params_b, quantization)
    hw = hardware.profile()
    for r in results:
        r["license_info"] = __import__("app.models_center.license", fromlist=["x"]).classify(r["license"], r["gated"])
        r["fit_hint"] = _hint(r, hw)
    return results


def _hint(r: dict, hw: dict) -> str | None:
    p = r.get("params_b")
    if not p:
        return None
    vram = max((g["vram_total_mb"] for g in hw["gpus"]), default=0)
    q4_gb = p * 0.6
    if vram and q4_gb * 1024 + 700 < vram:
        return f"~{p:g}B: a 4-bit quantization should fit in GPU memory"
    if q4_gb * 1024 < hw["ram_total_mb"] * 0.6:
        return f"~{p:g}B: runs on CPU/partial GPU at 4-bit, may be slow"
    return f"~{p:g}B: probably too large for this machine"


@router.get("/info")
def info(repo: str, revision: str = "main", task: str = "instruction"):
    d = hf.info(repo, revision)
    hw = hardware.profile()
    for f in d["files"]:
        if f["path"].lower().endswith((".gguf", ".safetensors", ".onnx", ".bin")):
            f["estimate"] = estimator.estimate(task, f["path"].rsplit("/", 1)[-1], f["size"], hw, d["tags"], "gguf" if f["path"].lower().endswith(".gguf") else "")
    d["default_files"] = hf.default_files(d["files"], task)
    return d


class PlanIn(BaseModel):
    repo: str
    revision: str = "main"
    task: str
    files: list[str] | None = None


@router.post("/downloads/plan")
def plan(body: PlanIn):
    return D.make_plan(body.repo, body.revision, body.task, body.files)


class StartIn(PlanIn):
    confirm_token: str


@router.post("/downloads")
def start_download(body: StartIn):
    p = D.make_plan(body.repo, body.revision, body.task, body.files)
    return {"download_id": D.create_download(p, body.confirm_token)}


@router.get("/downloads")
def downloads(db: Session = Depends(get_db)):
    return [to_dict(d) for d in db.query(ModelDownload).order_by(ModelDownload.id.desc()).limit(50).all()]


@router.post("/downloads/{did}/{action}")
def dl_action(did: int, action: str, db: Session = Depends(get_db)):
    if not db.get(ModelDownload, did):
        raise NotFound("Download")
    if action == "pause":
        D.pause(did)
    elif action == "resume":
        D.start(did)
    elif action == "cancel":
        D.cancel(did)
    else:
        raise AppError("Unknown action", 400)
    return {"ok": True}


@router.delete("/downloads/{did}")
def dl_delete(did: int, db: Session = Depends(get_db)):
    r = db.get(ModelDownload, did)
    if r and r.state in ("running", "queued"):
        raise AppError("Cancel the download first", 409)
    if r:
        db.delete(r)
    return {"ok": True}


@router.delete("/{mid}")
def delete(mid: int, delete_files: bool = True, db: Session = Depends(get_db)):
    freed = registry.delete_model(db, mid, delete_files)
    return {"ok": True, "freed_bytes": freed}


@router.post("/{mid}/default")
def default(mid: int, db: Session = Depends(get_db)):
    registry.set_default(db, mid)
    return {"ok": True}


@router.post("/{mid}/test")
def test(mid: int, db: Session = Depends(get_db)):
    if not db.get(ModelRecord, mid):
        raise NotFound("Model")
    return {"job_id": manager.submit("model.test", {"model_id": mid}, "Test model")}


class LocalIn(BaseModel):
    path: str
    task: str
    name: str | None = None


@router.post("/import-local")
def import_local(body: LocalIn, db: Session = Depends(get_db)):
    return _model_out(registry.register_local(db, body.path, body.task, body.name))


@router.get("/ollama")
def ollama():
    return L.ollama_models()


class OllamaIn(BaseModel):
    name: str
    task: str = "instruction"


@router.post("/ollama/import")
def ollama_import(body: OllamaIn, db: Session = Depends(get_db)):
    found = next((m for m in L.ollama_models() if m["name"] == body.name), None)
    if not found:
        raise AppError("That model is not available in your local Ollama", 404)
    if db.query(ModelRecord).filter(ModelRecord.format == "ollama", ModelRecord.local_path == body.name).first():
        raise AppError("Already registered", 409)
    m = ModelRecord(name=f"Ollama · {body.name}", task=body.task, format="ollama", local_path=body.name, size_bytes=found.get("size", 0), runtimes=["ollama"], status="ready",
                    hw=estimator.estimate(body.task, body.name, found.get("size", 0), hardware.profile(), [], "gguf"), license_class="unknown")
    db.add(m)
    db.flush()
    if not db.query(ModelRecord).filter(ModelRecord.task == body.task, ModelRecord.is_default == True, ModelRecord.id != m.id).first():  # noqa: E712
        m.is_default = True
    return _model_out(m)


@router.get("/catalog")
def catalog(db: Session = Depends(get_db)):
    """Curated starting points ranked for this machine. Sizes are approximate until you open the repository."""
    entries = json.loads(get_settings().catalog_path.read_text("utf-8"))["entries"]
    hw = hardware.profile()
    have = {m.repo_id for m in db.query(ModelRecord).all()}
    out = []
    for e in entries:
        size = e["approx_mb"] * 2**20
        name = e["label"] + (" q4_k_m" if e["task"] in ("instruction", "text_generation") else "")
        est = estimator.estimate(e["task"], name, size, hw, [], "gguf" if e["task"] in ("instruction",) else "")
        fit = "good" if est.get("gpu_fully_fits") else "ok" if est.get("gpu_ok") or est.get("cpu_ok") else "no"
        out.append({**e, "estimate": est, "fit": fit, "installed": e["repo"] in have})
    best: dict[str, int] = {}
    order = {"good": 0, "ok": 1, "no": 2}
    for i, e in enumerate(out):
        t = e["task"]
        if e["fit"] != "no" and (t not in best or (order[e["fit"]], -e["approx_mb"]) < (order[out[best[t]]["fit"]], -out[best[t]]["approx_mb"])):
            best[t] = i
    for i in best.values():
        out[i]["recommended"] = True
    return {"tier": hw["tier"], "entries": out}
