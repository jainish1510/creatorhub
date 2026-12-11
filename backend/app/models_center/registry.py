from __future__ import annotations

import hashlib
import hmac
import json
import shutil
from pathlib import Path

from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.errors import AppError, NotFound
from ..db.models import ModelRecord
from ..services import estimator, hardware
from . import license as lic
from .hf import MODEL_TASKS


def confirm_token(repo: str, revision: str, files: list[dict]) -> str:
    payload = json.dumps([repo, revision, sorted((f["path"], f["size"]) for f in files)])
    return hmac.new(get_settings().token.encode(), payload.encode(), hashlib.sha256).hexdigest()


def dest_for(task: str, repo: str) -> Path:
    d = get_settings().models_dir / MODEL_TASKS[task]["dir"]
    if task in ("image_generation", "image_editing"):
        return d  # flat: ComfyUI reads checkpoints from this folder
    return d / repo.replace("/", "__")


def detect_format(paths: list[str]) -> str:
    low = [p.lower() for p in paths]
    if any(p.endswith(".gguf") for p in low):
        return "gguf"
    if any(p.endswith("model.bin") for p in low) and any(p.endswith("tokenizer.json") for p in low):
        return "ct2"
    if any(p.endswith(".onnx") for p in low):
        return "onnx"
    if any(p.endswith(".safetensors") for p in low):
        return "safetensors"
    return "other"


def register_download(db: Session, repo: str, revision: str, task: str, dest: Path, files: list[dict], lic_info: dict, tags: list[str]) -> list[ModelRecord]:
    hw = hardware.profile()
    paths = [f["path"] for f in files]
    fmt = detect_format(paths)
    records: list[ModelRecord] = []

    def mk(name: str, local: Path, size: int, quant: str, verified: bool) -> ModelRecord:
        est = estimator.estimate(task, name, size, hw, tags, fmt)
        rt = {"gguf": ["llama.cpp", "ollama"], "ct2": ["faster-whisper"], "onnx": ["piper"] if task == "text_to_speech" else ["onnxruntime"], "safetensors": ["comfyui"] if task.startswith("image") else ["transformers"]}.get(fmt, [])
        existing = db.query(ModelRecord).filter(ModelRecord.local_path == str(local)).first()
        if existing:
            return existing
        m = ModelRecord(name=name, repo_id=repo, revision=revision, task=task, format=fmt, quantization=quant, license=lic_info.get("id") or "", license_class=lic_info.get("class", "unknown"),
                        local_path=str(local), size_bytes=size, runtimes=rt, hw=est, status="ready", verified="sha_ok" if verified else "unverified")
        db.add(m)
        records.append(m)
        return m

    ver = all(f.get("sha256") for f in files if f["size"] > 1_000_000)
    if fmt == "gguf":
        for f in files:
            if f["path"].lower().endswith(".gguf"):
                mk(f"{repo.split('/')[-1]} · {f['path'].rsplit('/',1)[-1]}", dest / f["path"], f["size"], f.get("quant") or estimator.parse_quant(f["path"]), ver)
    elif fmt == "onnx" and task == "text_to_speech":
        for f in files:
            if f["path"].endswith(".onnx"):
                mk(f"Piper voice · {Path(f['path']).stem}", dest / f["path"], f["size"], "", ver)
    elif task in ("image_generation", "image_editing"):
        for f in files:
            if f["path"].endswith((".safetensors", ".gguf")):
                mk(f"{repo.split('/')[-1]} · {Path(f['path']).name}", dest / Path(f["path"]).name, f["size"], estimator.parse_quant(f["path"]), ver)
    else:
        mk(repo.split("/")[-1], dest, sum(f["size"] for f in files), "", ver)
    db.flush()
    for r in records:
        if not db.query(ModelRecord).filter(ModelRecord.task == r.task, ModelRecord.is_default == True, ModelRecord.id != r.id).first():  # noqa: E712
            r.is_default = True
    return records


def register_local(db: Session, path: str, task: str, name: str | None = None) -> ModelRecord:
    if task not in MODEL_TASKS:
        raise AppError("Unknown model task", 400)
    if not isinstance(path, str) or not path.strip() or "\x00" in path:
        raise AppError("Choose a model file or folder", 400)
    p = Path(path.strip()).expanduser()
    if not p.exists():
        raise AppError("That file or folder does not exist", 400)
    if p.is_file() and p.suffix.lower() not in (".gguf", ".safetensors", ".onnx", ".bin"):
        raise AppError("Unsupported model file type", 400)
    if p.is_file():
        size, files = p.stat().st_size, [str(p)]
    else:  # a model folder: bounded walk, so pointing this at "/" or a home folder cannot hang the app
        files = []
        for i, f in enumerate(p.rglob("*")):
            if i >= 5000:
                raise AppError("That folder has too many files to be a model folder. Pick the folder that holds the model itself.", 400, "too_many_files")
            if f.is_file():
                files.append(str(f))
        size = sum(Path(f).stat().st_size for f in files)
    fmt = detect_format(files)
    est = estimator.estimate(task, name or p.name, size, hardware.profile(), [], fmt)
    m = ModelRecord(name=name or p.stem, task=task, format=fmt, quantization=estimator.parse_quant(p.name), local_path=str(p.resolve()), size_bytes=size, hw=est, status="ready", runtimes=[], license_class="unknown")
    db.add(m)
    db.flush()
    return m


def delete_model(db: Session, model_id: int, delete_files: bool = True) -> int:
    m = db.get(ModelRecord, model_id)
    if not m:
        raise NotFound("Model")
    freed = 0
    root = get_settings().models_dir.resolve()
    p = Path(m.local_path)
    inside = p.resolve() == root or root in p.resolve().parents
    if delete_files and inside and p.exists():
        freed = p.stat().st_size if p.is_file() else sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
        shutil.rmtree(p) if p.is_dir() else p.unlink()
        if m.format == "onnx" and (p.with_name(p.name + ".json")).exists():
            p.with_name(p.name + ".json").unlink()
    was_default, task = m.is_default, m.task
    db.delete(m)
    db.flush()
    if was_default:
        nxt = db.query(ModelRecord).filter(ModelRecord.task == task).first()
        if nxt:
            nxt.is_default = True
    return freed


def set_default(db: Session, model_id: int) -> None:
    m = db.get(ModelRecord, model_id)
    if not m:
        raise NotFound("Model")
    for o in db.query(ModelRecord).filter(ModelRecord.task == m.task).all():
        o.is_default = o.id == model_id


def verify_present(db: Session) -> None:
    for m in db.query(ModelRecord).all():
        if m.format != "ollama":
            m.status = "ready" if Path(m.local_path).exists() else "missing"
