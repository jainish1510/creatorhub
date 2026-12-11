from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..ai import prompts as P
from ..core.errors import AppError
from ..db.models import Asset, ContentDraft
from ..db.session import get_db
from ..jobs.manager import manager
from .common import to_dict

router = APIRouter(prefix="/repurpose")


class RepIn(BaseModel):
    source_text: str = ""
    asset_id: int | None = None
    transcript_asset_id: int | None = None
    outputs: dict[str, int] = Field(min_length=1)
    brand_kit_id: int | None = None
    project_id: int | None = None
    tone: str | None = None
    audience: str | None = None


@router.post("/run")
def run(body: RepIn):
    for k, c in body.outputs.items():
        if k not in P.REPURPOSE_OUTPUTS:
            raise AppError(f"Unknown output {k}", 400)
        if not 0 <= int(c) <= 12:
            raise AppError("Counts must be between 0 and 12", 400)
    if not body.source_text.strip() and not body.transcript_asset_id:
        raise AppError("Paste a transcript/text, or choose a transcribed video or audio file", 400)
    return {"job_id": manager.submit("repurpose.run", body.model_dump(), "Repurpose", body.project_id)}


@router.get("/derived")
def derived(asset_id: int | None = None, db: Session = Depends(get_db)):
    """Everything derived from a source, grouped by output type: the provenance view."""
    q = db.query(ContentDraft).filter(ContentDraft.source_kind.in_(("asset", "text")))
    if asset_id:
        q = q.filter(ContentDraft.source_id == asset_id)
    groups: dict[str, list] = {}
    for d in q.order_by(ContentDraft.id.desc()).limit(500).all():
        groups.setdefault(d.variant_group or d.kind, []).append(to_dict(d))
    return groups
