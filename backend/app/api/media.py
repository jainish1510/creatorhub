from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..ai import image as comfy
from ..ai import stt, tts
from ..core.errors import AppError
from ..db.models import Asset, ModelRecord, VoiceConsent
from ..db.session import get_db
from ..jobs.manager import manager
from ..media import edl as E
from ..media import ffmpeg as F
from ..media import subtitles as S
from ..services import estimator, hardware, pipelines as PL, prefs, storage
from .common import to_dict

router = APIRouter()


class TranscribeIn(BaseModel):
    asset_id: int
    language: str | None = None
    project_id: int | None = None


@router.post("/transcribe")
def transcribe(body: TranscribeIn, db: Session = Depends(get_db)):
    storage.get_asset(db, body.asset_id)
    return {"job_id": manager.submit("stt.transcribe", body.model_dump(), "Transcribe")}


@router.get("/audio/status")
def audio_status(db: Session = Depends(get_db)):
    import importlib.util

    return {"stt": {"engine": bool(importlib.util.find_spec("faster_whisper")), "model": stt.default_stt()}, "tts": {"engine": tts.engine_cmd() is not None, "voices": tts.voices()},
            "ffmpeg": bool(F.find_exe("ffmpeg")), "voice_cloning": {"available": False, "reason": "No voice-cloning engine is bundled. Cloning would only ever be enabled for voices with a recorded consent statement."},
            "consents": [to_dict(c) for c in db.query(VoiceConsent).all()]}


class TTSIn(BaseModel):
    text: str = Field(min_length=1, max_length=50000)
    voice_id: int | None = None
    speed: float = Field(1.0, ge=0.5, le=2.0)
    project_id: int | None = None
    name: str = "voiceover"


@router.post("/tts")
def speak(body: TTSIn):
    return {"job_id": manager.submit("tts.speak", body.model_dump(), "Voiceover")}


class ConsentIn(BaseModel):
    speaker_name: str = Field(min_length=2)
    confirm: bool
    reference_asset_id: int | None = None


@router.post("/voice/consents")
def add_consent(body: ConsentIn, db: Session = Depends(get_db)):
    if not body.confirm:
        raise AppError("You must confirm that the speaker has given permission", 400)
    c = VoiceConsent(speaker_name=body.speaker_name, statement="I confirm this speaker gave explicit permission for their voice to be reproduced.", reference_asset_id=body.reference_asset_id)
    db.add(c)
    db.flush()
    return to_dict(c)


class SyncIn(BaseModel):
    asset_id: int
    script: str = Field(min_length=3)
    language: str | None = None


@router.post("/audio/sync-subtitles")
def sync(body: SyncIn):
    return {"job_id": manager.submit("audio.sync_subtitles", body.model_dump(), "Sync subtitles to audio")}


# ---- images
@router.get("/image/status")
def image_status(db: Session = Depends(get_db)):
    hw = hardware.profile()
    ms = db.query(ModelRecord).filter(ModelRecord.task.in_(("image_generation", "image_editing")), ModelRecord.status == "ready").all()
    return {"comfyui_running": comfy.is_up(), "comfyui_configured": bool(prefs.get("comfyui_path")),
            "models": [{**to_dict(m), "estimate": estimator.image(m.name, m.size_bytes, hw)} for m in ms], "hint": comfy.HINT}


class ImgIn(BaseModel):
    prompt: str = Field(min_length=2, max_length=2000)
    negative: str = ""
    width: int = Field(512, ge=256, le=1536)
    height: int = Field(512, ge=256, le=1536)
    steps: int | None = Field(None, ge=1, le=80)
    cfg: float = Field(7, ge=1, le=20)
    seed: int = -1
    count: int = Field(1, ge=1, le=8)
    model_id: int | None = None
    init_asset_id: int | None = None
    strength: float = Field(0.6, ge=0.05, le=1)
    project_id: int | None = None


@router.post("/image/generate")
def gen_image(body: ImgIn):
    return {"job_id": manager.submit("image.generate", body.model_dump(), f"Image: {body.prompt[:40]}", body.project_id)}


@router.post("/image/enhance-prompt")
def enhance(body: dict):
    text = (body.get("prompt") or "").strip()
    if not text:
        raise AppError("Enter a prompt first", 400)
    return {"job_id": manager.submit("llm.assist", {"task": "image_prompt", "text": text}, "Enhance prompt")}


# ---- file operations
OPS = {"audio_convert", "audio_trim", "audio_merge", "audio_normalize", "audio_cleanup", "audio_mix_music", "audio_remove_silence", "video_remove_silence", "video_convert", "video_compress",
       "video_extract_audio", "video_thumbnail", "video_resize", "image_convert", "image_resize", "image_crop", "image_remove_bg", "image_replace_bg", "image_upscale", "image_inpaint", "image_meme"}


class OpIn(BaseModel):
    op: str
    asset_id: int
    asset_ids: list[int] = []
    other_asset_id: int | None = None
    format: str | None = None
    start: float | None = None
    end: float | None = None
    width: int | None = Field(None, ge=1, le=8192)
    height: int | None = Field(None, ge=1, le=8192)
    mode: str | None = None
    x: int | None = None
    y: int | None = None
    w: int | None = None
    h: int | None = None
    time: float | None = None
    best_frame: bool = False
    crf: int | None = Field(None, ge=10, le=40)
    target_mb: float | None = Field(None, gt=0, le=100000)
    resolution: str | None = None
    noise_db: float = Field(-35, le=-10, ge=-80)
    min_duration: float = Field(0.5, ge=0.1, le=10)
    padding: float = Field(0.08, ge=0, le=1)
    lufs: float = Field(-16, ge=-30, le=-5)
    strength: float = Field(12, ge=1, le=40)
    volume: float = Field(0.18, ge=0, le=2)
    duck: bool = True
    color: str | None = None
    blur: float = Field(0, ge=0, le=50)
    factor: int = Field(2, ge=2, le=4)
    radius: int = Field(5, ge=1, le=30)
    top: str = Field("", max_length=200)
    bottom: str = Field("", max_length=200)


