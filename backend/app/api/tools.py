from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..ai import prompts as P
from ..core.errors import AppError
from ..db.models import Asset, ContentDraft
from ..db.session import get_db
from ..jobs.manager import manager
from ..media import ffmpeg as F
from ..media import imageops
from ..services import prefs, storage
from ..tools import local

router = APIRouter(prefix="/tools")
TXT = {"name": "text", "label": "Text", "type": "textarea"}


def _f(name, label, typ="text", **kw):
    return {"name": name, "label": label, "type": typ, **kw}


LOCAL_TOOLS = [
    {"id": "aspect_ratio", "label": "Aspect ratio calculator", "cat": "Calculators", "kind": "local", "fields": [_f("width", "Width", "number", default=1920), _f("height", "Height", "number", default=1080), _f("target_width", "Scale to width (optional)", "number")]},
    {"id": "readability", "label": "Script readability analyzer", "cat": "Analysis", "kind": "local", "fields": [_f("text", "Script or text", "textarea"), _f("wpm", "Speaking pace (words/min)", "number", default=150)]},
    {"id": "caption_quality", "label": "Caption quality checker", "cat": "Subtitles", "kind": "local", "fields": [_f("text", "SRT / VTT content", "textarea"), _f("max_cps", "Max characters per second", "number", default=17), _f("max_chars", "Max characters per line", "number", default=42)], "note": "Checks reading speed, line length and timing so captions are easier to read."},
    {"id": "repetition", "label": "Repetition detector", "cat": "Analysis", "kind": "local", "fields": [_f("text", "Text", "textarea")]},
    {"id": "originality", "label": "Content originality review", "cat": "Analysis", "kind": "local", "fields": [_f("text", "Text to check", "textarea")], "note": "Compares only with content saved in Creator Hub. Not a web plagiarism checker."},
    {"id": "subtitle_format", "label": "Subtitle formatter", "cat": "Subtitles", "kind": "local", "fields": [_f("text", "SRT / VTT / ASS content", "textarea"), _f("format", "Output", "select", options=["srt", "vtt"], default="srt"), _f("max_chars", "Max characters per line", "number", default=42), _f("max_lines", "Max lines", "number", default=2), _f("min_dur", "Min duration (s)", "number", default=0.8), _f("offset", "Shift all by (s)", "number", default=0)]},
    {"id": "text_to_subtitle", "label": "Text-to-subtitle converter", "cat": "Subtitles", "kind": "local", "fields": [_f("text", "Script text", "textarea"), _f("duration", "Total duration in seconds (optional)", "number"), _f("wpm", "Speaking pace", "number", default=160), _f("format", "Output", "select", options=["srt", "vtt"], default="srt"), _f("max_chars", "Max chars/line", "number", default=42)]},
    {"id": "color_harmony", "label": "Color palette generator", "cat": "Design", "kind": "local", "fields": [_f("hex", "Base colour", "color", default="#0071e3")]},
    {"id": "image_palette", "label": "Palette from image", "cat": "Design", "kind": "local", "fields": [_f("asset_id", "Image", "asset", accept="image"), _f("k", "Colours", "number", default=5)]},
    {"id": "video_metadata", "label": "Video metadata extractor", "cat": "Metadata", "kind": "local", "fields": [_f("asset_id", "Video or audio", "asset", accept="video,audio")]},
    {"id": "image_metadata", "label": "Image metadata viewer", "cat": "Metadata", "kind": "local", "fields": [_f("asset_id", "Image", "asset", accept="image")]},
    {"id": "hashtag_local", "label": "Hashtag extractor (rule-based)", "cat": "Ideas", "kind": "local", "fields": [_f("text", "Text", "textarea")]},
    {"id": "audio_convert", "label": "Audio converter", "cat": "Converters", "kind": "file", "op": "audio_convert", "fields": [_f("asset_id", "Audio or video", "asset", accept="audio,video"), _f("format", "Format", "select", options=["mp3", "wav", "flac", "m4a", "ogg", "opus"], default="mp3")]},
    {"id": "video_convert", "label": "Video converter", "cat": "Converters", "kind": "file", "op": "video_convert", "fields": [_f("asset_id", "Video", "asset", accept="video"), _f("format", "Format", "select", options=["mp4", "mov", "webm"], default="mp4")]},
    {"id": "image_convert", "label": "Image converter", "cat": "Converters", "kind": "file", "op": "image_convert", "fields": [_f("asset_id", "Image", "asset", accept="image"), _f("format", "Format", "select", options=["png", "jpg", "webp"], default="png")]},
    {"id": "batch_image_resize", "label": "Batch image resizer", "cat": "Batch", "kind": "batch", "op": "image_resize", "accept": "image", "fields": [_f("width", "Max width", "number", default=1080), _f("height", "Max height", "number"), _f("mode", "Mode", "select", options=["fit", "fill", "exact"], default="fit")]},
    {"id": "batch_video_resize", "label": "Batch video resizer", "cat": "Batch", "kind": "batch", "op": "video_resize", "accept": "video", "fields": [_f("height", "Output height (px)", "number", default=720)]},
]
LOCAL_IDS = {t["id"] for t in LOCAL_TOOLS}


