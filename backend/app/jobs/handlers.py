"""Job handlers: thin wrappers that call the shared pipelines with progress/cancel wiring."""
from __future__ import annotations

import shutil
import time
from pathlib import Path

from ..ai import llm as L
from ..ai import prompts as P
from ..ai import stt, tts
from ..core.config import get_settings
from ..core.errors import AppError, ModelMissing
from ..db.models import Asset, ContentDraft, ModelRecord
from ..db.session import session_scope
from ..media import audioops, edl as E, ffmpeg as F, imageops
from ..services import pipelines as PL
from ..services import resources, storage
from . import manager as M
from .manager import JobContext, register


@register("llm.generate", "gpu")
def h_generate(ctx: JobContext):
    return PL.generate_text(ctx.payload, ctx.progress, ctx.emit, ctx.cancelled)


@register("llm.assist", "gpu")
def h_assist(ctx: JobContext):
    p = ctx.payload
    return PL.run_assist(p["task"], p["text"], p.get("options") or {}, ctx.progress, ctx.emit, ctx.cancelled, p.get("brand_kit_id"))


@register("stt.transcribe", "gpu")
def h_transcribe(ctx: JobContext):
    return PL.transcribe_asset(ctx.payload["asset_id"], ctx.payload.get("language"), ctx.progress, ctx.cancelled, ctx.payload.get("project_id"))


@register("tts.speak", "gpu")
def h_tts(ctx: JobContext):
    p = ctx.payload
    aid = PL.synth_voiceover(p["text"], p.get("voice_id"), float(p.get("speed", 1)), p.get("project_id"), ctx.progress, ctx.cancelled, p.get("name", "voiceover"))
    return {"asset_id": aid}


@register("image.generate", "gpu")
def h_image(ctx: JobContext):
    return PL.generate_images(ctx.payload, ctx.progress, ctx.cancelled, ctx.payload.get("project_id"))


@register("video.render", "cpu")
def h_render(ctx: JobContext):
    p = ctx.payload
    aid = PL.render_edl(p["edl"], p.get("project_id"), p.get("name", "export"), ctx.progress, ctx.cancelled, p.get("preset"))
    return {"asset_id": aid}


@register("video.clips_analyze", "gpu")
def h_clips_analyze(ctx: JobContext):
    p = ctx.payload
    with session_scope() as db:
        segs = PL.load_transcript(db, p["transcript_asset_id"])
    return PL.analyze_clips(p["asset_id"], segs, p, ctx.progress, ctx.cancelled)


@register("video.clips_render", "cpu")
def h_clips_render(ctx: JobContext):
    p = ctx.payload
    segs = None
    if p.get("transcript_asset_id"):
        with session_scope() as db:
            segs = PL.load_transcript(db, p["transcript_asset_id"])
    out = []
    clips = p["clips"]
    for i, c in enumerate(clips):
        ctx.check()
        out.append(PL.render_clip(p["asset_id"], float(c["start"]), float(c["end"]), {**p.get("options", {}), "focus_x": c.get("focus_x")}, segs,
                                  lambda pr, s="", i=i: ctx.progress((i + pr) / len(clips), f"Rendering clip {i + 1} of {len(clips)}"), ctx.cancelled, p.get("project_id"), c.get("name") or f"clip_{i + 1}"))
    return {"asset_ids": out}


def _src(db, aid):
    a = storage.get_asset(db, aid)
    return a, storage.abs_path(a)


