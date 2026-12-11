"""File storage: confined paths, validated uploads, immutable originals, asset registry."""
from __future__ import annotations

import hashlib
import json
import mimetypes
import re
import shutil
import uuid
from pathlib import Path
from typing import BinaryIO

from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.errors import AppError, NotFound
from ..core.proc import find_exe, run
from ..db.models import Asset, Project, now

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
AUDIO_EXT = {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".opus"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
SUB_EXT = {".srt", ".vtt", ".ass", ".ssa"}
TEXT_EXT = {".txt", ".md", ".json", ".csv"}
FONT_EXT = {".ttf", ".otf", ".woff", ".woff2"}
PROJECT_SUBDIRS = ["originals", "working", "generated", "exports", "subtitles", "thumbnails", "scripts"]


def slugify(s: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()[:40] or "project"


def safe_name(name: str) -> str:
    name = Path(name.replace("\\", "/")).name
    name = re.sub(r"[^\w.\- ]+", "_", name, flags=re.UNICODE).strip(" .")
    return name[:120] or "file"


def confine(base: Path, rel: str | Path) -> Path:
    """Resolve rel under base; refuse traversal and symlink escapes."""
    base = base.resolve()
    p = (base / rel).resolve()
    if p != base and base not in p.parents:
        raise AppError("Path escapes the storage folder", 400, "bad_path")
    return p


def sniff(head: bytes) -> str | None:
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image"
    if head[:3] == b"\xff\xd8\xff" or head[:6] in (b"GIF87a", b"GIF89a") or head[:2] == b"BM":
        return "image"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio"
    if head[:4] == b"RIFF" and head[8:12] == b"AVI ":
        return "video"
    if head[4:8] == b"ftyp":
        return "audio" if head[8:12] in (b"M4A ", b"M4B ") else "video"
    if head[:4] == b"\x1aE\xdf\xa3":
        return "video"
    if head[:3] == b"ID3" or head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2") or head[:4] in (b"fLaC", b"OggS") or head[:2] == b"\xff\xf1":
        return "audio"
    if head[:4] in (b"\x00\x01\x00\x00", b"OTTO", b"wOFF", b"wOF2", b"true"):
        return "font"
    return None


def classify(path: Path, filename: str) -> str:
    ext = Path(filename).suffix.lower()
    with open(path, "rb") as f:
        head = f.read(32)
    k = sniff(head)
    if k:
        allowed = {"video": VIDEO_EXT | AUDIO_EXT, "audio": AUDIO_EXT | VIDEO_EXT, "image": IMAGE_EXT, "font": FONT_EXT}[k]
        if ext not in allowed:
            raise AppError(f"File content ({k}) does not match its extension ({ext or 'none'})", 400, "bad_file")
        if k == "video" and ext in AUDIO_EXT:
            return "audio"
        return k
    if ext in SUB_EXT | TEXT_EXT:
        try:
            path.read_bytes()[:200000].decode("utf-8-sig")
        except UnicodeDecodeError:
            raise AppError("Text files must be UTF-8 encoded", 400, "bad_file")
        return "subtitle" if ext in SUB_EXT else "text"
    raise AppError(f"Unsupported or unrecognised file type: {ext or 'unknown'}", 400, "bad_file")


def probe(path: Path) -> dict:
    exe = find_exe("ffprobe")
    if not exe:
        return {}
    try:
        r = run([exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)], timeout=60)
        d = json.loads(r.stdout or "{}")
    except Exception:
        return {}
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video" and s.get("disposition", {}).get("attached_pic", 0) == 0), None)
    a = next((s for s in d.get("streams", []) if s.get("codec_type") == "audio"), None)
    dur = float(d.get("format", {}).get("duration") or (v or {}).get("duration") or 0) or None

    def fps(s):
        try:
            n, den = s["r_frame_rate"].split("/")
            return round(float(n) / float(den), 3) if float(den) else None
        except Exception:
            return None

    return {"duration": dur, "width": v.get("width") if v else None, "height": v.get("height") if v else None, "fps": fps(v) if v else None,
            "vcodec": v.get("codec_name") if v else None, "acodec": a.get("codec_name") if a else None, "has_audio": bool(a), "has_video": bool(v),
            "bitrate": int(d.get("format", {}).get("bit_rate") or 0), "sample_rate": int(a.get("sample_rate")) if a and a.get("sample_rate") else None}


def abs_path(a: Asset) -> Path:
    p = Path(a.path)
    return p if p.is_absolute() else confine(get_settings().data_root, a.path)


def rel_to_root(p: Path) -> str:
    s = get_settings()
    try:
        return str(p.resolve().relative_to(s.data_root)).replace("\\", "/")
    except ValueError:
        return str(p.resolve())


def project_dir(p: Project) -> Path:
    return confine(get_settings().projects_dir, p.folder)


def create_project_folder(db: Session, p: Project) -> None:
    db.flush()
    p.folder = f"{slugify(p.name)}-{p.id}"
    root = confine(get_settings().projects_dir, p.folder)
    for d in PROJECT_SUBDIRS:
        (root / d).mkdir(parents=True, exist_ok=True)
    write_manifest(db, p)


def write_manifest(db: Session, p: Project) -> None:
    try:
        root = project_dir(p)
        assets = db.query(Asset).filter(Asset.project_id == p.id, Asset.deleted == False).all()  # noqa: E712
        (root / "project.json").write_text(json.dumps({
            "id": p.id, "name": p.name, "kind": p.kind, "created_at": p.created_at.isoformat(),
            "assets": [{"id": a.id, "name": a.name, "kind": a.kind, "path": a.path, "origin": a.origin, "sha256": a.sha256} for a in assets],
        }, indent=2), "utf-8")
    except Exception:
        pass


def _dest_dir(db: Session, project_id: int | None, kind: str, origin: str) -> Path:
    s = get_settings()
    if project_id is None:
        sub = {"font": "fonts", "audio": "audio", "image": "images", "video": "videos"}.get(kind, "files")
        d = s.library_dir / sub
    else:
        p = db.get(Project, project_id)
        if not p:
            raise NotFound("Project")
        sub = {"imported": "originals", "generated": "generated", "export": "exports", "derived": "working"}.get(origin, "working")
        if kind == "subtitle" and origin != "imported":
            sub = "subtitles"
        d = project_dir(p) / sub
    d.mkdir(parents=True, exist_ok=True)
    return d


def make_thumb(a: Asset) -> None:
    s = get_settings()
    out = s.data_root / "thumbs"
    out.mkdir(exist_ok=True)
    target = out / f"{a.id}.jpg"
    try:
        src = abs_path(a)
        if a.kind == "image":
            from PIL import Image, ImageOps

            with Image.open(src) as im:
                im.draft("RGB", (960, 960))  # JPEG: decode at reduced size (much faster for photos)
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((480, 480))
                im.save(target, quality=82)
        elif a.kind == "video" and find_exe("ffmpeg"):
            t = min(1.0, (a.duration or 1) / 2)
            run([find_exe("ffmpeg"), "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1", "-vf", "scale=480:-2", str(target)], timeout=60)
    except Exception:
        pass


def register_file(db: Session, path: Path, name: str, kind: str, *, project_id: int | None = None, origin: str = "imported", parent_id: int | None = None,
                  tags: list[str] | None = None, meta: dict | None = None, original: bool = False, readonly: bool = False, sha256: str | None = None) -> Asset:
    pr = probe(path) if kind in ("video", "audio", "image") else {}
    if not sha256:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        sha256 = h.hexdigest()
    a = Asset(project_id=project_id, kind=kind, name=name, path=rel_to_root(path), sha256=sha256, size=path.stat().st_size,
              mime=mimetypes.guess_type(path.name)[0] or "application/octet-stream", duration=pr.get("duration"), width=pr.get("width"), height=pr.get("height"),
              meta={k: v for k, v in {**pr, **(meta or {})}.items() if v is not None}, tags=tags or [], origin=origin, is_original=original, parent_asset_id=parent_id)
    db.add(a)
    db.flush()
    if readonly:
        try:
            path.chmod(0o444)
        except Exception:
            pass
    if kind == "image":  # videos get their thumbnail lazily on first request (GET /assets/{id}/thumb)
        make_thumb(a)
    return a


def store_upload(db: Session, fileobj: BinaryIO, filename: str, *, project_id: int | None = None, origin: str = "imported", tags: list[str] | None = None, max_bytes: int | None = None) -> Asset:
    s = get_settings()
    tmp = s.tmp_dir / f"up-{uuid.uuid4().hex}"
    total = 0
    limit = max_bytes or 20 * 2**30
    hasher = hashlib.sha256()  # hashed while streaming so the file is never read a second time
    try:
        with open(tmp, "wb") as out:
            while chunk := fileobj.read(1 << 20):
                total += len(chunk)
                if total > limit:
                    raise AppError("File is larger than the configured upload limit", 413, "too_large")
                hasher.update(chunk)
                out.write(chunk)
        if total == 0:
            raise AppError("File is empty", 400, "bad_file")
        kind = classify(tmp, filename)
        dest_dir = _dest_dir(db, project_id, kind, origin)
        final = dest_dir / f"{uuid.uuid4().hex[:8]}_{safe_name(filename)}"
        shutil.move(str(tmp), final)
        a = register_file(db, final, safe_name(filename), kind, project_id=project_id, origin=origin, tags=tags, original=(origin == "imported"), readonly=(origin == "imported" and project_id is not None), sha256=hasher.hexdigest())
        return a
    finally:
        tmp.unlink(missing_ok=True)


def new_output_path(db: Session, project_id: int | None, kind: str, ext: str, origin: str = "generated", stem: str = "output") -> Path:
    d = _dest_dir(db, project_id, kind, origin)
    return d / f"{safe_name(stem)}_{uuid.uuid4().hex[:6]}{ext}"


def add_output(db: Session, path: Path, kind: str, *, name: str | None = None, project_id: int | None = None, origin: str = "generated", parent_id: int | None = None,
               meta: dict | None = None, tags: list[str] | None = None) -> Asset:
    return register_file(db, path, name or path.name, kind, project_id=project_id, origin=origin, parent_id=parent_id, meta=meta, tags=tags)


def get_asset(db: Session, asset_id: int) -> Asset:
    a = db.get(Asset, asset_id)
    if not a or a.deleted:
        raise NotFound("Asset")
    return a


def trash(db: Session, a: Asset) -> None:
    src = abs_path(a)
    if src.exists():
        dst = get_settings().trash_dir / f"{a.id}_{src.name}"
        try:
            src.chmod(0o644)
        except Exception:
            pass
        shutil.move(str(src), dst)
        a.path = rel_to_root(dst)
    a.deleted = True


def duplicate(db: Session, a: Asset) -> Asset:
    src = abs_path(a)
    dst = src.with_name(f"{uuid.uuid4().hex[:8]}_{safe_name('copy_of_' + a.name)}")
    shutil.copy2(src, dst)
    try:
        dst.chmod(0o644)
    except Exception:
        pass
    return register_file(db, dst, f"Copy of {a.name}", a.kind, project_id=a.project_id, origin="derived", parent_id=a.id, tags=list(a.tags or []), meta=dict(a.meta or {}))


def storage_usage(db: Session) -> dict:
    s = get_settings()
    rows = db.query(Asset).filter(Asset.deleted == False).all()  # noqa: E712
    by_kind: dict[str, int] = {}
    for a in rows:
        by_kind[a.kind] = by_kind.get(a.kind, 0) + a.size

    def dir_size(p: Path) -> int:
        return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0

    return {"assets_by_kind": by_kind, "assets_total": sum(by_kind.values()), "models": dir_size(s.models_dir), "projects": dir_size(s.projects_dir),
            "library": dir_size(s.library_dir), "trash": dir_size(s.trash_dir), "tmp": dir_size(s.tmp_dir),
            "disk_free": shutil.disk_usage(s.data_root).free}


def empty_trash() -> int:
    t = get_settings().trash_dir
    freed = 0
    for f in list(t.iterdir()) if t.exists() else []:
        freed += sum(x.stat().st_size for x in f.rglob("*") if x.is_file()) if f.is_dir() else f.stat().st_size
        shutil.rmtree(f, ignore_errors=True) if f.is_dir() else f.unlink(missing_ok=True)
    return freed
