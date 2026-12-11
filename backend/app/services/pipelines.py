"""Reusable operations shared by job handlers and the workflow engine."""
from __future__ import annotations

import json
import random
import time
from pathlib import Path
from typing import Callable

from sqlalchemy.orm import Session

from ..ai import image as comfy
from ..ai import llm as L
from ..ai import prompts as P
from ..ai import stt, tts
from ..core.config import get_settings
from ..core.errors import AppError, Cancelled, ModelMissing
from ..db.models import Asset, BrandKit, ContentDraft, Generation, ModelRecord
from ..db.session import session_scope
from ..media import audioops, clipper, edl as E, ffmpeg as F, subtitles as S
from . import estimator, hardware, prefs, resources, storage

Progress = Callable[[float, str], None]
noop: Progress = lambda p, s="": None  # noqa: E731


def brand_dict(db: Session, brand_id: int | None) -> dict | None:
    bid = brand_id or prefs.get("active_brand_kit_id", db)
    b = db.get(BrandKit, bid) if bid else None
    if not b:
        return None
    return {"channel_name": b.channel_name, "description": b.description, "tone": b.tone, "audience": b.audience, "hashtags": b.hashtags, "colors": b.colors, "fonts": b.fonts}


def asset_info(db: Session, aid: int) -> dict:
    a = storage.get_asset(db, aid)
    p = storage.abs_path(a)
    if not p.exists():
        raise AppError(f"File for asset '{a.name}' is missing on disk", 404, "file_missing")
    return {"path": str(p), "has_audio": bool((a.meta or {}).get("has_audio", a.kind == "audio")), "width": a.width, "height": a.height, "duration": a.duration, "name": a.name, "kind": a.kind, "sha256": a.sha256}


# ---------------------------------------------------------------- text
def generate_text(params: dict, ctx_progress: Progress, emit: Callable[[dict], None], cancel: Callable[[], bool], kind: str = "content") -> dict:
    with session_scope() as db:
        brand = brand_dict(db, params.get("brand_kit_id"))
    llm = L.resolve_llm()
    n = max(1, min(int(params.get("variations", 1)), 5))
    variants: list[str] = []
    t0 = time.time()
    with resources.PeakSampler() as peak:
        try:
            for i in range(n):
                if cancel():
                    raise Cancelled()
                ctx_progress(i / n, f"Writing variation {i + 1} of {n}")
                p = dict(params)
                if n > 1:
                    p["variation_hint"] = P.VARIATION_HINTS[i % len(P.VARIATION_HINTS)]
                msgs = P.build_generate(p, brand)
                buf = []
                for tok in llm.stream(msgs, max_tokens=1800, temperature=0.75 + 0.05 * i, seed=(params.get("seed") or random.randint(1, 10**6)) + i, cancel=cancel):
                    buf.append(tok)
                    emit({"type": "token", "variant": i, "text": tok})
                if cancel():
                    raise Cancelled()
                variants.append("".join(buf).strip())
        finally:
            resources.manager.done("llm")
    ct = P.CT[params["type"]]
    warnings = []
    for i, v in enumerate(variants):
        if ct.get("max_chars") and len(v) > ct["max_chars"] and params["type"] != "x_post":
            warnings.append({"variant": i, "message": f"Over the {ct['max_chars']}-character limit for this platform ({len(v)})."})
        if params["type"] == "x_post" and any(len(part.strip()) > 280 for part in v.split("\n\n")):
            warnings.append({"variant": i, "message": "A post exceeds 280 characters. Edit before publishing."})
    with session_scope() as db:
        g = Generation(project_id=params.get("project_id"), kind=kind, title=params["topic"][:200], params={k: v for k, v in params.items() if k != "source_text"}, outputs=variants,
                       model_name=llm.model_label, duration_ms=int((time.time() - t0) * 1000), peak_vram_mb=peak.peak_vram or None)
        db.add(g)
        db.flush()
        gid = g.id
    return {"variants": variants, "warnings": warnings, "generation_id": gid, "model": llm.model_label, "engine": llm.name}


