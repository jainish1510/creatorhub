from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..ai import prompts as P
from ..core.errors import AppError, NotFound
from ..db.models import ContentDraft, Generation
from ..db.session import get_db
from ..jobs.manager import manager
from .common import to_dict

router = APIRouter()


@router.get("/content/types")
def types():
    return {"types": [{k: v for k, v in c.items() if k not in ("structure",)} for c in P.CONTENT_TYPES],
            "assist": [{"id": k, "label": v["label"], "input": v["input"], "list": bool(v.get("list")), "options": v.get("options", [])} for k, v in P.ASSIST_TASKS.items()],
            "repurpose_outputs": [{"id": k, **v} for k, v in P.REPURPOSE_OUTPUTS.items()]}


class GenIn(BaseModel):
    type: str
    topic: str = Field(min_length=3, max_length=4000)
    platform: str | None = None
    audience: str | None = None
    tone: str | None = None
    length: str = "medium"
    language: str | None = None
    style: str | None = None
    cta: str | None = None
    hashtags: str = "none"
    variations: int = Field(1, ge=1, le=5)
    brand_kit_id: int | None = None
    project_id: int | None = None
    source_text: str | None = None
    seed: int | None = None


@router.post("/content/generate")
def generate(body: GenIn):
    if body.type not in P.CT:
        raise AppError("Unknown content type", 400)
    return {"job_id": manager.submit("llm.generate", body.model_dump(), f"{P.CT[body.type]['label']}: {body.topic[:40]}", body.project_id)}


class AssistIn(BaseModel):
    task: str
    text: str = Field(min_length=1, max_length=40000)
    options: dict = {}
    brand_kit_id: int | None = None


@router.post("/content/assist")
def assist(body: AssistIn):
    if body.task not in P.ASSIST_TASKS and body.task not in P.LLM_TOOLS:
        raise AppError("Unknown assistant task", 400)
    t = P.ASSIST_TASKS.get(body.task) or P.LLM_TOOLS[body.task]
    return {"job_id": manager.submit("llm.assist", body.model_dump(), t["label"])}


class DraftIn(BaseModel):
    title: str = ""
    body: str
    platform: str = ""
    kind: str = ""
    project_id: int | None = None
    source_id: int | None = None
    source_kind: str = ""
    status: str = "draft"
    tags: list[str] = []
    ai_generated: bool = True
    variant_group: str = ""
    params: dict = {}


@router.get("/drafts")
def drafts(project_id: int | None = None, status: str | None = None, platform: str | None = None, source_id: int | None = None, q: str | None = None, db: Session = Depends(get_db)):
    qq = db.query(ContentDraft)
    if project_id:
        qq = qq.filter(ContentDraft.project_id == project_id)
    if status:
        qq = qq.filter(ContentDraft.status == status)
    if platform:
        qq = qq.filter(ContentDraft.platform == platform)
    if source_id:
        qq = qq.filter(ContentDraft.source_id == source_id)
    if q:
        qq = qq.filter(ContentDraft.body.ilike(f"%{q}%") | ContentDraft.title.ilike(f"%{q}%"))
    return [to_dict(d) for d in qq.order_by(ContentDraft.updated_at.desc()).limit(500).all()]


@router.post("/drafts")
def create_draft(body: DraftIn, db: Session = Depends(get_db)):
    d = ContentDraft(**body.model_dump())
    db.add(d)
    db.flush()
    return to_dict(d)


@router.patch("/drafts/{did}")
def patch_draft(did: int, body: dict, db: Session = Depends(get_db)):
    d = db.get(ContentDraft, did)
    if not d:
        raise NotFound("Draft")
    for k in ("title", "body", "platform", "status", "tags", "project_id", "kind"):
        if k in body:
            setattr(d, k, body[k])
    if "body" in body:
        d.ai_generated = d.ai_generated and body.get("keep_ai_flag", True)
    return to_dict(d)


@router.delete("/drafts/{did}")
def delete_draft(did: int, db: Session = Depends(get_db)):
    d = db.get(ContentDraft, did)
    if d:
        db.delete(d)
    return {"ok": True}


@router.get("/generations")
def generations(kind: str | None = None, limit: int = 30, db: Session = Depends(get_db)):
    q = db.query(Generation).order_by(Generation.id.desc())
    if kind:
        q = q.filter(Generation.kind == kind)
    return [to_dict(g) for g in q.limit(min(limit, 200)).all()]
