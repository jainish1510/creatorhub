from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..core.errors import NotFound
from ..db.models import AnalysisNote, AnalyticsImport, ContentDraft
from ..db.session import get_db
from ..tools import local
from .common import to_dict

router = APIRouter(prefix="/growth")


class TitleIn(BaseModel):
    titles: list[str]
    keyword: str = ""


@router.post("/titles")
def titles(body: TitleIn):
    res = [local.analyze_title(t, body.keyword) for t in body.titles if t.strip()]
    res.sort(key=lambda r: -r["rule_score"])
    return {"results": res, "label": "rule-based checklist (not a performance prediction)"}


@router.post("/hook")
def hook(body: dict):
    return local.analyze_hook(body.get("text", ""))


@router.post("/keywords")
def keywords(body: dict):
    return local.organize_keywords(body.get("text", ""))


@router.post("/hashtags")
def hashtags(body: dict):
    return local.suggest_hashtags(body.get("text", ""))


class ItemIn(BaseModel):
    kind: str
    title: str = ""
    data: dict = {}
    ai_estimate: bool = False


@router.get("/items")
def items(kind: str | None = None, db: Session = Depends(get_db)):
    q = db.query(AnalysisNote).order_by(AnalysisNote.id.desc())
    if kind:
        q = q.filter(AnalysisNote.kind == kind)
    return [to_dict(i) for i in q.all()]


@router.post("/items")
def add_item(body: ItemIn, db: Session = Depends(get_db)):
    i = AnalysisNote(**body.model_dump())
    db.add(i)
    db.flush()
    return to_dict(i)


@router.put("/items/{iid}")
def put_item(iid: int, body: ItemIn, db: Session = Depends(get_db)):
    i = db.get(AnalysisNote, iid)
    if not i:
        raise NotFound("Item")
    i.title, i.data = body.title, body.data
    return to_dict(i)


@router.delete("/items/{iid}")
def del_item(iid: int, db: Session = Depends(get_db)):
    i = db.get(AnalysisNote, iid)
    if i:
        db.delete(i)
    return {"ok": True}


class CsvIn(BaseModel):
    csv: str
    platform: str = ""
    filename: str = "analytics.csv"


@router.post("/analytics/import")
def import_csv(body: CsvIn, db: Session = Depends(get_db)):
    parsed = local.import_analytics(body.csv)
    row = AnalyticsImport(platform=body.platform, filename=body.filename, columns=parsed["columns"], rows=parsed["rows"])
    db.add(row)
    db.flush()
    return {"id": row.id, "columns": row.columns, "rows": len(row.rows)}


@router.get("/analytics")
def analytics(db: Session = Depends(get_db)):
    out = []
    for a in db.query(AnalyticsImport).order_by(AnalyticsImport.id.desc()).all():
        nums = {}
        for c in a.columns:
            vals = []
            for r in a.rows:
                try:
                    vals.append(float(str(r.get(c, "")).replace(",", "").replace("%", "")))
                except ValueError:
                    pass
            if len(vals) >= max(1, len(a.rows) // 2):
                nums[c] = {"sum": round(sum(vals), 2), "avg": round(sum(vals) / len(vals), 2), "max": max(vals), "min": min(vals)}
        out.append({"id": a.id, "platform": a.platform, "filename": a.filename, "columns": a.columns, "n_rows": len(a.rows), "preview": a.rows[:10], "numeric": nums, "created_at": a.created_at.isoformat(), "source": "imported platform data"})
    return out


@router.delete("/analytics/{aid}")
def del_analytics(aid: int, db: Session = Depends(get_db)):
    a = db.get(AnalyticsImport, aid)
    if a:
        db.delete(a)
    return {"ok": True}
