from __future__ import annotations

import gc
from pathlib import Path
from typing import Callable

from ..core.errors import ModelMissing
from ..db.models import ModelRecord
from ..db.session import session_scope
from ..services import prefs, resources

HINT = "Open Model Center → Speech recognition and download a faster-whisper model (start with `base` or `small`). Then run `pip install faster-whisper` (setup.bat can do this)."
_model = None
_model_key = None


def default_stt() -> dict | None:
    from ..jobs.handlers import default_override

    ov = default_override.get()
    with session_scope() as db:
        if ov:
            m = db.get(ModelRecord, ov["id"])
            return {"id": m.id, "name": m.name, "path": m.local_path} if m else None
        q = db.query(ModelRecord).filter(ModelRecord.task == "speech_recognition", ModelRecord.status == "ready")
        m = q.filter(ModelRecord.is_default == True).first() or q.order_by(ModelRecord.id.desc()).first()  # noqa: E712
        return {"id": m.id, "name": m.name, "path": m.local_path} if m else None


def _unload() -> None:
    global _model, _model_key
    _model, _model_key = None, None
    gc.collect()


def transcribe(audio: Path, *, language: str | None = None, on_progress: Callable[[float], None] | None = None, cancel: Callable[[], bool] | None = None) -> dict:
    global _model, _model_key
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise ModelMissing("The faster-whisper engine is not installed", "engine", HINT)
    m = default_stt()
    if not m:
        raise ModelMissing("No speech-recognition model is installed", "speech_recognition", HINT)
    dev = resources.device_choice()
    resources.manager.use("stt", _unload)
    key = (m["path"], dev)
    if _model is None or _model_key != key:
        _model = WhisperModel(m["path"], device="cuda" if dev == "gpu" else "cpu", compute_type="int8_float16" if dev == "gpu" else "int8", **({"device_index": int(prefs.get("gpu_index"))} if dev == "gpu" and int(prefs.get("gpu_index") or -1) >= 0 else {}))
        _model_key = key
    segs, info = _model.transcribe(str(audio), language=language, word_timestamps=True, vad_filter=True)
    out = []
    try:
        for s in segs:
            if cancel and cancel():
                from ..core.errors import Cancelled

                raise Cancelled()
            out.append({"start": s.start, "end": s.end, "text": s.text.strip(), "words": [{"start": w.start, "end": w.end, "word": w.word} for w in (s.words or [])]})
            if on_progress and info.duration:
                on_progress(min(0.99, s.end / info.duration))
    finally:
        resources.manager.done("stt")
    return {"language": info.language, "duration": info.duration, "segments": out, "model": m["name"]}
