from __future__ import annotations

from sqlalchemy.orm import Session

from ..db.models import Preference
from ..db.session import session_scope

DEFAULTS: dict = {
    "theme": "light",
    "low_memory": False,
    "offline_mode": False,
    "onboarded": False,
    "gpu_index": -1,  # -1 = all/default; otherwise the NVIDIA GPU index engines may use
    "device": "auto",  # auto | cpu | gpu
    "keep_warm_minutes": 0,
    "cpu_concurrency": 2,
    "download_concurrency": 1,
    "quality": "balanced",  # draft | balanced | high
    "llm_engine": "auto",  # auto | llama_server | ollama
    "llm_base_url": "",  # attach to an already running loopback llama-server
    "ollama_url": "http://127.0.0.1:11434",
    "comfyui_url": "http://127.0.0.1:8188",
    "comfyui_path": "",
    "hf_token": "",
    "max_upload_gb": 20,
    "active_brand_kit_id": None,
    "favorite_tools": [],
    "default_language": "English",
}
SECRET_KEYS = {"hf_token"}


def get(key: str, db: Session | None = None):
    if db is None:
        with session_scope() as s:
            return get(key, s)
    row = db.get(Preference, key)
    return row.value.get("v") if row else DEFAULTS.get(key)


def get_all(db: Session | None = None, mask: bool = True) -> dict:
    if db is None:
        with session_scope() as s:
            return get_all(s, mask)
    out = dict(DEFAULTS)
    for r in db.query(Preference).all():
        out[r.key] = r.value.get("v")
    if mask:
        for k in SECRET_KEYS:
            out[k] = bool(out.get(k))  # never send secrets back to the browser
    return out


def set_many(db: Session, values: dict) -> None:
    for k, v in values.items():
        if k not in DEFAULTS:
            continue
        row = db.get(Preference, k)
        if row:
            row.value = {"v": v}
        else:
            db.add(Preference(key=k, value={"v": v}))