@register("media.op", "cpu")
def h_media_op(ctx: JobContext):
    """One handler for file conversions and edits. Output is always a NEW asset; originals are never touched."""
    p = ctx.payload
    op = p["op"]
    prog = lambda x: ctx.progress(x, op)  # noqa: E731
    kw = {"on_progress": prog, "cancel": ctx.cancelled}
    with session_scope() as db:
        a, src = _src(db, p["asset_id"])
        pid, name, kind = a.project_id, a.name, a.kind
        extra = [storage.abs_path(storage.get_asset(db, i)) for i in p.get("asset_ids", [])]
        other = storage.abs_path(storage.get_asset(db, p["other_asset_id"])) if p.get("other_asset_id") else None
    stem = Path(name).stem
    fmt = (p.get("format") or "").lower().lstrip(".")
    info: dict = {}
    if op == "audio_convert":
        out_kind, ext = "audio", "." + (fmt or "mp3")
        dst = _dst(pid, "audio", ext, stem + "_conv")
        audioops.convert(src, dst, **kw)
    elif op == "audio_trim":
        dst = _dst(pid, "audio", ".wav" if kind == "audio" else ".wav", stem + "_trim")
        audioops.trim(src, dst, float(p["start"]), float(p["end"]), **kw)
        out_kind = "audio"
    elif op == "audio_merge":
        dst = _dst(pid, "audio", "." + (fmt or "wav"), stem + "_merged")
        audioops.merge([src, *extra], dst, **kw)
        out_kind = "audio"
    elif op == "audio_normalize":
        dst = _dst(pid, "audio", "." + (fmt or "wav"), stem + "_norm")
        audioops.normalize(src, dst, float(p.get("lufs", -16)), **kw)
        out_kind = "audio"
    elif op == "audio_cleanup":
        dst = _dst(pid, "audio", "." + (fmt or "wav"), stem + "_clean")
        audioops.cleanup(src, dst, float(p.get("strength", 12)), **kw)
        out_kind = "audio"
    elif op == "audio_mix_music":
        dst = _dst(pid, "audio", "." + (fmt or "wav"), stem + "_mix")
        audioops.mix_music(src, other, dst, float(p.get("volume", 0.18)), bool(p.get("duck", True)), **kw)
        out_kind = "audio"
    elif op == "audio_remove_silence":
        dst = _dst(pid, "audio", "." + (fmt or "wav"), stem + "_nosilence")
        info = audioops.remove_silence(src, dst, float(p.get("noise_db", -35)), float(p.get("min_duration", 0.5)), **kw)
        out_kind = "audio"
    elif op == "video_remove_silence":
        total = a_duration(p["asset_id"])
        sil = F.silence_detect(src, float(p.get("noise_db", -35)), float(p.get("min_duration", 0.6)), total)
        keep, t = [], 0.0
        pad = float(p.get("padding", 0.08))
        for s, e in sil:
            if s - t > 0.1:
                keep.append((max(0, t - pad), min(total, s + pad)))
            t = e
        if total - t > 0.1:
            keep.append((max(0, t - pad), total))
        if not keep:
            raise AppError("Everything was detected as silence", 400)
        edl = {"clips": [{"asset_id": p["asset_id"], "start": s, "end": e} for s, e in keep[:60]], "crf": 21}
        aid = PL.render_edl(edl, pid, stem + "_nosilence", ctx.progress, ctx.cancelled)
        return {"asset_id": aid, "removed_seconds": round(total - sum(e - s for s, e in keep), 1), "segments_kept": len(keep), "truncated": len(keep) > 60}
    elif op == "video_convert":
        dst = _dst(pid, "video", "." + (fmt or "mp4"), stem + "_conv")
        F.run_ff(["-i", str(src), *F.video_encoder(int(p.get("crf", 22))), "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(dst)], duration=a_duration(p["asset_id"]), **kw) if (fmt or "mp4") in ("mp4", "mov", "m4v") else \
            F.run_ff(["-i", str(src), "-c:v", "libvpx-vp9" if fmt == "webm" else "libx264", "-crf", str(p.get("crf", 30)), "-b:v", "0", "-c:a", "libopus" if fmt == "webm" else "aac", str(dst)], duration=a_duration(p["asset_id"]), **kw)
        out_kind = "video"
    elif op == "video_compress":
        dur = a_duration(p["asset_id"])
        args = ["-i", str(src)]
        scale = {"480p": 480, "720p": 720, "1080p": 1080}.get(p.get("resolution", ""))
        if scale:
            args += ["-vf", f"scale=-2:'min({scale},ih)'"]
        dst = _dst(pid, "video", ".mp4", stem + "_small")
        if p.get("target_mb"):
            vb = max(30, int((float(p["target_mb"]) * 8 * 1024 * 1024 / max(dur, 1)) / 1000 - 128))
            args += ["-c:v", "libx264", "-preset", "medium", "-b:v", f"{vb}k", "-maxrate", f"{int(vb*1.3)}k", "-bufsize", f"{vb*2}k", "-pix_fmt", "yuv420p"]
        else:
            args += F.video_encoder(int(p.get("crf", 28)), "medium")
        F.run_ff([*args, "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(dst)], duration=dur, **kw)
        out_kind = "video"
    elif op == "video_extract_audio":
        dst = _dst(pid, "audio", "." + (fmt or "mp3"), stem + "_audio")
        audioops.convert(src, dst, **kw)
        out_kind = "audio"
    elif op == "video_thumbnail":
        dst = _dst(pid, "image", ".jpg", stem + "_thumb")
        t = float(p.get("time", 1))
        if p.get("best_frame"):
            t = best_frame_time(src, a_duration(p["asset_id"]))
        F.extract_frame(src, t, dst, p.get("width"))
        out_kind, info = "image", {"time": t}
    elif op == "video_resize":
        dst = _dst(pid, "video", ".mp4", stem + f"_{p.get('height', 720)}p")
        F.run_ff(["-i", str(src), "-vf", f"scale=-2:{int(p.get('height', 720))}", *F.video_encoder(22), "-c:a", "aac", "-movflags", "+faststart", str(dst)], duration=a_duration(p["asset_id"]), **kw)
        out_kind = "video"
    elif op == "image_convert":
        dst = _dst(pid, "image", "." + (fmt or "png"), stem + "_conv")
        imageops.save(imageops.open_rgb(src), dst)
        out_kind = "image"
    elif op == "image_resize":
        dst = _dst(pid, "image", "." + (fmt or src.suffix.lstrip(".") or "png"), stem + "_resized")
        imageops.resize(src, dst, p.get("width"), p.get("height"), p.get("mode", "fit"))
        out_kind = "image"
    elif op == "image_crop":
        dst = _dst(pid, "image", src.suffix or ".png", stem + "_crop")
        imageops.crop(src, dst, int(p["x"]), int(p["y"]), int(p["w"]), int(p["h"]))
        out_kind = "image"
    elif op == "image_remove_bg":
        dst = _dst(pid, "image", ".png", stem + "_cutout")
        info = imageops.remove_background_grabcut(src, dst)
        out_kind = "image"
    elif op == "image_replace_bg":
        dst = _dst(pid, "image", ".png", stem + "_newbg")
        imageops.replace_background(src, dst, p.get("color"), other, float(p.get("blur", 0)))
        out_kind = "image"
    elif op == "image_upscale":
        dst = _dst(pid, "image", ".png", stem + "_up")
        info = imageops.upscale(src, dst, int(p.get("factor", 2)))
        out_kind = "image"
    elif op == "image_inpaint":
        dst = _dst(pid, "image", ".png", stem + "_removed")
        info = imageops.inpaint(src, other, dst, int(p.get("radius", 5)))
        out_kind = "image"
    elif op == "image_meme":
        dst = _dst(pid, "image", ".png", stem + "_meme")
        imageops.meme(src, dst, p.get("top", ""), p.get("bottom", ""))
        out_kind = "image"
    else:
        raise AppError(f"Unknown operation {op}", 400)
    ctx.check()
    dst = Path(dst)
    if op == "image_remove_bg":
        dst = dst.with_suffix(".png")
    with session_scope() as db:
        from ..db.models import EditHistory

        na = storage.add_output(db, dst, out_kind, name=dst.name, project_id=pid, origin="derived", parent_id=p["asset_id"], meta=info or None)
        db.add(EditHistory(project_id=pid, asset_id=na.id, op=op, params={k: v for k, v in p.items() if k not in ("op",)}))
        return {"asset_id": na.id, **info}


def _dst(pid, kind, ext, stem):
    with session_scope() as db:
        return storage.new_output_path(db, pid, kind, ext, "derived", stem)


def a_duration(aid: int) -> float:
    with session_scope() as db:
        return storage.get_asset(db, aid).duration or 0.0


def best_frame_time(src: Path, dur: float) -> float:
    import cv2
    import numpy as np

    cap = cv2.VideoCapture(str(src))
    best, bt = -1.0, min(1.0, dur / 2)
    try:
        for i in range(1, 13):
            t = dur * i / 13
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, fr = cap.read()
            if ok:
                g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
                s = cv2.Laplacian(g, cv2.CV_64F).var() * (0.5 + np.mean(g) / 255 * (1 - np.mean(g) / 255) * 2)
                if s > best:
                    best, bt = s, t
    finally:
        cap.release()
    return bt


@register("model.test", "gpu")
def h_model_test(ctx: JobContext):
    mid = ctx.payload["model_id"]
    with session_scope() as db:
        m = db.get(ModelRecord, mid)
        if not m:
            raise AppError("Model not found", 404)
        task, name, path, fmt = m.task, m.name, m.local_path, m.format
    t0 = time.time()
    res: dict = {}
    with resources.PeakSampler() as peak:
        try:
            if task in ("instruction", "text_generation"):
                prev = default_override.set({"id": mid})
                try:
                    llm = L.resolve_llm()
                    out = llm.chat([{"role": "user", "content": "Write one friendly sentence welcoming a new creator."}], max_tokens=40, temperature=0.3)
                finally:
                    default_override.reset(prev)
                    resources.manager.done("llm")
                res = {"output": out.strip()[:200], "tokens_per_sec": round(len(out.split()) / max(0.1, time.time() - t0) * 1.3, 1)}
            elif task == "speech_recognition":
                tmp = get_settings().tmp_dir / "stt_test.wav"
                F.run_ff(["-f", "lavfi", "-i", "sine=frequency=440:duration=2", str(tmp)])
                prev = default_override.set({"id": mid})
                try:
                    r = stt.transcribe(tmp)
                finally:
                    default_override.reset(prev)
                    tmp.unlink(missing_ok=True)
                res = {"output": "Model loaded and processed 2 s of audio", "language": r["language"]}
            elif task == "text_to_speech":
                tmp = get_settings().tmp_dir / "tts_test.wav"
                tts.synthesize("Hello from Creator Hub.", tmp, mid)
                res = {"output": f"Synthesised {tmp.stat().st_size // 1024} KB of audio"}
                tmp.unlink(missing_ok=True)
            else:
                raise AppError("Automatic testing is not available for this model type yet. Use it from its studio to verify it.", 400)
        except (ModelMissing, AppError) as e:
            with session_scope() as db:
                m = db.get(ModelRecord, mid)
                m.verified, m.test_result = "failed", {"ok": False, "error": e.message, "at": time.time()}
            raise
    res.update({"ok": True, "seconds": round(time.time() - t0, 1), "peak_ram_mb": peak.peak_ram, "peak_vram_mb": peak.peak_vram or None, "at": time.time()})
    with session_scope() as db:
        m = db.get(ModelRecord, mid)
        m.verified, m.test_result = "tested", res
    return res


import contextvars  # noqa: E402

default_override: contextvars.ContextVar = contextvars.ContextVar("default_override", default=None)


@register("workflow.run", "cpu")
def h_workflow(ctx: JobContext):
    from ..workflows import engine

    r = engine.run_execution(ctx.payload["execution_id"], ctx.progress, ctx.cancelled)
    if r["status"] == "failed":
        raise AppError(f"Step failed: {r.get('error')}", 500)
    return r


@register("repurpose.run", "gpu")
def h_repurpose(ctx: JobContext):
    p = ctx.payload
    text = p.get("source_text", "")
    src_asset = p.get("asset_id")
    if src_asset and not text:
        with session_scope() as db:
            tid = p.get("transcript_asset_id")
            if tid:
                text = " ".join(s["text"] for s in PL.load_transcript(db, tid))
    if len(text.strip()) < 40:
        raise AppError("The source is too short to repurpose. Paste a transcript or choose a transcribed video.", 400)
    with session_scope() as db:
        brand = PL.brand_dict(db, p.get("brand_kit_id"))
    llm = L.resolve_llm()
    outputs = p["outputs"]  # {id: count}
    total_steps = 1 + sum(int(c) for c in outputs.values())
    step = 0
    try:
        # 1. map-reduce a source brief so each task re-uses it instead of the whole transcript
        chunks = [text[i:i + 3500] for i in range(0, len(text), 3500)] or [text]
        brief = ""
        for i, ch in enumerate(chunks[:8]):
            ctx.check()
            ctx.progress(i / (len(chunks[:8]) * total_steps), f"Reading source ({i + 1}/{len(chunks[:8])})")
            brief_obj = L.complete_json(llm, P.build_brief(ch, brief), P.BRIEF_SCHEMA, max_tokens=900)
            brief = str(brief_obj) if not isinstance(brief_obj, str) else brief_obj
        bo = brief_obj if isinstance(brief_obj, dict) else {}
        points = bo.get("key_points") or [text[:200]]
        brief_text = f"Summary: {bo.get('summary', '')}\nKey points:\n" + "\n".join(f"- {k}" for k in points) + ("\nQuotes:\n" + "\n".join(f'- "{q}"' for q in bo.get("notable_quotes", [])) if bo.get("notable_quotes") else "")
        step = 1
        results: dict[str, list[str]] = {}
        for oid, count in outputs.items():
            spec = P.REPURPOSE_OUTPUTS.get(oid)
            count = int(count)
            if not spec or count < 1:
                continue
            results[oid] = []
            if spec.get("assist"):
                ctx.check()
                ctx.progress(step / total_steps, f"Writing {spec['label']}")
                r = PL.run_assist(spec["assist"], brief_text, {"n": count}, lambda *a: None, lambda e: None, ctx.cancelled, p.get("brand_kit_id"))
                results[oid] = r["variants"][:count] if r.get("list") else r["variants"]
                step += count
            else:
                for k in range(count):
                    ctx.check()
                    ctx.progress(step / total_steps, f"Writing {spec['label']} {k + 1}/{count}")
                    focus = points[k % len(points)]
                    params = {"type": spec["type"], "topic": f"Repurposed from a longer piece. Focus on this idea: {focus}", "source_text": brief_text, "length": "medium", "tone": p.get("tone"), "audience": p.get("audience")}
                    msgs = P.build_generate(params, brand)
                    out = llm.chat(msgs, max_tokens=1600, temperature=0.75, cancel=ctx.cancelled)
                    results[oid].append(out.strip())
                    step += 1
    finally:
        resources.manager.done("llm")
    # 2. persist as drafts that record what they were derived from
    saved = []
    with session_scope() as db:
        for oid, items in results.items():
            spec = P.REPURPOSE_OUTPUTS[oid]
            for i, body in enumerate(items):
                d = ContentDraft(project_id=p.get("project_id"), source_id=src_asset, source_kind="asset" if src_asset else "text", platform=P.CT[spec["type"]]["platform"] if spec.get("type") else "",
                                 kind=oid, title=f"{spec['label']} {i + 1}", body=body, variant_group=oid, params={"brief": brief_text[:2000]}, ai_generated=True)
                db.add(d)
                db.flush()
                saved.append(d.id)
    return {"draft_ids": saved, "groups": {k: len(v) for k, v in results.items()}, "brief": brief_text}


@register("audio.sync_subtitles", "gpu")
def h_sync(ctx: JobContext):
    import json as _json

    from ..media import subtitles as S

    p = ctx.payload
    tr = PL.transcribe_asset(p["asset_id"], p.get("language"), ctx.progress, ctx.cancelled, p.get("project_id"))
    with session_scope() as db:
        a = storage.get_asset(db, tr["transcript_asset_id"])
        d = _json.loads(storage.abs_path(a).read_text("utf-8"))
        words = [w for s in d["segments"] for w in s["words"]]
        pid = db.get(Asset, p["asset_id"]).project_id
    lines = [l.strip() for l in p["script"].splitlines() if l.strip()]
    cues = S.align_script(lines, words)
    with session_scope() as db:
        sp = storage.new_output_path(db, pid, "subtitle", ".srt", "derived", "synced")
        sp.write_text(S.to_srt(cues), "utf-8")
        na = storage.add_output(db, sp, "subtitle", name="Synced subtitles.srt", project_id=pid, origin="derived", parent_id=p["asset_id"])
        return {"asset_id": na.id, "matched": sum(1 for c in cues if c["matched"]), "total": len(cues)}


@register("backup.create", "cpu")
def h_backup(ctx: JobContext):
    from ..services import backup

    return backup.create(bool(ctx.payload.get("include_media")), ctx.progress)


@register("media.proxy", "cpu")
def h_proxy(ctx: JobContext):
    """A small, quick-to-decode copy used only for previews while editing. Exports always use the original."""
    from ..api.extras import proxy_path

    with session_scope() as db:
        a, src = _src(db, ctx.payload["asset_id"])
        dst, dur = proxy_path(a), a.duration
    tmp = dst.with_suffix(".part.mp4")
    F.run_ff(["-i", str(src), "-vf", "scale=-2:540", "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-g", "24", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(tmp)],
             duration=dur, on_progress=lambda x: ctx.progress(x, "Making a preview copy"), cancel=ctx.cancelled)
    tmp.replace(dst)
    return {"path_ready": True}
