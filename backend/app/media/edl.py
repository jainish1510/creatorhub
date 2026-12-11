"""Edit decision list -> FFmpeg filter graph. Everything user-supplied is typed and validated;
paths are passed as separate argv items, never interpolated into a shell string."""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..core.errors import AppError
from . import ffmpeg as F
from . import subtitles as S


class Crop(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    x: float = Field(0, ge=0, le=1)
    y: float = Field(0, ge=0, le=1)
    w: float = Field(1, gt=0, le=1)
    h: float = Field(1, gt=0, le=1)

    @model_validator(mode="after")
    def _inside(self):
        if self.x + self.w > 1.0001 or self.y + self.h > 1.0001:
            raise ValueError("crop must stay inside the frame")
        return self


class Clip(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)  # JSON "Infinity"/"NaN" must never reach ffmpeg

    asset_id: int
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    speed: float = Field(1.0, ge=0.25, le=4.0)
    volume: float = Field(1.0, ge=0, le=4)
    fade_in: float = Field(0, ge=0, le=10)
    fade_out: float = Field(0, ge=0, le=10)
    crop: Crop | None = None  # per-clip crop, as fractions of this clip's own frame

    @model_validator(mode="after")
    def _order(self):
        if self.end <= self.start:
            raise ValueError("clip end must be after start")
        return self


class Music(BaseModel):
    asset_id: int
    volume: float = Field(0.2, ge=0, le=2)
    duck: bool = True


class SoundClip(BaseModel):
    """A piece of sound placed on the timeline: source range [start, end) of the asset, starting at `at` seconds of the result."""
    model_config = ConfigDict(allow_inf_nan=False)
    asset_id: int
    start: float = Field(0, ge=0)
    end: float = Field(gt=0)
    at: float = Field(0, ge=0, le=86400)
    volume: float = Field(1.0, ge=0, le=4)
    fade_in: float = Field(0, ge=0, le=30)
    fade_out: float = Field(0, ge=0, le=30)
    duck: bool = False  # lower this sound while the main audio has speech

    @model_validator(mode="after")
    def _order(self):
        if self.end <= self.start:
            raise ValueError("sound end must be after start")
        return self


class Subtitles(BaseModel):
    asset_id: int | None = None
    cues: list[dict] | None = None
    style: dict | str | None = "classic"
    burn: bool = True

    @field_validator("cues")
    @classmethod
    def _cues(cls, v):
        if v is not None and len(v) > 5000:
            raise ValueError("too many subtitle cues (max 5000)")
        return v


class EDL(BaseModel):
    clips: list[Clip] = Field(min_length=1, max_length=60)
    crop: Crop | None = None
    rotate: Literal[0, 90, 180, 270] = 0
    aspect: Literal["keep", "16:9", "9:16", "1:1", "4:5", "4:3"] = "keep"
    fit: Literal["crop", "pad"] = "crop"
    focus_x: float = Field(0.5, ge=0, le=1)
    focus_y: float = Field(0.5, ge=0, le=1)
    resolution: Literal["source", "480p", "720p", "1080p", "1440p", "2160p"] = "source"
    fps: int | None = Field(None, ge=10, le=120)
    audio_replace_asset_id: int | None = None
    music: Music | None = None
    sounds: list[SoundClip] = Field(default_factory=list, max_length=40)
    subtitles: Subtitles | None = None
    normalize_audio: bool = False
    crf: int = Field(21, ge=14, le=35)
    mute: bool = False


PRESETS: dict[str, dict] = {
    "youtube_1080p": {"label": "YouTube 1080p", "aspect": "16:9", "resolution": "1080p", "crf": 19, "fit": "pad"},
    "youtube_4k": {"label": "YouTube 4K", "aspect": "16:9", "resolution": "2160p", "crf": 19, "fit": "pad"},
    "shorts_vertical": {"label": "Shorts / Reels / TikTok 9:16", "aspect": "9:16", "resolution": "1080p", "crf": 21, "fit": "crop"},
    "instagram_square": {"label": "Instagram square 1:1", "aspect": "1:1", "resolution": "1080p", "crf": 21, "fit": "crop"},
    "instagram_portrait": {"label": "Instagram portrait 4:5", "aspect": "4:5", "resolution": "1080p", "crf": 21, "fit": "crop"},
    "x_720p": {"label": "X / Twitter 720p", "aspect": "keep", "resolution": "720p", "crf": 25},
    "linkedin_1080p": {"label": "LinkedIn 1080p", "aspect": "keep", "resolution": "1080p", "crf": 23},
    "small_480p": {"label": "Small file 480p", "aspect": "keep", "resolution": "480p", "crf": 29},
}
RES = {"480p": 480, "720p": 720, "1080p": 1080, "1440p": 1440, "2160p": 2160}
ASPECT = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1), "4:5": (4, 5), "4:3": (4, 3)}


