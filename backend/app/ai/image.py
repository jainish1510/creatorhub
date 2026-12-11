"""ComfyUI adapter: builds an API-format graph, queues it on the local server, collects the output."""
from __future__ import annotations

import random
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

import httpx

from ..core.config import get_settings
from ..core.errors import AppError, ModelMissing
from ..services import hardware, prefs, resources
from .llm import assert_loopback

HINT = ("Image generation uses ComfyUI running locally. Install ComfyUI (https://github.com/comfyanonymous/ComfyUI), set its folder in Settings → Engines, "
        "then download an image model in Model Center. The app will start ComfyUI for you when you generate.")
_proc: subprocess.Popen | None = None


def base_url() -> str:
    return assert_loopback(prefs.get("comfyui_url") or "http://127.0.0.1:8188")


def is_up() -> bool:
    try:
        return httpx.get(base_url() + "/system_stats", timeout=1.5).status_code == 200
    except Exception:
        return False


def ensure_extra_paths(comfy_dir: Path) -> str | None:
    """Share our models folder with ComfyUI without copying files."""
    f = comfy_dir / "extra_model_paths.yaml"
    marker = "# creatorhub"
    if f.exists() and marker not in f.read_text("utf-8", errors="ignore"):
        return "ComfyUI already has an extra_model_paths.yaml; add this app's models folder to it manually."
    root = get_settings().models_dir / "image"
    root.mkdir(parents=True, exist_ok=True)
    f.write_text(f"{marker}\ncreatorhub:\n    base_path: {root.as_posix()}\n    checkpoints: .\n    upscale_models: upscale\n", "utf-8")
    return None


def stop_managed() -> None:
    global _proc
    if _proc and _proc.poll() is None:
        _proc.terminate()
    _proc = None


def ensure_running(low_vram: bool = False) -> None:
    global _proc
    if is_up():
        return
    path = prefs.get("comfyui_path")
    if not path or not (Path(path) / "main.py").exists():
        raise ModelMissing("ComfyUI is not running and its folder is not configured", "engine", HINT)
    d = Path(path)
    ensure_extra_paths(d)
    py = next((str(p) for p in (d / "venv" / "Scripts" / "python.exe", d / ".venv" / "Scripts" / "python.exe", d / "venv" / "bin" / "python", d / ".venv" / "bin" / "python") if p.exists()), sys.executable)
    port = base_url().rsplit(":", 1)[-1]
    cmd = [py, "main.py", "--listen", "127.0.0.1", "--port", port]
    if resources.device_choice() == "cpu":
        cmd.append("--cpu")
    elif low_vram or prefs.get("low_memory"):
        cmd.append("--lowvram")
    resources.manager.use("image", free_models)
    _proc = subprocess.Popen(cmd, env=resources.engine_env(), cwd=str(d), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, shell=False)
    for _ in range(240):
        if is_up():
            return
        if _proc.poll() is not None:
            raise AppError("ComfyUI exited during startup. Check your ComfyUI install.", 500, "engine_failed")
        time.sleep(0.5)
    raise AppError("Timed out waiting for ComfyUI to start", 504, "engine_timeout")


def free_models() -> None:
    try:
        httpx.post(base_url() + "/free", json={"unload_models": True, "free_memory": True}, timeout=5)
    except Exception:
        pass
    stop_managed()


def checkpoints() -> list[str]:
    try:
        r = httpx.get(base_url() + "/object_info/CheckpointLoaderSimple", timeout=5).json()
        return r["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
    except Exception:
        return []


def build_workflow(p: dict) -> dict:
    """Standard KSampler graph. mode=img2img adds LoadImage -> VAEEncode and a denoise strength."""
    seed = p["seed"]
    w = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": p["checkpoint"]}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": p["prompt"], "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": p.get("negative", ""), "clip": ["1", 1]}},
        "5": {"class_type": "KSampler", "inputs": {"seed": seed, "steps": p["steps"], "cfg": p["cfg"], "sampler_name": p.get("sampler", "euler"), "scheduler": "normal",
                                                    "denoise": 1.0, "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0], "latent_image": ["4", 0]}},
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage", "inputs": {"filename_prefix": "creatorhub", "images": ["6", 0]}},
    }
    if p.get("init_image"):
        w["8"] = {"class_type": "LoadImage", "inputs": {"image": p["init_image"]}}
        w["4"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["8", 0], "vae": ["1", 2]}}
        w["5"]["inputs"]["denoise"] = p.get("strength", 0.6)
    else:
        w["4"] = {"class_type": "EmptyLatentImage", "inputs": {"width": p["width"], "height": p["height"], "batch_size": 1}}
    return w


def generate(p: dict, dst_dir: Path, *, on_progress: Callable[[float, str], None] | None = None, cancel: Callable[[], bool] | None = None) -> list[Path]:
    """p: checkpoint(file name), prompt, negative, width, height, steps, cfg, seed, count, init_image_path?, strength?"""
    base = base_url()
    outs: list[Path] = []
    for n in range(p.get("count", 1)):
        if cancel and cancel():
            break
        params = dict(p, seed=(p["seed"] + n) if p.get("seed") is not None and p["seed"] >= 0 else random.randint(0, 2**31 - 1))
        if p.get("init_image_path"):
            with open(p["init_image_path"], "rb") as f:
                r = httpx.post(base + "/upload/image", files={"image": (Path(p["init_image_path"]).name, f)}, timeout=60)
            params["init_image"] = r.json()["name"]
        r = httpx.post(base + "/prompt", json={"prompt": build_workflow(params)}, timeout=30)
        if r.status_code != 200:
            raise AppError(f"ComfyUI rejected the workflow: {r.text[:400]}", 502, "engine_error")
        pid = r.json()["prompt_id"]
        t0 = time.time()
        while True:
            if cancel and cancel():
                httpx.post(base + "/interrupt", timeout=5)
                return outs
            h = httpx.get(base + f"/history/{pid}", timeout=10).json()
            if pid in h:
                st = h[pid].get("status", {})
                if st.get("status_str") == "error":
                    raise AppError("ComfyUI failed to generate the image (often out of VRAM). Try a smaller resolution or enable Low-memory mode.", 500, "engine_error")
                for node in h[pid].get("outputs", {}).values():
                    for im in node.get("images", []):
                        data = httpx.get(base + "/view", params={"filename": im["filename"], "subfolder": im.get("subfolder", ""), "type": im.get("type", "output")}, timeout=60).content
                        f = dst_dir / f"gen_{pid[:8]}_{n}.png"
                        f.write_bytes(data)
                        outs.append(f)
                break
            if on_progress:
                on_progress((n + min(0.95, (time.time() - t0) / (params["steps"] * 1.5 + 5))) / p.get("count", 1), f"Generating image {n + 1}/{p.get('count', 1)}")
            time.sleep(0.5)
    return outs
