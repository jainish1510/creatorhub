from __future__ import annotations

from datetime import timedelta

from sqlalchemy.orm import Session

from ..db.models import Asset, ContentDraft, Project, ProjectVersion, now
from ..core.errors import NotFound
from . import storage


def create(db: Session, name: str, kind: str = "general", brand_kit_id: int | None = None, notes: str = "") -> Project:
    p = Project(name=name.strip() or "Untitled project", kind=kind, brand_kit_id=brand_kit_id, notes=notes, folder="pending")
    db.add(p)
    storage.create_project_folder(db, p)
    save_version(db, p, "Created")
    return p


def get(db: Session, pid: int) -> Project:
    p = db.get(Project, pid)
    if not p:
        raise NotFound("Project")
    return p


def snapshot(db: Session, p: Project) -> dict:
    drafts = db.query(ContentDraft).filter(ContentDraft.project_id == p.id).all()
    assets = db.query(Asset).filter(Asset.project_id == p.id, Asset.deleted == False).all()  # noqa: E712
    return {"name": p.name, "notes": p.notes, "meta": p.meta, "drafts": [{"id": d.id, "title": d.title, "body": d.body, "platform": d.platform, "kind": d.kind} for d in drafts],
            "asset_ids": [a.id for a in assets]}


def save_version(db: Session, p: Project, label: str = "") -> ProjectVersion:
    last = db.query(ProjectVersion).filter(ProjectVersion.project_id == p.id).order_by(ProjectVersion.version_no.desc()).first()
    v = ProjectVersion(project_id=p.id, version_no=(last.version_no + 1) if last else 1, label=label, snapshot=snapshot(db, p))
    db.add(v)
    db.flush()
    return v


def autosave(db: Session, p: Project, min_interval_min: float = 5) -> bool:
    """Create an automatic version when content changed and the last one is old enough."""
    last = db.query(ProjectVersion).filter(ProjectVersion.project_id == p.id).order_by(ProjectVersion.version_no.desc()).first()
    snap = snapshot(db, p)
    if last and last.snapshot == snap:
        return False
    if last and now() - last.created_at < timedelta(minutes=min_interval_min):
        return False
    db.add(ProjectVersion(project_id=p.id, version_no=(last.version_no + 1) if last else 1, label="Autosave", snapshot=snap))
    return True


def restore(db: Session, p: Project, version_id: int) -> None:
    v = db.get(ProjectVersion, version_id)
    if not v or v.project_id != p.id:
        raise NotFound("Version")
    save_version(db, p, f"Before restoring v{v.version_no}")
    p.name, p.notes, p.meta = v.snapshot.get("name", p.name), v.snapshot.get("notes", ""), v.snapshot.get("meta", {})
    for d in v.snapshot.get("drafts", []):
        row = db.get(ContentDraft, d["id"])
        if row:
            row.title, row.body = d["title"], d["body"]