def llm_tools() -> list[dict]:
    return [{"id": k, "label": v["label"], "cat": v["cat"], "kind": "llm", "fields": [_f("text", v["fields"][0], "textarea")] + ([_f("n", "How many", "number", default=v.get("n", 8))] if v.get("list") else [])} for k, v in P.LLM_TOOLS.items()]


@router.get("")
def list_tools(db: Session = Depends(get_db)):
    fav = set(prefs.get("favorite_tools", db) or [])
    return [{**t, "favorite": t["id"] in fav} for t in llm_tools() + LOCAL_TOOLS]


@router.post("/{tid}/favorite")
def favorite(tid: int | str, db: Session = Depends(get_db)):
    fav = list(prefs.get("favorite_tools", db) or [])
    tid = str(tid)
    fav = [f for f in fav if f != tid] if tid in fav else fav + [tid]
    prefs.set_many(db, {"favorite_tools": fav})
    return {"favorites": fav}


class RunIn(BaseModel):
    params: dict = {}
    asset_ids: list[int] = []


@router.post("/{tid}/run")
def run_tool(tid: str, body: RunIn, db: Session = Depends(get_db)):
    p = body.params
    if tid in P.LLM_TOOLS:
        if not str(p.get("text", "")).strip():
            raise AppError("Enter some text first", 400)
        return {"job_id": manager.submit("llm.assist", {"task": tid, "text": p["text"], "options": {"n": int(p["n"])} if p.get("n") else {}}, P.LLM_TOOLS[tid]["label"])}
    tool = next((t for t in LOCAL_TOOLS if t["id"] == tid), None)
    if not tool:
        raise AppError("Unknown tool", 404)
    n = lambda k, d=None: (float(p[k]) if p.get(k) not in (None, "") else d)  # noqa: E731
    if tool["kind"] == "file":
        aid = int(p["asset_id"])
        return {"job_id": manager.submit("media.op", {"op": tool["op"], "asset_id": aid, "format": p.get("format")}, tool["label"], storage.get_asset(db, aid).project_id)}
    if tool["kind"] == "batch":
        if not body.asset_ids:
            raise AppError("Select at least one file", 400)
        ids = []
        for aid in body.asset_ids[:100]:
            payload = {"op": tool["op"], "asset_id": aid, **{k: (int(v) if k in ("width", "height") and v not in (None, "") else v) for k, v in p.items() if v not in (None, "")}}
            ids.append(manager.submit("media.op", payload, f"{tool['label']} #{aid}", storage.get_asset(db, aid).project_id))
        return {"job_ids": ids}
    if tid == "aspect_ratio":
        return {"result": local.aspect_ratio(n("width", 0), n("height", 0), n("target_width"))}
    if tid == "readability":
        return {"result": local.readability(p.get("text", ""), int(n("wpm", 150)))}
    if tid == "caption_quality":
        return {"result": local.caption_quality(p.get("text", ""), n("max_cps", 17), int(n("max_chars", 42)))}
    if tid == "repetition":
        return {"result": local.repetition(p.get("text", ""))}
    if tid == "originality":
        corpus = [(f"Draft: {d.title or d.kind}", d.body) for d in db.query(ContentDraft).all()]
        for a in db.query(Asset).filter(Asset.kind == "text", Asset.deleted == False, Asset.size < 500_000).limit(200):  # noqa: E712
            try:
                corpus.append((f"File: {a.name}", storage.abs_path(a).read_text("utf-8", errors="ignore")))
            except Exception:
                pass
        return {"result": local.similarity(p.get("text", ""), corpus)}
    if tid == "subtitle_format":
        return {"result": local.format_subtitles(p.get("text", ""), "x.srt", p.get("format", "srt"), int(n("max_chars", 42)), int(n("max_lines", 2)), n("min_dur", 0.8), n("offset", 0))}
    if tid == "text_to_subtitle":
        return {"result": local.text_to_subtitles(p.get("text", ""), n("duration"), int(n("wpm", 160)), p.get("format", "srt"), int(n("max_chars", 42)))}
    if tid == "color_harmony":
        return {"result": local.harmony(p.get("hex", ""))}
    if tid == "hashtag_local":
        return {"result": local.suggest_hashtags(p.get("text", ""))}
    if tid == "image_palette":
        a = storage.get_asset(db, int(p["asset_id"]))
        return {"result": {"colors": imageops.palette(storage.abs_path(a), int(n("k", 5)))}}
    if tid == "video_metadata":
        a = storage.get_asset(db, int(p["asset_id"]))
        r = __import__("app.core.proc", fromlist=["run"]).run([F.find_exe("ffprobe") or "ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(storage.abs_path(a))])
        d = json.loads(r.stdout)
        return {"result": {"format": d.get("format", {}), "streams": [{k: s.get(k) for k in ("codec_type", "codec_name", "width", "height", "r_frame_rate", "sample_rate", "channels", "bit_rate", "duration")} for s in d.get("streams", [])]}}
    if tid == "image_metadata":
        from PIL import ExifTags, Image

        a = storage.get_asset(db, int(p["asset_id"]))
        with Image.open(storage.abs_path(a)) as im:
            exif = {ExifTags.TAGS.get(k, str(k)): str(v)[:120] for k, v in (im.getexif() or {}).items()}
            return {"result": {"format": im.format, "mode": im.mode, "width": im.width, "height": im.height, "exif": exif, "size_bytes": a.size}}
    raise AppError("Tool not runnable", 400)
