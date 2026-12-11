from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..core.errors import NotFound
from ..db.models import CalendarEntry, Campaign, Goal, Idea, now
from ..db.session import get_db
from .common import to_dict

router = APIRouter(prefix="/planner")
DEFAULT_CHECKLIST = ["Script/caption finalised", "Media exported", "Thumbnail ready", "Title & description written", "Hashtags added", "Posted manually on the platform"]


class EntryIn(BaseModel):
    title: str
    platform: str = ""
    planned_at: datetime
    draft_id: int | None = None
    campaign_id: int | None = None
    status: str = "planned"
    tags: list[str] = []
    notes: str = ""
    checklist: list[dict] | None = None


@router.get("/entries")
def entries(start: datetime | None = None, end: datetime | None = None, platform: str | None = None, campaign_id: int | None = None, status: str | None = None, db: Session = Depends(get_db)):
    q = db.query(CalendarEntry)
    if start:
        q = q.filter(CalendarEntry.planned_at >= start)
    if end:
        q = q.filter(CalendarEntry.planned_at < end)
    if platform:
        q = q.filter(CalendarEntry.platform == platform)
    if campaign_id:
        q = q.filter(CalendarEntry.campaign_id == campaign_id)
    if status:
        q = q.filter(CalendarEntry.status == status)
    return [to_dict(e) for e in q.order_by(CalendarEntry.planned_at).all()]


@router.post("/entries")
def add_entry(body: EntryIn, db: Session = Depends(get_db)):
    d = body.model_dump()
    d["checklist"] = d["checklist"] or [{"text": t, "done": False} for t in DEFAULT_CHECKLIST]
    d["planned_at"] = d["planned_at"].replace(tzinfo=None)
    e = CalendarEntry(**d)
    db.add(e)
    db.flush()
    return to_dict(e)


@router.patch("/entries/{eid}")
def patch_entry(eid: int, body: dict, db: Session = Depends(get_db)):
    e = db.get(CalendarEntry, eid)
    if not e:
        raise NotFound("Entry")
    for k in ("title", "platform", "status", "tags", "notes", "checklist", "campaign_id", "posted_url", "draft_id"):
        if k in body:
            setattr(e, k, body[k])
    if "planned_at" in body:
        e.planned_at = datetime.fromisoformat(body["planned_at"].replace("Z", "")).replace(tzinfo=None)
    if body.get("status") == "posted" and not e.posted_at:
        e.posted_at = now()
    return to_dict(e)


@router.delete("/entries/{eid}")
def del_entry(eid: int, db: Session = Depends(get_db)):
    e = db.get(CalendarEntry, eid)
    if e:
        db.delete(e)
    return {"ok": True}


@router.get("/history")
def history(db: Session = Depends(get_db)):
    return [to_dict(e) for e in db.query(CalendarEntry).filter(CalendarEntry.status == "posted").order_by(CalendarEntry.posted_at.desc()).limit(200).all()]


@router.get("/campaigns")
def campaigns(db: Session = Depends(get_db)):
    out = []
    for c in db.query(Campaign).all():
        n = db.query(CalendarEntry).filter(CalendarEntry.campaign_id == c.id).count()
        done = db.query(CalendarEntry).filter(CalendarEntry.campaign_id == c.id, CalendarEntry.status == "posted").count()
        out.append({**to_dict(c), "entries": n, "posted": done})
    return out


@router.post("/campaigns")
def add_campaign(body: dict, db: Session = Depends(get_db)):
    c = Campaign(name=body.get("name", "Campaign"), goal=body.get("goal", ""), color=body.get("color", "#0071e3"))
    db.add(c)
    db.flush()
    return to_dict(c)


@router.delete("/campaigns/{cid}")
def del_campaign(cid: int, db: Session = Depends(get_db)):
    c = db.get(Campaign, cid)
    if c:
        db.delete(c)
    return {"ok": True}


@router.get("/ideas")
def ideas(db: Session = Depends(get_db)):
    return [to_dict(i) for i in db.query(Idea).order_by(Idea.id.desc()).all()]


@router.post("/ideas")
def add_idea(body: dict, db: Session = Depends(get_db)):
    i = Idea(text=body["text"], platform=body.get("platform", ""), tags=body.get("tags", []))
    db.add(i)
    db.flush()
    return to_dict(i)


@router.delete("/ideas/{iid}")
def del_idea(iid: int, db: Session = Depends(get_db)):
    i = db.get(Idea, iid)
    if i:
        db.delete(i)
    return {"ok": True}


@router.get("/goals")
def goals(db: Session = Depends(get_db)):
    return [to_dict(g) for g in db.query(Goal).all()]


@router.post("/goals")
def add_goal(body: dict, db: Session = Depends(get_db)):
    g = Goal(text=body["text"], target=float(body.get("target", 0)), current=float(body.get("current", 0)), unit=body.get("unit", "posts"))
    db.add(g)
    db.flush()
    return to_dict(g)


@router.patch("/goals/{gid}")
def patch_goal(gid: int, body: dict, db: Session = Depends(get_db)):
    g = db.get(Goal, gid)
    if not g:
        raise NotFound("Goal")
    for k in ("text", "target", "current", "unit"):
        if k in body:
            setattr(g, k, body[k])
    return to_dict(g)


@router.delete("/goals/{gid}")
def del_goal(gid: int, db: Session = Depends(get_db)):
    g = db.get(Goal, gid)
    if g:
        db.delete(g)
    return {"ok": True}


@router.get("/export.ics", response_class=PlainTextResponse)
def ics(db: Session = Depends(get_db)):
    """Calendar file so reminders appear in the user's own calendar app. Creator Hub never posts anything itself."""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Creator Hub//Planner//EN"]
    for e in db.query(CalendarEntry).all():
        s = e.planned_at
        lines += ["BEGIN:VEVENT", f"UID:creatorhub-{e.id}@local", f"DTSTAMP:{now():%Y%m%dT%H%M%SZ}", f"DTSTART:{s:%Y%m%dT%H%M%S}", f"DTEND:{s + timedelta(minutes=30):%Y%m%dT%H%M%S}",
                  f"SUMMARY:{e.title.replace(',', ' ')} [{e.platform}]", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines)