def run_assist(task_id: str, text: str, opts: dict, progress: Progress, emit: Callable, cancel: Callable[[], bool], brand_kit_id: int | None = None) -> dict:
    with session_scope() as db:
        brand = brand_dict(db, brand_kit_id)
    msgs, schema = P.build_assist(task_id, text, brand, **opts)
    llm = L.resolve_llm()
    try:
        progress(0.1, "Thinking")
        if schema:
            data = L.complete_json(llm, msgs, schema, max_tokens=1500)
            items = [str(x).strip() for x in data.get("items", []) if str(x).strip()] if isinstance(data, dict) else [str(x) for x in data]
            for i, it in enumerate(items):
                emit({"type": "item", "text": it})
            return {"variants": items, "list": True, "model": llm.model_label}
        buf = []
        for tok in llm.stream(msgs, max_tokens=1800, cancel=cancel):
            buf.append(tok)
            emit({"type": "token", "variant": 0, "text": tok})
        if cancel():
            raise Cancelled()
        return {"variants": ["".join(buf).strip()], "list": False, "model": llm.model_label}
    finally:
        resources.manager.done("llm")


# ---------------------------------------------------------------- transcription
def transcribe_asset(asset_id: int, language: str | None, progress: Progress, cancel: Callable[[], bool], project_id: int | None = None) -> dict:
    with session_scope() as db:
        info = asset_info(db, asset_id)
        pid = project_id if project_id is not None else db.get(Asset, asset_id).project_id
    with session_scope() as db:  # reuse an earlier transcript of the same, unchanged file
        prev = [a for a in db.query(Asset).filter(Asset.parent_asset_id == asset_id, Asset.deleted == False, Asset.kind == "text").order_by(Asset.id.desc()).all()  # noqa: E712
                if (a.meta or {}).get("transcript") and (a.meta or {}).get("lang", "") == (language or "") and (a.meta or {}).get("src_sha") == db.get(Asset, asset_id).sha256]
        sub_a = db.query(Asset).filter(Asset.parent_asset_id == asset_id, Asset.deleted == False, Asset.kind == "subtitle").order_by(Asset.id.desc()).first()  # noqa: E712
        if prev and sub_a and storage.abs_path(prev[0]).exists():
            cached = json.loads(storage.abs_path(prev[0]).read_text("utf-8"))
            progress(1.0, "Reused your earlier transcript of this file")
            return {"transcript_asset_id": prev[0].id, "subtitle_asset_id": sub_a.id, "language": cached.get("language"), "duration": cached.get("duration"), "text": " ".join(s["text"] for s in cached["segments"]),
                    "segments": len(cached["segments"]), "model": cached.get("model"), "cached": True}
    tmp = get_settings().tmp_dir / f"stt-{asset_id}-{int(time.time())}.wav"
    try:
        progress(0.02, "Extracting audio")
        F.extract_audio(Path(info["path"]), tmp, cancel=cancel)
        with resources.PeakSampler():
            tr = stt.transcribe(tmp, language=language, on_progress=lambda p: progress(0.05 + p * 0.9, "Transcribing"), cancel=cancel)
    finally:
        tmp.unlink(missing_ok=True)
    words = [w for s in tr["segments"] for w in s["words"]]
    cues = S.segment_words(words) if words else [{"start": s["start"], "end": s["end"], "text": s["text"]} for s in tr["segments"]]
    with session_scope() as db:
        jp = storage.new_output_path(db, pid, "text", ".json", "derived", f"transcript_{asset_id}")
        jp.write_text(json.dumps(tr), "utf-8")
        ja = storage.add_output(db, jp, "text", name=f"Transcript of {info['name']}.json", project_id=pid, origin="derived", parent_id=asset_id, meta={"transcript": True, "lang": language or "", "src_sha": info.get("sha256") or ""})
        sp = storage.new_output_path(db, pid, "subtitle", ".srt", "derived", f"subtitles_{asset_id}")
        sp.write_text(S.to_srt(cues), "utf-8")
        sa = storage.add_output(db, sp, "subtitle", name=f"Subtitles for {info['name']}.srt", project_id=pid, origin="derived", parent_id=asset_id)
        return {"transcript_asset_id": ja.id, "subtitle_asset_id": sa.id, "language": tr["language"], "duration": tr["duration"], "text": " ".join(s["text"] for s in tr["segments"]), "segments": len(tr["segments"]), "model": tr["model"]}


def load_transcript(db: Session, asset_id: int) -> list[dict]:
    a = storage.get_asset(db, asset_id)
    p = storage.abs_path(a)
    txt = p.read_text("utf-8-sig")
    if a.kind == "subtitle":
        return [{"start": c["start"], "end": c["end"], "text": c["text"], "words": []} for c in S.parse(txt, a.name)]
    d = json.loads(txt)
    return d["segments"] if isinstance(d, dict) else d


