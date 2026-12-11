"""Hardware-fit estimates. These are rough, labelled estimates, not guarantees.
The app records real peak usage after runs so the numbers can be compared."""
from __future__ import annotations

import re

MB = 2**20
QUANT_BITS = {"Q2": 3.0, "Q3": 3.9, "Q4": 4.85, "Q5": 5.7, "Q6": 6.6, "Q8": 8.5, "F16": 16, "BF16": 16, "F32": 32, "IQ2": 2.6, "IQ3": 3.3, "IQ4": 4.5}
QUANT_RE = re.compile(r"(?<![A-Za-z0-9])((?:IQ|Q)\d(?:_[A-Z0-9]+)*|F16|BF16|F32|fp16|int8|nf4)(?![A-Za-z0-9])", re.I)


def parse_quant(name: str) -> str:
    m = QUANT_RE.search(name.replace("-", "_").replace(".", "_") if False else name)
    return m.group(1).upper() if m else ""


def parse_params_b(name: str) -> float | None:
    m = re.search(r"(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)\s*[bB](?![A-Za-z])", name)
    return float(m.group(1)) if m else None


def _quant_bits(q: str) -> float:
    for k, v in QUANT_BITS.items():
        if q.upper().startswith(k):
            return v
    return 4.85


def _speed(vram_ok: bool, partial: bool, params_b: float) -> str:
    if vram_ok:
        return "fast"
    if partial:
        return "usable"
    return "usable" if params_b <= 3.5 else "slow" if params_b <= 8.5 else "not_recommended"


def llm(size_bytes: int, name: str, hw: dict, ctx: int = 4096) -> dict:
    q = parse_quant(name)
    params = parse_params_b(name) or max(0.3, size_bytes * 8 / _quant_bits(q) / 1e9)
    w = size_bytes / MB
    kv = ctx * 0.04 * params
    vram_full = w + kv + 300
    ram_cpu = w + kv + 500
    gpus = hw.get("gpus") or []
    free = max((g["vram_free_mb"] for g in gpus), default=0)
    total = max((g["vram_total_mb"] for g in gpus), default=0)
    budget = free * 0.9
    fits = bool(gpus) and vram_full <= budget
    layers = 28 if params < 3 else 32 if params < 10 else 40
    frac = max(0.0, min(1.0, (budget - kv - 300) / w)) if gpus else 0.0
    partial = bool(gpus) and not fits and frac >= 0.25
    ram_total, ram_avail = hw.get("ram_total_mb", 8192), hw.get("ram_available_mb", 4096)
    cpu_ok = ram_cpu <= ram_avail * 0.85
    notes = []
    if not gpus:
        notes.append("No NVIDIA GPU detected: runs on CPU.")
    if partial:
        notes.append(f"Partial GPU offload (~{int(frac*100)}% of layers).")
    if not cpu_ok and not fits:
        notes.append("Needs more free RAM than currently available; close other apps or choose a smaller quantization.")
    return {
        "vram_mb": int(vram_full), "ram_mb": int(ram_cpu if not fits else w * 0.1 + 500), "disk_mb": int(w),
        "speed": _speed(fits, partial, params), "cpu_ok": cpu_ok, "gpu_ok": fits or partial, "gpu_fully_fits": fits,
        "n_gpu_layers": 999 if fits else (int(layers * frac) if partial else 0), "params_b": round(params, 2), "quant": q,
        "notes": notes, "requires_larger_gpu": params > 10 and total < 12000, "estimate": True,
    }


WHISPER = {"tiny": (400, 700, 75), "base": (500, 900, 145), "small": (1000, 1800, 480), "medium": (2200, 3500, 1500), "large": (3800, 6000, 3100), "turbo": (2600, 4200, 1600)}


