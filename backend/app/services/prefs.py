from __future__ import annotations

import threading

from sqlalchemy import event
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


_cache: dict | None = None
_lock = threading.Lock()


def invalidate() -> None:
    global _cache
    with _lock:
        _cache = None


def _load(db: Session | None = None) -> dict:
    """All preferences in one query, cached in memory. Writes (set_many) invalidate it."""
    global _cache
    out = dict(DEFAULTS)
    if db is not None:  # inside a caller's transaction: may include uncommitted values, so never cached
        for r in db.query(Preference).all():
            out[r.key] = r.value.get("v")
        return out
    c = _cache
    if c is not None:
        return c
    with session_scope() as s:
        for r in s.query(Preference).all():
            out[r.key] = r.value.get("v")
    with _lock:
        _cache = out
    return out


def get(key: str, db: Session | None = None):
    return _load(db).get(key, DEFAULTS.get(key))


def get_all(db: Session | None = None, mask: bool = True) -> dict:
    out = dict(_load(db))
    if mask:
        for k in SECRET_KEYS:
            out[k] = bool(out.get(k))  # never send secrets back to the browser
    return out


def set_many(db: Session, values: dict) -> None:
    """Upsert (atomic in SQLite), so two simultaneous saves of the same setting cannot collide."""
    from sqlalchemy.dialects.sqlite import insert

    for k, v in values.items():
        if k not in DEFAULTS:
            continue
        stmt = insert(Preference).values(key=k, value={"v": v})
        db.execute(stmt.on_conflict_do_update(index_elements=[Preference.key], set_={"value": stmt.excluded.value}))
    invalidate()
    # the cache is also dropped once the surrounding transaction commits, so no reader caches pre-commit data
    event.listen(db, "after_commit", lambda _s: invalidate(), once=True)
