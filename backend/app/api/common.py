from __future__ import annotations

from datetime import datetime
from typing import Any


def to_dict(row: Any, exclude: tuple[str, ...] = ()) -> dict:
    out = {}
    for c in row.__table__.columns:
        if c.name in exclude:
            continue
        v = getattr(row, c.name)
        out[c.name] = v.isoformat() if isinstance(v, datetime) else v
    return out
