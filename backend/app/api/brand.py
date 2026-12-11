from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..core.errors import NotFound
from ..db.models import BrandKit
from ..db.session import get_db
from ..services import prefs
from .common import to_dict

router = APIRouter(prefix="/brand")


class KitIn(BaseModel):
    name: str
    channel_name: str = ""
    description: str = ""
    logo_asset_id: int | None = None
    profile_asset_id: int | None = None
    intro_asset_id: int | None = None
    outro_asset_id: int | None = None
    colors: list[str] = []
    fonts: list[str] = []
    tone: str = ""
    hashtags: list[str] = []
    audience: str = ""
    thumbnail_style: dict = {}
    export_prefs: dict = {}


@router.get("")
def kits(db: Session = Depends(get_db)):
    active = prefs.get("active_brand_kit_id", db)
    return [{**to_dict(k), "active": k.id == active} for k in db.query(BrandKit).all()]


@router.post("")
def create(body: KitIn, db: Session = Depends(get_db)):
    k = BrandKit(**body.model_dump())
    db.add(k)
    db.flush()
    if db.query(BrandKit).count() == 1:
        prefs.set_many(db, {"active_brand_kit_id": k.id})
    return to_dict(k)


@router.put("/{kid}")
def update(kid: int, body: KitIn, db: Session = Depends(get_db)):
    k = db.get(BrandKit, kid)
    if not k:
        raise NotFound("Brand kit")
    for key, v in body.model_dump().items():
        setattr(k, key, v)
    return to_dict(k)


@router.post("/{kid}/activate")
def activate(kid: int, db: Session = Depends(get_db)):
    if not db.get(BrandKit, kid):
        raise NotFound("Brand kit")
    prefs.set_many(db, {"active_brand_kit_id": kid})
    return {"ok": True}


@router.delete("/{kid}")
def delete(kid: int, db: Session = Depends(get_db)):
    k = db.get(BrandKit, kid)
    if k:
        db.delete(k)
        if prefs.get("active_brand_kit_id", db) == kid:
            prefs.set_many(db, {"active_brand_kit_id": None})
    return {"ok": True}
