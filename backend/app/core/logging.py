from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler

from .config import get_settings

SECRET = re.compile(r"(hf_[A-Za-z0-9]{10,}|token=[^&\s]+|Bearer\s+\S+)")


def redact(text: str) -> str:
    return SECRET.sub("[redacted]", text)


class DBHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno < logging.INFO:
            return
        try:
            from ..db.models import AppLog
            from ..db.session import session_scope

            with session_scope() as db:
                db.add(AppLog(level=record.levelname, source=record.name, message=redact(record.getMessage())[:4000]))
        except Exception:
            pass


def setup_logging() -> None:
    root = logging.getLogger("creatorhub")
    if getattr(root, "_ch_ready", False):
        return
    root.setLevel(logging.INFO)
    fh = RotatingFileHandler(get_settings().logs_dir / "creatorhub.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(fh)
    root.addHandler(DBHandler())
    root._ch_ready = True  # type: ignore[attr-defined]