def _even(x: float) -> int:
    return max(2, int(x) // 2 * 2)


def _atempo(speed: float) -> list[str]:
    out, s = [], speed
    while s > 2.0:
        out.append("atempo=2.0")
        s /= 2.0
    while s < 0.5:
        out.append("atempo=0.5")
        s /= 0.5
    out.append(f"atempo={s:.5f}")
    return out


class Compiled(BaseModel):
    args: list[str]
    filter_complex: str
    total: float
    width: int
    height: int
    ass: str | None = None


def compile_edl(edl: EDL, info: Callable[[int], dict]) -> Compiled:
    """info(asset_id) -> {path, has_audio, width, height, duration}"""
    inputs: list[str] = []
    idx: dict[int, int] = {}

    def inp(aid: int) -> int:
        if aid not in idx:
            idx[aid] = len(inputs)
            inputs.append(info(aid)["path"])
        return idx[aid]

    first = info(edl.clips[0].asset_id)
    W, H = _even(first.get("width") or 1280), _even(first.get("height") or 720)
    fps = edl.fps or 30
    fc: list[str] = []
    total = 0.0
    for n, c in enumerate(edl.clips):
        i = inp(c.asset_id)
        meta = info(c.asset_id)
        dur_src = c.end - c.start
        dur = dur_src / c.speed
        total += dur
        cc = c.crop
        crop_f = (f",crop=trunc(iw*{cc.w:.5f}/2)*2:trunc(ih*{cc.h:.5f}/2)*2:trunc(iw*{cc.x:.5f}/2)*2:trunc(ih*{cc.y:.5f}/2)*2" if cc and (cc.w < 1 or cc.h < 1) else "")
        v = f"[{i}:v]trim=start={c.start:.3f}:end={c.end:.3f},setpts=(PTS-STARTPTS)/{c.speed:.5f}{crop_f},fps={fps},scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1"
        if c.fade_in:
            v += f",fade=t=in:st=0:d={c.fade_in:.3f}"
        if c.fade_out:
            v += f",fade=t=out:st={max(0, dur - c.fade_out):.3f}:d={c.fade_out:.3f}"
        fc.append(v + f"[v{n}]")
        fmt = "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo"
        if meta.get("has_audio") and not edl.mute:
            a = f"[{i}:a]atrim=start={c.start:.3f}:end={c.end:.3f},asetpts=PTS-STARTPTS," + ",".join(_atempo(c.speed))
            if c.volume != 1:
                a += f",volume={c.volume:.3f}"
            if c.fade_in:
                a += f",afade=t=in:st=0:d={c.fade_in:.3f}"
            if c.fade_out:
                a += f",afade=t=out:st={max(0, dur - c.fade_out):.3f}:d={c.fade_out:.3f}"
            fc.append(a + f",{fmt}[a{n}]")
        else:
            fc.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,{fmt}[a{n}]")
    n = len(edl.clips)
    fc.append("".join(f"[v{k}][a{k}]" for k in range(n)) + f"concat=n={n}:v=1:a=1[vcat][acat]")

    chain: list[str] = []
    w, h = W, H
    if edl.crop:
        c = edl.crop
        cw, ch = _even(w * c.w), _even(h * c.h)
        cx, cy = min(int(w * c.x), w - cw), min(int(h * c.y), h - ch)
        chain.append(f"crop={cw}:{ch}:{cx}:{cy}")
        w, h = cw, ch
    if edl.rotate:
        chain.append({90: "transpose=1", 180: "transpose=1,transpose=1", 270: "transpose=2"}[edl.rotate])
        if edl.rotate in (90, 270):
            w, h = h, w
    if edl.aspect != "keep":
        ar_w, ar_h = ASPECT[edl.aspect]
        target = ar_w / ar_h
        if edl.fit == "crop":
            if w / h > target:
                nw, nh = _even(h * target), h
            else:
                nw, nh = w, _even(w / target)
            x = min(max(0, int((w - nw) * edl.focus_x)), w - nw)
            y = min(max(0, int((h - nh) * edl.focus_y)), h - nh)
            chain.append(f"crop={nw}:{nh}:{x}:{y}")
        else:
            if w / h > target:
                nw, nh = w, _even(w / target)
            else:
                nw, nh = _even(h * target), h
            chain.append(f"pad={nw}:{nh}:(ow-iw)/2:(oh-ih)/2:color=black")
        w, h = nw, nh
    if edl.resolution != "source":
        short = RES[edl.resolution]
        if min(w, h) != short:
            ar = ASPECT.get(edl.aspect)
            if w <= h:
                nw, nh = short, _even(short * ar[1] / ar[0]) if ar else _even(h * short / w)
            else:
                nw, nh = (_even(short * ar[0] / ar[1]) if ar else _even(w * short / h)), short
            chain.append(f"scale={nw}:{nh}:flags=lanczos")
            w, h = nw, nh
    ass_name = None
    if edl.subtitles and edl.subtitles.burn:
        ass_name = "subs.ass"
        chain.append(f"ass={ass_name}")
    chain.append("format=yuv420p")
    fc.append(f"[vcat]{','.join(chain)}[vout]")

    audio_label = "[acat]"
    if edl.audio_replace_asset_id:
        r = inp(edl.audio_replace_asset_id)
        fc.append(f"[{r}:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,apad,atrim=0:{total:.3f},asetpts=PTS-STARTPTS[arep]")
        audio_label = "[arep]"
    if edl.sounds:
        plain, ducked = [], []
        for k, sc in enumerate(edl.sounds):
            if not info(sc.asset_id).get("has_audio"):
                raise AppError("One of the sounds on the timeline has no audio track", 400, "no_audio")
            si = inp(sc.asset_id)
            dur_s = sc.end - sc.start
            f = f"[{si}:a]atrim=start={sc.start:.3f}:end={sc.end:.3f},asetpts=PTS-STARTPTS,aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo"
            if sc.volume != 1:
                f += f",volume={sc.volume:.3f}"
            if sc.fade_in:
                f += f",afade=t=in:st=0:d={min(sc.fade_in, dur_s):.3f}"
            if sc.fade_out:
                f += f",afade=t=out:st={max(0, dur_s - sc.fade_out):.3f}:d={min(sc.fade_out, dur_s):.3f}"
            ms = int(round(sc.at * 1000))
            if ms:
                f += f",adelay={ms}|{ms}"
            fc.append(f + f"[snd{k}]")
            (ducked if sc.duck else plain).append(f"[snd{k}]")
        buses = []
        if ducked:
            fc.append("".join(ducked) + f"amix=inputs={len(ducked)}:duration=longest:normalize=0[duckbus]" if len(ducked) > 1 else f"{ducked[0]}anull[duckbus]")
            fc.append(f"{audio_label}asplit=2[amain][asc]")
            fc.append("[duckbus][asc]sidechaincompress=threshold=0.04:ratio=8:attack=20:release=400[duckd]")
            audio_label, buses = "[amain]", ["[duckd]"]
        buses += plain
        fc.append(f"{audio_label}{''.join(buses)}amix=inputs={1 + len(buses)}:duration=first:normalize=0[asnd]")
        audio_label = "[asnd]"
    if edl.music:
        m = inp(edl.music.asset_id)
        fc.append(f"[{m}:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,aloop=loop=-1:size=2147483647,atrim=0:{total:.3f},asetpts=PTS-STARTPTS,volume={edl.music.volume:.3f}[mus]")
        if edl.music.duck:
            fc.append(f"{audio_label}asplit=2[amain][asc]")
            fc.append("[mus][asc]sidechaincompress=threshold=0.04:ratio=8:attack=20:release=400[mduck]")
            fc.append("[amain][mduck]amix=inputs=2:duration=first:normalize=0[amix]")
        else:
            fc.append(f"{audio_label}[mus]amix=inputs=2:duration=first:normalize=0[amix]")
        audio_label = "[amix]"
    if edl.normalize_audio:
        fc.append(f"{audio_label}loudnorm=I=-16:TP=-1.5:LRA=11[anorm]")
        audio_label = "[anorm]"

    args: list[str] = []
    for p in inputs:
        args += ["-i", p]
    args += ["-filter_complex", ";".join(fc), "-map", "[vout]", "-map", audio_label, "-t", f"{total:.3f}"]
    args += F.video_encoder(edl.crf) + ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]
    return Compiled(args=args, filter_complex=";".join(fc), total=total, width=w, height=h, ass=ass_name)


def render(edl: EDL, info: Callable[[int], dict], dst: Path, workdir: Path, *, subtitle_cues: list[dict] | None = None, on_progress=None, cancel=None) -> Compiled:
    comp = compile_edl(edl, info)
    workdir.mkdir(parents=True, exist_ok=True)
    if comp.ass:
        cues = subtitle_cues if subtitle_cues is not None else (edl.subtitles.cues if edl.subtitles else None)
        if cues is None and edl.subtitles and edl.subtitles.asset_id:
            meta = info(edl.subtitles.asset_id)
            cues = S.parse(Path(meta["path"]).read_text("utf-8-sig"), meta["path"])
        if not cues:
            raise AppError("Subtitles were requested but no cues were provided", 400, "no_subtitles")
        (workdir / comp.ass).write_text(S.to_ass(cues, edl.subtitles.style if edl.subtitles else None, comp.width, comp.height), "utf-8")
    F.run_ff([*comp.args, str(dst)], duration=comp.total, on_progress=on_progress, cancel=cancel, cwd=workdir)
    return comp