# ---------------------------------------------------------------- clips
def analyze_clips(asset_id: int, segments: list[dict], opts: dict, progress: Progress, cancel: Callable[[], bool]) -> dict:
    with session_scope() as db:
        info = asset_info(db, asset_id)
    src = Path(info["path"])
    progress(0.1, "Measuring audio energy")
    win = 0.5
    energy = F.pcm_rms(src, win)
    progress(0.3, "Detecting scene changes")
    scenes = F.scene_changes(src) if info["kind"] == "video" and (info.get("duration") or 0) < 3 * 3600 else []
    rate = None
    llm_note = ""
    if opts.get("use_llm", True):
        try:
            llm = L.resolve_llm()

            def rate(cands: list[dict]) -> dict[int, dict]:
                progress(0.6, "Rating candidates with the local model")
                try:
                    data = L.complete_json(llm, P.build_clip_rating(cands), P.CLIP_SCHEMA, max_tokens=1500)
                finally:
                    resources.manager.done("llm")
                return {int(r["id"]): {"score": max(0, min(10, float(r["score"]))), "title": r.get("title", ""), "reason": r.get("reason", "")} for r in data.get("ratings", []) if "id" in r and "score" in r}
        except ModelMissing as e:
            llm_note = e.message.rstrip(". ") + ". Scores use heuristics only."
        except AppError as e:
            llm_note = e.message
    progress(0.5, "Scoring candidate moments")
    try:
        res = clipper.analyze(segments, n=int(opts.get("n", 5)), min_d=float(opts.get("min_duration", 20)), max_d=float(opts.get("max_duration", 60)), energy=energy, energy_window=win,
                              scene_times=scenes, llm_rate=rate)
    except AppError as e:
        llm_note = e.message
        res = clipper.analyze(segments, n=int(opts.get("n", 5)), min_d=float(opts.get("min_duration", 20)), max_d=float(opts.get("max_duration", 60)), energy=energy, energy_window=win, scene_times=scenes)
    res["note"] = llm_note
    if opts.get("aspect", "9:16") == "9:16" and info["kind"] == "video":
        progress(0.9, "Finding speaker position")
        for c in res["clips"]:
            c["focus_x"] = clipper.suggest_focus_x(src, c["start"], c["end"])
    return res


def render_clip(asset_id: int, start: float, end: float, opts: dict, segments: list[dict] | None, progress: Progress, cancel: Callable[[], bool], project_id: int | None = None, name: str = "clip") -> int:
    with session_scope() as db:
        meta = asset_info(db, asset_id)
        src_a = db.get(Asset, asset_id)
        pid = project_id if project_id is not None else src_a.project_id
        dst = storage.new_output_path(db, pid, "video", ".mp4", "export", name)
    aspect = opts.get("aspect", "9:16")
    cues = None
    sub = None
    if opts.get("captions", True) and segments:
        words = [w for s in segments for w in (s.get("words") or [])]
        base = S.segment_words([w for w in words if w["end"] > start and w["start"] < end], max_chars=26 if aspect == "9:16" else 42, max_dur=3.0) if words else [
            {"start": s["start"], "end": s["end"], "text": s["text"]} for s in segments if s["end"] > start and s["start"] < end]
        cues = S.shift(base, 0, start, end)
        if cues:
            sub = E.Subtitles(cues=cues, style=opts.get("caption_style", "highlight" if words else "bold"))
    edl = E.EDL(clips=[E.Clip(asset_id=asset_id, start=start, end=end)], aspect=aspect, fit="crop", focus_x=opts.get("focus_x") if opts.get("focus_x") is not None else 0.5,
                resolution=opts.get("resolution", "1080p"), subtitles=sub, normalize_audio=bool(opts.get("normalize", True)), crf=int(opts.get("crf", 21)))
    comp = None
    with session_scope() as db:
        infos = {asset_id: asset_info(db, asset_id)}
    workdir = get_settings().tmp_dir / f"render-{int(time.time()*1000)}"
    try:
        comp = E.render(edl, lambda i: infos[i], dst, workdir, subtitle_cues=cues, on_progress=lambda p: progress(p, "Rendering"), cancel=cancel)
    finally:
        import shutil

        shutil.rmtree(workdir, ignore_errors=True)
    with session_scope() as db:
        a = storage.add_output(db, dst, "video", name=f"{name}.mp4", project_id=pid, origin="export", parent_id=asset_id, meta={"clip": {"start": start, "end": end}})
        from ..db.models import ExportRecord

        db.add(ExportRecord(project_id=pid, asset_id=a.id, preset=f"clip-{aspect}", kind="clip"))
        return a.id


