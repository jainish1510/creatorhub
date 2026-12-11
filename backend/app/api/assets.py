from __future__ import annotations

import json

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import String, or_
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.errors import AppError, NotFound
from ..db.models import Asset, BrandKit, Collection, ContentDraft, Project
from ..db.session import get_db
from ..media import ffmpeg as F
from ..services import prefs, storage
from .common import to_dict

router = APIRouter()


def _esc(s: str) -> str:
    """Escape LIKE wildcards so a search for "100%" or "a_b" matches literally."""
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.post("/assets/upload")
def upload(file: UploadFile = File(...), project_id: int | None = Form(None), tags: str = Form(""), db: Session = Depends(get_db)):
    limit = int(float(prefs.get("max_upload_gb", db) or 20) * 2**30)
    a = storage.store_upload(db, file.file, file.filename or "upload", project_id=project_id, tags=[t.strip() for t in tags.split(",") if t.strip()], max_bytes=limit)
    return to_dict(a)


@router.get("/assets")
def list_assets(q: str | None = Query(None, max_length=200), tag: str | None = Query(None, max_length=100), kind: str | None = None, project_id: int | None = None, origin: str | None = None, favorite: bool | None = None,
                collection_id: int | None = None, sort: str = "new", limit: int = Query(200, ge=1, le=500), offset: int = Query(0, ge=0), unassigned: bool = False, db: Session = Depends(get_db)):
    qq = db.query(Asset).filter(Asset.deleted == False)  # noqa: E712
    if q:
        like = f"%{_esc(q)}%"
        qq = qq.filter(or_(Asset.name.ilike(like, escape="\\"), Asset.tags.cast(String).ilike(like, escape="\\")))
    if kind:
        qq = qq.filter(Asset.kind.in_(kind.split(",")))
    if tag:
        qq = qq.filter(Asset.tags.cast(String).ilike(f'%"{_esc(tag)}"%', escape="\\"))
    if project_id is not None:
        qq = qq.filter(Asset.project_id == project_id)
    if unassigned:
        qq = qq.filter(Asset.project_id == None)  # noqa: E711
    if origin:
        qq = qq.filter(Asset.origin == origin)
    if favorite:
        qq = qq.filter(Asset.favorite == True)  # noqa: E712
    if collection_id:
        c = db.get(Collection, collection_id)
        qq = qq.filter(Asset.id.in_(c.asset_ids if c else []))
    order = {"new": Asset.id.desc(), "old": Asset.id.asc(), "name": Asset.name.asc(), "size": Asset.size.desc()}.get(sort, Asset.id.desc())
    total = qq.count()
    return {"total": total, "items": [to_dict(a) for a in qq.order_by(order).offset(offset).limit(limit).all()]}


@router.get("/assets/{aid}")
def get_asset(aid: int, db: Session = Depends(get_db)):
    a = storage.get_asset(db, aid)
    refs = _references(db, a)
    return {**to_dict(a), "references": refs, "children": [to_dict(c) for c in db.query(Asset).filter(Asset.parent_asset_id == aid, Asset.deleted == False).all()]}  # noqa: E712


def _references(db: Session, a: Asset) -> list[str]:
    out = []
    for b in db.query(BrandKit).all():
        if a.id in (b.logo_asset_id, b.profile_asset_id, b.intro_asset_id, b.outro_asset_id):
            out.append(f"Brand kit “{b.name}”")
    for p in db.query(Project).filter(Project.source_asset_id == a.id).all():
        out.append(f"Project “{p.name}” (source)")
    n = db.query(ContentDraft).filter(ContentDraft.source_id == a.id, ContentDraft.source_kind == "asset").count()
    if n:
        out.append(f"{n} content draft(s) derived from it")
    n = db.query(Asset).filter(Asset.parent_asset_id == a.id, Asset.deleted == False).count()  # noqa: E712
    if n:
        out.append(f"{n} derived file(s)")
    return out


class AssetPatch(BaseModel):
    name: str | None = None
    tags: list[str] | None = None
    favorite: bool | None = None
    project_id: int | None = None


@router.patch("/assets/{aid}")
def patch_asset(aid: int, body: AssetPatch, db: Session = Depends(get_db)):
    a = storage.get_asset(db, aid)
    d = body.model_dump(exclude_unset=True)
    if "name" in d:
        a.name = storage.safe_name(d["name"])  # display name only: the file on disk is untouched
    if "tags" in d:
        a.tags = sorted({t.strip() for t in d["tags"] if t.strip()})
    if "favorite" in d:
        a.favorite = d["favorite"]
    if "project_id" in d:
        a.project_id = d["project_id"]
    return to_dict(a)


@router.delete("/assets/{aid}")
def delete_asset(aid: int, force: bool = False, db: Session = Depends(get_db)):
    a = storage.get_asset(db, aid)
    refs = _references(db, a)
    if refs and not force:
        raise AppError("This asset is in use: " + "; ".join(refs), 409, "in_use", {"references": refs})
    storage.trash(db, a)
    return {"ok": True, "note": "Moved to the app's trash folder."}


