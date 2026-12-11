from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

from ..core.errors import ModelMissing
from ..core.proc import find_exe, run
from ..services import prefs

_nvenc_ok: bool | None = None
INSTALL_HINT = "Install FFmpeg (Windows: `winget install Gyan.FFmpeg`) or place ffmpeg.exe and ffprobe.exe in the app's bin folder."


def ff() -> str:
    exe = find_exe("ffmpeg")
    if not exe:
        raise ModelMissing("FFmpeg is not installed", "engine", INSTALL_HINT)
    return exe


def run_ff(args: list[str], *, duration: float | None = None, on_progress: Callable[[float], None] | None = None,
           cancel: Callable[[], bool] | None = None, cwd: str | Path | None = None, timeout: float | None = None) -> None:
    cmd = [ff(), "-y", "-hide_banner", "-nostats", "-loglevel", "error", "-progress", "pipe:1", *args]

    def on_line(line: str) -> None:
        if on_progress and duration and line.startswith("out_time_us="):
            try:
                on_progress(min(0.999, max(0.0, int(line.split("=", 1)[1]) / 1e6 / duration)))
            except ValueError:
                pass

    run(cmd, cwd=cwd, cancel=cancel, on_stdout_line=on_line, timeout=timeout)


def nvenc_available() -> bool:
    global _nvenc_ok
    if _nvenc_ok is None:
        try:
            run([ff(), "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.1", "-c:v", "h264_nvenc", "-f", "null", "-"], timeout=20)
            _nvenc_ok = True
        except Exception:
            _nvenc_ok = False
    return _nvenc_ok


def video_encoder(crf: int = 21, preset: str = "veryfast") -> list[str]:
    if prefs.get("device") != "cpu" and nvenc_available():
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", str(crf), "-b:v", "0", "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p"]


def extract_audio(src: Path, dst: Path, sr: int = 16000, mono: bool = True, **kw) -> None:
    run_ff(["-i", str(src), "-vn", "-ac", "1" if mono else "2", "-ar", str(sr), "-c:a", "pcm_s16le", str(dst)], **kw)


def extract_frame(src: Path, t: float, dst: Path, width: int | None = None) -> None:
    vf = [f"scale={int(width)}:-2"] if width else []
    run_ff(["-ss", f"{max(0, t):.3f}", "-i", str(src), "-frames:v", "1", *(["-vf", ",".join(vf)] if vf else []), "-q:v", "2", str(dst)])


def silence_detect(src: Path, noise_db: float = -35, min_dur: float = 0.5, total: float | None = None) -> list[tuple[float, float]]:
    r = run([ff(), "-hide_banner", "-nostats", "-i", str(src), "-vn", "-af", f"silencedetect=noise={noise_db}dB:d={min_dur}", "-f", "null", "-"], timeout=3600)
    out, start = [], None
    for line in r.stderr.splitlines():
        m = re.search(r"silence_start: (-?[\d.]+)", line)
        if m:
            start = max(0.0, float(m.group(1)))
        m = re.search(r"silence_end: ([\d.]+)", line)
        if m and start is not None:
            out.append((start, float(m.group(1))))
            start = None
    if start is not None and total:
        out.append((start, total))
    return out


def scene_changes(src: Path, threshold: float = 0.3) -> list[float]:
    r = run([ff(), "-hide_banner", "-nostats", "-i", str(src), "-an", "-vf", f"select='gt(scene,{threshold})',showinfo", "-f", "null", "-"], timeout=3600)
    return [float(m.group(1)) for m in re.finditer(r"pts_time:([\d.]+)", r.stderr)]


def pcm_rms(src: Path, window: float = 0.5, sr: int = 8000) -> list[float]:
    """RMS energy per window (0..1) — used for highlight scoring and waveforms."""
    import numpy as np
    import subprocess

    p = subprocess.run([ff(), "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"], capture_output=True, shell=False, timeout=3600)
    if p.returncode != 0 or not p.stdout:
        return []
    x = np.frombuffer(p.stdout, dtype=np.int16).astype("float32") / 32768.0
    n = int(sr * window)
    if len(x) < n:
        return [float(np.sqrt((x**2).mean()))] if len(x) else []
    k = len(x) // n
    return [float(v) for v in np.sqrt((x[: k * n].reshape(k, n) ** 2).mean(axis=1))]


def waveform_peaks(src: Path, points: int = 600) -> list[float]:
    import numpy as np
    import subprocess

    p = subprocess.run([ff(), "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True, shell=False, timeout=3600)
    if not p.stdout:
        return []
    x = np.abs(np.frombuffer(p.stdout, dtype=np.int16).astype("float32") / 32768.0)
    k = max(1, len(x) // points)
    n = len(x) // k
    peaks = x[: n * k].reshape(n, k).max(axis=1)
    m = float(peaks.max()) or 1.0
    return [round(float(v) / m, 3) for v in peaks]