def render_edl(edl_dict: dict, project_id: int | None, name: str, progress: Progress, cancel: Callable[[], bool], preset: str | None = None) -> int:
    d = dict(edl_dict)
    if preset:
        pr = E.PRESETS.get(preset)
        if not pr:
            raise AppError("Unknown export preset", 400)
        d.update({k: v for k, v in pr.items() if k != "label"})
    edl = E.EDL(**d)
    with session_scope() as db:
        infos = {c.asset_id: asset_info(db, c.asset_id) for c in edl.clips}
        for sc in edl.sounds:
            infos[sc.asset_id] = asset_info(db, sc.asset_id)
        for extra in (edl.audio_replace_asset_id, edl.music.asset_id if edl.music else None, edl.subtitles.asset_id if edl.subtitles else None):
            if extra:
                infos[extra] = asset_info(db, extra)
        first = db.get(Asset, edl.clips[0].asset_id)
        pid = project_id if project_id is not None else first.project_id
        dst = storage.new_output_path(db, pid, "video", ".mp4", "export", name or "export")
    workdir = get_settings().tmp_dir / f"render-{int(time.time()*1000)}"
    try:
        E.render(edl, lambda i: infos[i], dst, workdir, on_progress=lambda p: progress(p, "Rendering"), cancel=cancel)
    finally:
        import shutil

        shutil.rmtree(workdir, ignore_errors=True)
    with session_scope() as db:
        a = storage.add_output(db, dst, "video", name=f"{name or 'export'}.mp4", project_id=pid, origin="export", parent_id=edl.clips[0].asset_id)
        from ..db.models import EditHistory, ExportRecord

        db.add(ExportRecord(project_id=pid, asset_id=a.id, preset=preset or "custom", kind="video"))
        db.add(EditHistory(project_id=pid, asset_id=a.id, op="render", params={"edl": d, "preset": preset}))
        return a.id


# ---------------------------------------------------------------- image + tts
def pick_checkpoint(db: Session, model_id: int | None) -> ModelRecord:
    q = db.query(ModelRecord).filter(ModelRecord.task.in_(("image_generation", "image_editing")), ModelRecord.status == "ready")
    m = db.get(ModelRecord, model_id) if model_id else (q.filter(ModelRecord.is_default == True).first() or q.first())  # noqa: E712
    if not m:
        raise ModelMissing("No image model is installed", "image_generation", comfy.HINT)
    return m


def generate_images(p: dict, progress: Progress, cancel: Callable[[], bool], project_id: int | None = None) -> dict:
    with session_scope() as db:
        m = pick_checkpoint(db, p.get("model_id"))
        mname, mpath, msize = m.name, m.local_path, m.size_bytes
        init_path = None
        if p.get("init_asset_id"):
            init_path = str(storage.abs_path(storage.get_asset(db, p["init_asset_id"])))
        out_dir = storage.new_output_path(db, project_id, "image", ".png", "generated", "img").parent
    hw = hardware.profile()
    est = estimator.image(mname, msize, hw)
    if not est["gpu_ok"] and not est["cpu_ok"]:
        raise AppError(f"{mname} is estimated to need about {est['vram_mb']} MB of VRAM (or {est['vram_low_mb']} MB with low-VRAM mode), which this machine does not have. Choose a smaller model such as a Stable Diffusion 1.5 checkpoint.", 409, "insufficient_resources", {"estimate": est})
    q = resources.quality()
    w, h = int(p.get("width", 512)), int(p.get("height", 512))
    if w * h > 1536 * 1536 or w % 8 or h % 8:
        raise AppError("Width and height must be multiples of 8 and at most 1536 px", 400)
    comfy.ensure_running(low_vram=est.get("low_vram", False))
    ckpt = Path(mpath).name
    available = comfy.checkpoints()
    if available and ckpt not in available:
        raise AppError(f"ComfyUI does not see '{ckpt}'. Restart ComfyUI so it reloads the shared models folder.", 409, "engine_config")
    prompt = p["prompt"]
    params = {"checkpoint": ckpt, "prompt": prompt, "negative": p.get("negative", ""), "width": w, "height": h, "steps": int(p.get("steps") or q["image_steps"]), "cfg": float(p.get("cfg", 7)),
              "seed": p.get("seed", -1), "count": int(p.get("count", 1)), "init_image_path": init_path, "strength": float(p.get("strength", 0.6)), "sampler": p.get("sampler", "euler")}
    t0 = time.time()
    with resources.PeakSampler() as peak:
        try:
            files = comfy.generate(params, out_dir, on_progress=progress, cancel=cancel)
        finally:
            resources.manager.done("image")
    ids = []
    with session_scope() as db:
        for f in files:
            a = storage.add_output(db, f, "image", name=f.name, project_id=project_id, origin="generated", parent_id=p.get("init_asset_id"), meta={"prompt": prompt, "negative": params["negative"], "seed": params["seed"], "steps": params["steps"], "model": mname})
            ids.append(a.id)
        db.add(Generation(project_id=project_id, kind="image", title=prompt[:200], params={k: v for k, v in params.items() if k != "init_image_path"}, prompt=prompt, model_name=mname, seed=params["seed"],
                          outputs=ids, duration_ms=int((time.time() - t0) * 1000), peak_vram_mb=peak.peak_vram or None))
    return {"asset_ids": ids}


