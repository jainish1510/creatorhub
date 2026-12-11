from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from ..core.errors import AppError, ModelMissing
from ..core.proc import find_exe, run
from ..db.models import ModelRecord
from ..db.session import session_scope

HINT = "Open Model Center → Text-to-speech and download a Piper voice, then install Piper (`pip install piper-tts`, or put the `piper` binary in the app's bin folder)."


def voices() -> list[dict]:
    with session_scope() as db:
        return [{"id": m.id, "name": m.name, "path": m.local_path, "default": m.is_default} for m in db.query(ModelRecord).filter(ModelRecord.task == "text_to_speech", ModelRecord.status == "ready").all()]


def engine_cmd() -> tuple[list[str], bool] | None:
    exe = find_exe("piper")
    if exe:
        return [exe], False
    if importlib.util.find_spec("piper"):
        return [sys.executable, "-m", "piper"], True
    return None


def synthesize(text: str, dst: Path, voice_id: int | None = None, speed: float = 1.0, cancel=None) -> None:
    eng = engine_cmd()
    if not eng:
        raise ModelMissing("Piper text-to-speech is not installed", "engine", HINT)
    vs = voices()
    v = next((x for x in vs if x["id"] == voice_id), None) or next((x for x in vs if x["default"]), None) or (vs[0] if vs else None)
    if not v:
        raise ModelMissing("No text-to-speech voice is installed", "text_to_speech", HINT)
    onnx = v["path"]
    if not onnx.endswith(".onnx"):
        cand = list(Path(onnx).glob("*.onnx")) if Path(onnx).is_dir() else []
        if not cand:
            raise AppError("Voice model file not found", 500)
        onnx = str(cand[0])
    cmd, py = eng
    args = [*cmd, "--model", onnx, "--output_file", str(dst), "--length-scale", f"{1.0 / max(0.5, min(2.0, speed)):.3f}"]
    run(args, stdin_text=text, allow_python=py, cancel=cancel, timeout=1800)