def whisper(name: str, size_bytes: int, hw: dict) -> dict:
    key = next((k for k in ("turbo", "large", "medium", "small", "base", "tiny") if k in name.lower()), "small")
    v, r, d = WHISPER[key]
    gpus = hw.get("gpus") or []
    free = max((g["vram_free_mb"] for g in gpus), default=0)
    gpu_ok = bool(gpus) and v <= free * 0.9
    cpu_ok = r <= hw.get("ram_available_mb", 4096) * 0.85
    return {"vram_mb": v, "ram_mb": r, "disk_mb": int(size_bytes / MB) or d, "speed": "fast" if gpu_ok else ("usable" if key in ("tiny", "base", "small") else "slow"),
            "cpu_ok": cpu_ok, "gpu_ok": gpu_ok, "gpu_fully_fits": gpu_ok, "notes": [] if gpu_ok else ["Will run on CPU (int8)."], "estimate": True}


def image(name: str, size_bytes: int, hw: dict, tags: list[str] | None = None) -> dict:
    n = (name + " " + " ".join(tags or [])).lower()
    arch = "flux" if "flux" in n else "sd3" if "sd3" in n or "stable-diffusion-3" in n else "sdxl" if ("xl" in n or "sdxl" in n) else "sd15"
    base = {"sd15": (3500, 6000, 2000), "sdxl": (7500, 9000, 3500), "sd3": (9000, 12000, 6000), "flux": (12000, 16000, 7000)}[arch]
    q = parse_quant(name)
    if arch == "flux" and q:  # GGUF / nf4 quantised flux
        base = (7000 if _quant_bits(q) <= 4.9 else 10000, 12000, 6500)
    full, ram, low = base
    gpus = hw.get("gpus") or []
    free = max((g["vram_free_mb"] for g in gpus), default=0)
    fits = bool(gpus) and full <= free * 0.95
    lowvram_ok = bool(gpus) and low <= free * 0.95
    notes = []
    if lowvram_ok and not fits:
        notes.append("Fits only with low-VRAM mode (slower).")
    if not gpus:
        notes.append("CPU image generation is possible but takes many minutes per image.")
    return {"vram_mb": full, "vram_low_mb": low, "ram_mb": ram, "disk_mb": int(size_bytes / MB), "arch": arch,
            "speed": "fast" if fits else "usable" if lowvram_ok else "not_recommended" if arch in ("sd3", "flux") else "slow",
            "cpu_ok": arch == "sd15" and hw.get("ram_available_mb", 0) > 5000, "gpu_ok": fits or lowvram_ok, "gpu_fully_fits": fits,
            "low_vram": lowvram_ok and not fits, "notes": notes, "requires_larger_gpu": arch in ("sd3", "flux") and not fits, "estimate": True}


def generic(task: str, size_bytes: int, hw: dict) -> dict:
    d = size_bytes / MB
    gpus = hw.get("gpus") or []
    return {"vram_mb": int(d * 1.3), "ram_mb": int(d * 1.5 + 300), "disk_mb": int(d), "speed": "fast" if d < 600 else "usable", "cpu_ok": d * 1.5 < hw.get("ram_available_mb", 4096) * 0.8,
            "gpu_ok": bool(gpus), "gpu_fully_fits": bool(gpus), "notes": [], "estimate": True}


def estimate(task: str, name: str, size_bytes: int, hw: dict, tags: list[str] | None = None, fmt: str = "") -> dict:
    if task in ("text_generation", "instruction", "summarization", "image_understanding") and (fmt == "gguf" or name.lower().endswith(".gguf") or "gguf" in (tags or [])):
        e = llm(size_bytes, name, hw)
    elif task == "speech_recognition":
        e = whisper(name, size_bytes, hw)
    elif task in ("image_generation", "image_editing"):
        e = image(name, size_bytes, hw, tags)
    elif task in ("video_generation",):
        e = {**generic(task, size_bytes, hw), "vram_mb": max(12000, int(size_bytes / MB * 1.2)), "gpu_ok": False, "gpu_fully_fits": False, "speed": "not_recommended",
             "requires_larger_gpu": True, "notes": ["Video generation models typically need 12 GB+ VRAM. Not supported on this hardware tier."]}
    else:
        e = generic(task, size_bytes, hw)
    e.setdefault("requires_larger_gpu", False)
    return e