def synth_voiceover(text: str, voice_id: int | None, speed: float, project_id: int | None, progress: Progress, cancel: Callable[[], bool], name: str = "voiceover") -> int:
    paras = [t.strip() for t in text.replace("\r", "").split("\n\n") if t.strip()] or [text.strip()]
    with session_scope() as db:
        dst = storage.new_output_path(db, project_id, "audio", ".wav", "generated", name)
    tmp = get_settings().tmp_dir
    parts = []
    try:
        for i, para in enumerate(paras):
            progress(i / len(paras), f"Speaking paragraph {i + 1} of {len(paras)}")
            p = tmp / f"tts-{int(time.time()*1000)}-{i}.wav"
            tts.synthesize(para, p, voice_id, speed, cancel)
            parts.append(p)
        if len(parts) == 1:
            parts[0].replace(dst)
        else:
            audioops.merge(parts, dst, cancel=cancel)
    finally:
        for p in parts:
            p.unlink(missing_ok=True)
    with session_scope() as db:
        return storage.add_output(db, dst, "audio", name=f"{name}.wav", project_id=project_id, origin="generated", meta={"tts": True}).id


def assemble_slideshow(image_ids: list[int], audio_id: int | None, project_id: int | None, progress: Progress, cancel: Callable[[], bool], size: tuple[int, int] = (1920, 1080), name: str = "assembled", seconds_each: float = 4.0) -> int:
    """Still images (Ken Burns-free, simple cuts) over the voiceover; length follows the audio."""
    if not image_ids:
        raise AppError("No images to assemble", 400)
    with session_scope() as db:
        imgs = [asset_info(db, i)["path"] for i in image_ids]
        aud = asset_info(db, audio_id)["path"] if audio_id else None
        adur = (db.get(Asset, audio_id).duration if audio_id else None)
        dst = storage.new_output_path(db, project_id, "video", ".mp4", "generated", name)
    total = adur or seconds_each * len(imgs)
    each = total / len(imgs)
    W, H = size
    args: list[str] = []
    for p in imgs:
        args += ["-loop", "1", "-t", f"{each:.3f}", "-i", p]
    if aud:
        args += ["-i", aud]
    f = "".join(f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,format=yuv420p[v{i}];" for i in range(len(imgs)))
    f += "".join(f"[v{i}]" for i in range(len(imgs))) + f"concat=n={len(imgs)}:v=1:a=0[vout]"
    amap = ["-map", f"{len(imgs)}:a", "-c:a", "aac", "-b:a", "192k"] if aud else []
    F.run_ff([*args, "-filter_complex", f, "-map", "[vout]", *amap, "-t", f"{total:.3f}", *F.video_encoder(22), "-movflags", "+faststart", str(dst)], duration=total, on_progress=lambda p: progress(p, "Assembling video"), cancel=cancel)
    with session_scope() as db:
        return storage.add_output(db, dst, "video", name=f"{name}.mp4", project_id=project_id, origin="generated").id
