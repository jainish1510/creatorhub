from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..db.models import Asset, ContentDraft, ExportRecord, Project, ProjectVersion, EditHistory
from ..db.session import get_db
from ..services import projects as svc
from .common import to_dict

router = APIRouter(prefix="/projects")


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: str = "general"
    brand_kit_id: int | None = None
    notes: str = ""


class ProjectPatch(BaseModel):
    name: str | None = None
    notes: str | None = None
    status: str | None = None
    brand_kit_id: int | None = None
    favorite: bool | None = None


@router.get("")
def list_projects(q: str | None = None, db: Session = Depends(get_db)):
    qq = db.query(Project)
    if q:
        qq = qq.filter(Project.name.ilike(f"%{q}%"))
    return [to_dict(p) for p in qq.order_by(Project.updated_at.desc()).all()]


@router.post("")
def create_project(body: ProjectIn, db: Session = Depends(get_db)):
    return to_dict(svc.create(db, body.name, body.kind, body.brand_kit_id, body.notes))


@router.get("/{pid}")
def get_project(pid: int, db: Session = Depends(get_db)):
    p = svc.get(db, pid)
    assets = db.query(Asset).filter(Asset.project_id == pid, Asset.deleted == False).order_by(Asset.id.desc()).all()  # noqa: E712
    return {**to_dict(p), "assets": [to_dict(a) for a in assets], "drafts": [to_dict(d) for d in db.query(ContentDraft).filter(ContentDraft.project_id == pid).order_by(ContentDraft.id.desc()).all()],
            "exports": [to_dict(e) for e in db.query(ExportRecord).filter(ExportRecord.project_id == pid).order_by(ExportRecord.id.desc()).all()],
            "history": [to_dict(e) for e in db.query(EditHistory).filter(EditHistory.project_id == pid).order_by(EditHistory.id.desc()).limit(50).all()]}


@router.patch("/{pid}")
def patch_project(pid: int, body: ProjectPatch, db: Session = Depends(get_db)):
    p = svc.get(db, pid)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(p, k, v)
    svc.autosave(db, p)
    return to_dict(p)


@router.put("/{pid}/state")
def put_state(pid: int, body: dict, db: Session = Depends(get_db)):
    """Editor autosave: studios store their working state (timeline, thumbnail layers…) under project.meta."""
    p = svc.get(db, pid)
    if len(str(body)) > 2_000_000:
        raise AppError("State is too large", 413)
    p.meta = {**(p.meta or {}), **body}
    svc.autosave(db, p)
    return {"ok": True}


@router.get("/{pid}/versions")
def versions(pid: int, db: Session = Depends(get_db)):
    svc.get(db, pid)
    return [{**to_dict(v, ("snapshot",)), "drafts": len(v.snapshot.get("drafts", [])), "assets": len(v.snapshot.get("asset_ids", []))} for v in db.query(ProjectVersion).filter(ProjectVersion.project_id == pid).order_by(ProjectVersion.version_no.desc()).all()]


@router.post("/{pid}/versions")
def new_version(pid: int, body: dict | None = None, db: Session = Depends(get_db)):
    p = svc.get(db, pid)
    return to_dict(svc.save_version(db, p, (body or {}).get("label", "Manual save")), )


@router.post("/{pid}/versions/{vid}/restore")
def restore(pid: int, vid: int, db: Session = Depends(get_db)):
    svc.restore(db, svc.get(db, pid), vid)
    return {"ok": True}


@router.delete("/{pid}")
def delete_project(pid: int, db: Session = Depends(get_db)):
    """Removes the project record only. Files stay on disk in the project folder so nothing is lost by accident."""
    p = svc.get(db, pid)
    db.query(Asset).filter(Asset.project_id == pid).update({Asset.project_id: None})
    db.query(ProjectVersion).filter(ProjectVersion.project_id == pid).delete()
    db.delete(p)
    return {"ok": True, "note": f"Files remain in the folder {p.folder}"}
