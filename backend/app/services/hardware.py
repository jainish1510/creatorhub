from __future__ import annotations

import platform
import shutil
import time

import psutil

from ..core.config import get_settings
from ..core.proc import find_exe

_gpu_cache: dict = {"t": 0, "v": None}


def _nvml_gpus() -> list[dict]:
    try:
        import pynvml  # provided by nvidia-ml-py

        pynvml.nvmlInit()
        try:
            n = pynvml.nvmlDeviceGetCount()
            out = []
            for i in range(n):
                h = pynvml.nvmlDeviceGetHandleByIndex(i)
                mem = pynvml.nvmlDeviceGetMemoryInfo(h)
                name = pynvml.nvmlDeviceGetName(h)
                out.append({
                    "index": i, "name": name.decode() if isinstance(name, bytes) else name,
                    "vram_total_mb": mem.total // 2**20, "vram_used_mb": mem.used // 2**20, "vram_free_mb": mem.free // 2**20,
                    "driver": (lambda d: d.decode() if isinstance(d, bytes) else d)(pynvml.nvmlSystemGetDriverVersion()),
                })
            return out
        finally:
            pynvml.nvmlShutdown()
    except Exception:
        return []


def gpus(max_age: float = 1.0) -> list[dict]:
    if time.time() - _gpu_cache["t"] > max_age or _gpu_cache["v"] is None:
        _gpu_cache.update(t=time.time(), v=_nvml_gpus())
    return _gpu_cache["v"]


def tier(gpu_list: list[dict] | None = None) -> str:
    g = gpu_list if gpu_list is not None else gpus()
    if not g:
        return "cpu-only"
    v = max(x["vram_total_mb"] for x in g)
    return "gpu-4gb" if v <= 5000 else "gpu-6gb" if v <= 7000 else "gpu-8gb+"


def disks() -> list[dict]:
    s = get_settings()
    seen, out = set(), []
    for label, p in (("Data", s.data_root), ("Models", s.models_dir), ("Projects", s.projects_dir)):
        u = shutil.disk_usage(p)
        key = (u.total, u.used // 10**8)
        out.append({"label": label, "path": str(p), "total_gb": round(u.total / 2**30, 1), "free_gb": round(u.free / 2**30, 1), "same_volume_as_previous": key in seen})
        seen.add(key)
    return out


def tool_status() -> dict:
    from . import prefs

    return {
        "ffmpeg": bool(find_exe("ffmpeg")), "ffprobe": bool(find_exe("ffprobe")),
        "llama_server": bool(find_exe("llama-server")), "piper": bool(find_exe("piper")) or _has_mod("piper"),
        "faster_whisper": _has_mod("faster_whisper"), "ollama": None, "comfyui": None,
        "realesrgan": bool(find_exe("realesrgan-ncnn-vulkan")), "rembg": _has_mod("rembg"),
        "cuda_torch": None,
    }


def _has_mod(name: str) -> bool:
    import importlib.util

    return importlib.util.find_spec(name) is not None


def profile() -> dict:
    g = gpus()
    vm = psutil.virtual_memory()
    return {
        "os": f"{platform.system()} {platform.release()}", "machine": platform.machine(),
        "cpu": {"name": platform.processor() or platform.machine(), "cores_physical": psutil.cpu_count(logical=False), "cores_logical": psutil.cpu_count()},
        "ram_total_mb": vm.total // 2**20, "ram_available_mb": vm.available // 2**20,
        "gpus": g, "tier": tier(g), "disks": disks(), "tools": tool_status(),
    }


def live() -> dict:
    vm = psutil.virtual_memory()
    g = gpus(max_age=1.0)
    return {
        "cpu_percent": psutil.cpu_percent(interval=None), "ram_used_mb": (vm.total - vm.available) // 2**20, "ram_total_mb": vm.total // 2**20,
        "vram_used_mb": g[0]["vram_used_mb"] if g else None, "vram_total_mb": g[0]["vram_total_mb"] if g else None,
        "gpu_name": g[0]["name"] if g else None,
    }


def free_vram_mb() -> int:
    g = gpus(max_age=0.5)
    return max(x["vram_free_mb"] for x in g) if g else 0
