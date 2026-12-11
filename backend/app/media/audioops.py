from __future__ import annotations

from pathlib import Path

from ..core.errors import AppError
from . import ffmpeg as F

AUDIO_CODECS = {".mp3": ["-c:a", "libmp3lame", "-q:a", "2"], ".wav": ["-c:a", "pcm_s16le"], ".flac": ["-c:a", "flac"], ".m4a": ["-c:a", "aac", "-b:a", "192k"],
                ".ogg": ["-c:a", "libvorbis", "-q:a", "5"], ".opus": ["-c:a", "libopus", "-b:a", "128k"], ".aac": ["-c:a", "aac", "-b:a", "192k"]}


def _codec(dst: Path) -> list[str]:
    c = AUDIO_CODECS.get(dst.suffix.lower())
    if not c:
        raise AppError(f"Unsupported audio format {dst.suffix}", 400)
    return c


def convert(src: Path, dst: Path, **kw) -> None:
    F.run_ff(["-i", str(src), "-vn", *_codec(dst), str(dst)], **kw)


def trim(src: Path, dst: Path, start: float, end: float, **kw) -> None:
    if end <= start:
        raise AppError("End must be after start", 400)
    F.run_ff(["-i", str(src), "-vn", "-ss", f"{start:.3f}", "-to", f"{end:.3f}", *_codec(dst), str(dst)], **kw)


def merge(srcs: list[Path], dst: Path, **kw) -> None:
    if len(srcs) < 2:
        raise AppError("Pick at least two audio files", 400)
    args: list[str] = []
    for s in srcs:
        args += ["-i", str(s)]
    f = "".join(f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo[a{i}];" for i in range(len(srcs)))
    f += "".join(f"[a{i}]" for i in range(len(srcs))) + f"concat=n={len(srcs)}:v=0:a=1[out]"
    F.run_ff([*args, "-filter_complex", f, "-map", "[out]", *_codec(dst), str(dst)], **kw)


def normalize(src: Path, dst: Path, target_lufs: float = -16, **kw) -> None:
    F.run_ff(["-i", str(src), "-vn", "-af", f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11", *_codec(dst), str(dst)], **kw)


def cleanup(src: Path, dst: Path, strength: float = 12, **kw) -> None:
    """FFmpeg high-pass + FFT denoise. Classical DSP, not an ML denoiser."""
    F.run_ff(["-i", str(src), "-vn", "-af", f"highpass=f=80,afftdn=nr={max(0.01, min(strength, 40))}:nf=-30", *_codec(dst), str(dst)], **kw)


def mix_music(voice: Path, music: Path, dst: Path, music_volume: float = 0.18, duck: bool = True, **kw) -> None:
    f = f"[1:a]aloop=loop=-1:size=2147483647,volume={music_volume:.3f}[m];"
    if duck:
        f += "[0:a]asplit=2[v][sc];[m][sc]sidechaincompress=threshold=0.04:ratio=8:attack=20:release=400[md];[v][md]amix=inputs=2:duration=first:normalize=0[out]"
    else:
        f += "[0:a][m]amix=inputs=2:duration=first:normalize=0[out]"
    F.run_ff(["-i", str(voice), "-i", str(music), "-filter_complex", f, "-map", "[out]", *_codec(dst), str(dst)], **kw)


def remove_silence(src: Path, dst: Path, noise_db: float = -35, min_dur: float = 0.5, **kw) -> dict:
    from ..services.storage import probe

    total = probe(src).get("duration") or 0
    sil = F.silence_detect(src, noise_db, min_dur, total)
    keep, t = [], 0.0
    for s, e in sil:
        if s - t > 0.05:
            keep.append((t, s))
        t = e
    if total - t > 0.05:
        keep.append((t, total))
    if not keep:
        raise AppError("Everything was detected as silence. Try a lower threshold.", 400)
    f = "".join(f"[0:a]atrim={s:.3f}:{e:.3f},asetpts=PTS-STARTPTS[a{i}];" for i, (s, e) in enumerate(keep))
    f += "".join(f"[a{i}]" for i in range(len(keep))) + f"concat=n={len(keep)}:v=0:a=1[out]"
    F.run_ff(["-i", str(src), "-filter_complex", f, "-map", "[out]", *_codec(dst), str(dst)], **kw)
    return {"removed_seconds": round(total - sum(e - s for s, e in keep), 2), "segments_kept": len(keep)}
