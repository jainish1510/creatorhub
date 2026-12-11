from __future__ import annotations

import json
import sqlite3
import time
import zipfile
from pathlib import Path

from ..core.config import get_settings
from ..core.errors import AppError
from ..db.models import now


def create(include_media: bool, progress=lambda p, s="": None) -> dict:
    s = get_settings()
    name = f"creatorhub-backup-{time.strftime('%Y%m%d-%H%M%S')}{'-full' if include_media else ''}.zip"
    out = s.backups_dir / name
    tmp_db = s.tmp_dir / "backup.sqlite"
    tmp_db.unlink(missing_ok=True)
    src = sqlite3.connect(s.db_path)
    dst = sqlite3.connect(tmp_db)
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    files: list[tuple[Path, str]] = [(tmp_db, "db/creatorhub.sqlite")]
    for root in ([s.projects_dir, s.library_dir] if include_media else [s.projects_dir]):
        for f in root.rglob("*"):
            if f.is_file() and (include_media or f.name == "project.json"):
                files.append((f, f"{root.name}/{f.relative_to(root).as_posix()}"))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED if include_media else zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps({"app": "creatorhub", "version": 1, "created": now().isoformat(), "include_media": include_media}))
        for i, (f, arc) in enumerate(files):
            z.write(f, arc)
            progress((i + 1) / len(files), "Writing backup")
    tmp_db.unlink(missing_ok=True)
    return {"name": name, "size": out.stat().st_size, "files": len(files)}


def list_backups() -> list[dict]:
    return sorted(({"name": f.name, "size": f.stat().st_size, "created": f.stat().st_mtime} for f in get_settings().backups_dir.glob("creatorhub-backup-*.zip")), key=lambda x: -x["created"])


def stage_restore(name: str) -> None:
    s = get_settings()
    src = (s.backups_dir / Path(name).name)
    if not src.exists():
        raise AppError("Backup not found", 404)
    with zipfile.ZipFile(src) as z:
        if "manifest.json" not in z.namelist() or "db/creatorhub.sqlite" not in z.namelist():
            raise AppError("This file is not a Creator Hub backup", 400)
    (s.data_root / "pending_restore.txt").write_text(src.name, "utf-8")


def apply_pending_restore() -> str | None:
    """Runs at startup before the database is opened."""
    s = get_settings()
    marker = s.data_root / "pending_restore.txt"
    if not marker.exists():
        return None
    name = marker.read_text("utf-8").strip()
    marker.unlink()
    src = s.backups_dir / Path(name).name
    if not src.exists():
        return None
    if s.db_path.exists():
        (s.db_path.parent / "creatorhub.pre-restore.sqlite").write_bytes(s.db_path.read_bytes())
        for ext in ("-wal", "-shm"):
            Path(str(s.db_path) + ext).unlink(missing_ok=True)
    with zipfile.ZipFile(src) as z:
        for info in z.infolist():
            if info.filename == "manifest.json" or info.is_dir():
                continue
            target = None
            if info.filename == "db/creatorhub.sqlite":
                target = s.db_path
            elif info.filename.startswith(s.projects_dir.name + "/"):
                target = (s.projects_dir / info.filename.split("/", 1)[1]).resolve()
                if s.projects_dir.resolve() not in target.parents:
                    continue
            elif info.filename.startswith(s.library_dir.name + "/"):
                target = (s.library_dir / info.filename.split("/", 1)[1]).resolve()
                if s.library_dir.resolve() not in target.parents:
                    continue
            if target:
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as fi, open(target, "wb") as fo:
                    fo.write(fi.read())
    return name