@router.post("/media/op")
def media_op(body: OpIn, db: Session = Depends(get_db)):
    if body.op not in OPS:
        raise AppError("Unknown operation", 400)
    a = storage.get_asset(db, body.asset_id)
    want = body.op.split("_")[0]
    if want == "video" and a.kind != "video" or want == "audio" and a.kind not in ("audio", "video") or want == "image" and a.kind != "image":
        raise AppError(f"This operation needs a {want} file", 400)
    if body.format and body.format.lower().lstrip(".") not in {"mp3", "wav", "flac", "m4a", "ogg", "opus", "aac", "mp4", "mov", "mkv", "webm", "png", "jpg", "jpeg", "webp", "m4v"}:
        raise AppError("Unsupported output format", 400)
    return {"job_id": manager.submit("media.op", {k: v for k, v in body.model_dump().items() if v is not None}, body.op.replace("_", " ").title(), a.project_id)}


@router.post("/media/batch")
def batch(body: dict, db: Session = Depends(get_db)):
    ids = body.get("asset_ids") or []
    op = body.get("op")
    if not ids or op not in OPS:
        raise AppError("Choose files and an operation", 400)
    opts = {k: v for k, v in body.items() if k not in ("asset_ids",)}
    jobs = []
    for i in ids[:100]:
        OpIn(**{**opts, "asset_id": i})  # validate
        jobs.append(manager.submit("media.op", {**opts, "asset_id": i}, f"{op} #{i}", storage.get_asset(db, i).project_id))
    return {"job_ids": jobs}


# ---- video
@router.get("/video/presets")
def presets():
    return [{"id": k, **v} for k, v in E.PRESETS.items()]


class RenderIn(BaseModel):
    edl: dict
    project_id: int | None = None
    name: str = "export"
    preset: str | None = None


@router.post("/video/render")
def render(body: RenderIn):
    E.EDL(**body.edl)  # validate now so errors are immediate
    return {"job_id": manager.submit("video.render", body.model_dump(), f"Render {body.name}", body.project_id)}


class SilenceIn(BaseModel):
    asset_id: int
    noise_db: float = -35
    min_duration: float = 0.5


@router.get("/video/cues")
def video_cues(asset_id: int, db: Session = Depends(get_db)):
    """Caption cues of a transcript or subtitle asset (with word timings when the transcript has them)."""
    segs = PL.load_transcript(db, asset_id)
    cues = [{"start": float(s["start"]), "end": float(s["end"]), "text": str(s["text"]).strip(), **({"words": s["words"]} if s.get("words") else {})} for s in segs if str(s.get("text", "")).strip()]
    return {"cues": cues[:5000], "truncated": len(cues) > 5000}


@router.post("/video/silence")
def silence(body: SilenceIn, db: Session = Depends(get_db)):
    a = storage.get_asset(db, body.asset_id)
    segs = F.silence_detect(storage.abs_path(a), body.noise_db, body.min_duration, a.duration)
    return {"segments": [{"start": s, "end": e} for s, e in segs], "total_silence": round(sum(e - s for s, e in segs), 2)}


class ClipAnalyzeIn(BaseModel):
    asset_id: int
    transcript_asset_id: int
    n: int = Field(5, ge=1, le=20)
    min_duration: float = Field(20, ge=2, le=120)
    max_duration: float = Field(60, ge=3, le=180)
    aspect: str = "9:16"
    use_llm: bool = True


@router.post("/video/clips/analyze")
def clips_analyze(body: ClipAnalyzeIn):
    if body.max_duration < body.min_duration:
        raise AppError("Maximum duration must be at least the minimum", 400)
    return {"job_id": manager.submit("video.clips_analyze", body.model_dump(), "Find highlights")}


class ClipRenderIn(BaseModel):
    asset_id: int
    transcript_asset_id: int | None = None
    clips: list[dict] = Field(min_length=1, max_length=30)
    options: dict = {}
    project_id: int | None = None


@router.post("/video/clips/render")
def clips_render(body: ClipRenderIn):
    for c in body.clips:
        if float(c["end"]) <= float(c["start"]):
            raise AppError("A clip ends before it starts", 400)
    return {"job_id": manager.submit("video.clips_render", body.model_dump(), f"Render {len(body.clips)} clip(s)", body.project_id)}


# ---- subtitles
class ParseIn(BaseModel):
    content: str
    filename: str = "subs.srt"


@router.post("/subtitles/parse")
def sub_parse(body: ParseIn):
    return {"cues": S.parse(body.content, body.filename)}


class ExportIn(BaseModel):
    cues: list[dict]
    format: str = "srt"


@router.post("/subtitles/export")
def sub_export(body: ExportIn):
    return {"content": S.to_vtt(body.cues) if body.format == "vtt" else S.to_srt(body.cues)}


@router.get("/subtitles/styles")
def sub_styles():
    return S.STYLES