@router.post("/assets/{aid}/duplicate")
def duplicate(aid: int, db: Session = Depends(get_db)):
    return to_dict(storage.duplicate(db, storage.get_asset(db, aid)))


@router.get("/assets/{aid}/file")
def file(aid: int, download: bool = False, db: Session = Depends(get_db)):
    a = storage.get_asset(db, aid)
    p = storage.abs_path(a)
    if not p.exists():
        raise NotFound("File")
    return FileResponse(p, media_type=a.mime or "application/octet-stream", filename=a.name if download else None, content_disposition_type="attachment" if download else "inline")


@router.get("/assets/{aid}/thumb")
def thumb(aid: int, db: Session = Depends(get_db)):
    a = storage.get_asset(db, aid)
    t = get_settings().data_root / "thumbs" / f"{aid}.jpg"
    if not t.exists():
        storage.make_thumb(a)
    if not t.exists():
        raise NotFound("Thumbnail")
    return FileResponse(t, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/assets/{aid}/waveform")
def waveform(aid: int, points: int = 600, db: Session = Depends(get_db)):
    a = storage.get_asset(db, aid)
    if a.kind not in ("audio", "video"):
        raise AppError("Only audio and video have waveforms", 400)
    points = max(50, min(2000, points))
    cache = get_settings().data_root / "waveforms" / f"{a.sha256 or a.id}_{points}.json"  # decoding a long file is slow: do it once
    if cache.exists():
        try:
            return {"peaks": json.loads(cache.read_text()), "duration": a.duration}
        except ValueError:
            cache.unlink(missing_ok=True)
    peaks = F.waveform_peaks(storage.abs_path(a), points)
    cache.parent.mkdir(exist_ok=True)
    cache.write_text(json.dumps(peaks))
    return {"peaks": peaks, "duration": a.duration}


@router.get("/assets/{aid}/text")
def text(aid: int, db: Session = Depends(get_db)):
    a = storage.get_asset(db, aid)
    if a.kind not in ("subtitle", "text"):
        raise AppError("Not a text asset", 400)
    p = storage.abs_path(a)
    if p.stat().st_size > 5_000_000:
        raise AppError("File is too large to edit here", 413)
    return {"content": p.read_text("utf-8-sig"), "name": a.name, "kind": a.kind}


class SaveText(BaseModel):
    content: str = Field(max_length=5_000_000)
    name: str = Field(max_length=300)
    kind: str = "text"
    project_id: int | None = None
    parent_id: int | None = None


@router.post("/assets/text")
def save_text(body: SaveText, db: Session = Depends(get_db)):
    """Saves text (scripts, subtitles) as a NEW asset. Existing files are never overwritten."""
    if body.kind not in ("text", "subtitle"):
        raise AppError("Invalid kind", 400)
    ext = ".srt" if body.kind == "subtitle" and not body.name.lower().endswith((".vtt", ".ass")) else ""
    name = storage.safe_name(body.name)
    if ext and not name.lower().endswith(ext):
        name += ext
    if not ext and "." not in name:
        name += ".txt"
    dst = storage.new_output_path(db, body.project_id, body.kind, "." + name.rsplit(".", 1)[-1], "generated", name.rsplit(".", 1)[0])
    dst.write_text(body.content, "utf-8")
    return to_dict(storage.add_output(db, dst, body.kind, name=name, project_id=body.project_id, parent_id=body.parent_id, origin="derived" if body.parent_id else "generated"))


@router.get("/storage")
def usage(db: Session = Depends(get_db)):
    return storage.storage_usage(db)


@router.post("/storage/empty-trash")
def empty_trash():
    return {"freed_bytes": storage.empty_trash()}


# ---- collections
class CollIn(BaseModel):
    name: str


@router.get("/collections")
def collections(db: Session = Depends(get_db)):
    return [to_dict(c) for c in db.query(Collection).all()]


@router.post("/collections")
def new_collection(body: CollIn, db: Session = Depends(get_db)):
    c = Collection(name=body.name.strip() or "Collection", asset_ids=[])
    db.add(c)
    db.flush()
    return to_dict(c)


@router.post("/collections/{cid}/assets/{aid}")
def coll_add(cid: int, aid: int, db: Session = Depends(get_db)):
    c = db.get(Collection, cid)
    if not c:
        raise NotFound("Collection")
    c.asset_ids = sorted(set(c.asset_ids or []) | {aid})
    return to_dict(c)


@router.delete("/collections/{cid}/assets/{aid}")
def coll_remove(cid: int, aid: int, db: Session = Depends(get_db)):
    c = db.get(Collection, cid)
    if not c:
        raise NotFound("Collection")
    c.asset_ids = [x for x in (c.asset_ids or []) if x != aid]
    return to_dict(c)


@router.delete("/collections/{cid}")
def coll_delete(cid: int, db: Session = Depends(get_db)):
    c = db.get(Collection, cid)
    if c:
        db.delete(c)
    return {"ok": True}
