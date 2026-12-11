"""One heavy model at a time: sequential loading, unload after use, fit checks."""
from __future__ import annotations

import logging
import threading
from typing import Callable

from ..core.errors import InsufficientResources
from . import hardware, prefs

log = logging.getLogger("creatorhub.resources")


class ResourceManager:
    def __init__(self):
        self.lock = threading.RLock()
        self.active: tuple[str, Callable[[], None]] | None = None
        self._timer: threading.Timer | None = None

    def use(self, kind: str, unload_fn: Callable[[], None]) -> None:
        """Declare that `kind` is about to be loaded. Anything else that is loaded is unloaded first."""
        with self.lock:
            if self._timer:
                self._timer.cancel()
            if self.active and self.active[0] != kind:
                log.info("unloading %s before loading %s", self.active[0], kind)
                self.unload()
            self.active = (kind, unload_fn)

    def done(self, kind: str) -> None:
        keep = float(prefs.get("keep_warm_minutes") or 0)
        low = bool(prefs.get("low_memory"))
        with self.lock:
            if not self.active or self.active[0] != kind:
                return
            if keep <= 0 or low:
                self.unload()
            else:
                if self._timer:
                    self._timer.cancel()
                self._timer = threading.Timer(keep * 60, self.unload)
                self._timer.daemon = True
                self._timer.start()

    def unload(self) -> None:
        with self.lock:
            if self.active:
                try:
                    self.active[1]()
                except Exception:  # noqa: BLE001
                    log.exception("unload failed")
                self.active = None

    def status(self) -> dict:
        return {"loaded": self.active[0] if self.active else None}


manager = ResourceManager()


def engine_env() -> dict:
    """Environment for engine subprocesses: pins them to the GPU chosen in Settings."""
    import os

    env = dict(os.environ)
    idx = prefs.get("gpu_index")
    if isinstance(idx, int) and idx >= 0:
        env["CUDA_VISIBLE_DEVICES"] = str(idx)
    return env


def device_choice() -> str:
    pref = prefs.get("device")
    if pref == "cpu":
        return "cpu"
    if pref == "gpu" and not hardware.gpus():
        raise InsufficientResources("GPU mode is selected but no NVIDIA GPU was detected. Switch to Auto or CPU in Settings.")
    return "gpu" if hardware.gpus() else "cpu"


def ensure_ram(need_mb: int, what: str) -> None:
    avail = hardware.profile()["ram_available_mb"]
    if need_mb > avail * 0.92:
        raise InsufficientResources(f"{what} needs about {need_mb} MB of RAM but only {avail} MB is free. Close other apps, enable Low-memory mode, or choose a smaller model.",
                                    {"need_mb": need_mb, "available_mb": avail})


QUALITY = {
    "draft": {"image_steps": 12, "image_scale": 0.75, "whisper": "base", "ctx": 2048},
    "balanced": {"image_steps": 22, "image_scale": 1.0, "whisper": "small", "ctx": 4096},
    "high": {"image_steps": 35, "image_scale": 1.0, "whisper": "medium", "ctx": 8192},
}


def quality() -> dict:
    q = QUALITY.get(prefs.get("quality") or "balanced", QUALITY["balanced"]).copy()
    if prefs.get("low_memory"):
        q["ctx"] = min(q["ctx"], 2048)
    return q


class PeakSampler:
    """Records peak RAM/VRAM while a task runs, so estimates can be compared with reality."""

    def __init__(self):
        self.peak_ram = 0
        self.peak_vram = 0
        self._stop = threading.Event()

    def __enter__(self):
        def loop():
            while not self._stop.is_set():
                s = hardware.live()
                self.peak_ram = max(self.peak_ram, s["ram_used_mb"])
                self.peak_vram = max(self.peak_vram, s["vram_used_mb"] or 0)
                self._stop.wait(0.3)

        self._t = threading.Thread(target=loop, daemon=True)
        self._t.start()
        return self

    def __exit__(self, *a):
        self._stop.set()
