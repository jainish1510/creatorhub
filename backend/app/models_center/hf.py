"""Hugging Face Hub client (plain HTTPS to the Hub API; used only for discovery and downloads)."""
from __future__ import annotations

import re
from urllib.parse import quote

import httpx

from ..core.config import get_settings
from ..core.errors import AppError
from ..services import estimator, prefs
from . import license as lic

MODEL_TASKS: dict[str, dict] = {
    "instruction": {"label": "Instruction following", "hf": "text-generation", "filter": "gguf", "dir": "llm", "runtime": True, "note": "Run through llama.cpp (GGUF) or Ollama."},
    "text_generation": {"label": "Text generation", "hf": "text-generation", "filter": "gguf", "dir": "llm", "runtime": True, "note": "Run through llama.cpp (GGUF) or Ollama."},
    "summarization": {"label": "Summarization", "hf": "summarization", "filter": None, "dir": "llm", "runtime": False, "note": "Instruction LLMs already summarise; dedicated seq2seq models are catalogued but have no runtime adapter yet."},
    "image_generation": {"label": "Image generation", "hf": "text-to-image", "filter": None, "dir": "image", "runtime": True, "note": "Run through ComfyUI. Single-file .safetensors checkpoints work best."},
    "image_editing": {"label": "Image editing", "hf": "image-to-image", "filter": None, "dir": "image", "runtime": True, "note": "img2img runs through ComfyUI with a regular checkpoint; instruction-based editing models need custom workflows."},
    "image_upscaling": {"label": "Image upscaling", "hf": "image-to-image", "filter": None, "dir": "upscale", "runtime": False, "note": "The app uses the realesrgan-ncnn-vulkan binary if present, otherwise Lanczos resampling."},
    "speech_recognition": {"label": "Speech recognition", "hf": "automatic-speech-recognition", "filter": None, "dir": "stt", "runtime": True, "note": "faster-whisper (CTranslate2) models, e.g. Systran/faster-whisper-small."},
    "text_to_speech": {"label": "Text-to-speech", "hf": "text-to-speech", "filter": "onnx", "dir": "tts", "runtime": True, "note": "Piper voices (.onnx + .onnx.json)."},
    "video_generation": {"label": "Video generation", "hf": "text-to-video", "filter": None, "dir": "video", "runtime": False, "note": "Needs a large GPU (12 GB+ VRAM). Catalogued only; no runtime adapter on this hardware tier."},
    "embeddings": {"label": "Embeddings", "hf": "feature-extraction", "filter": None, "dir": "embedding", "runtime": False, "note": "Registry only: no feature uses embeddings yet; similarity checks use rule-based methods."},
    "background_removal": {"label": "Background removal", "hf": "image-segmentation", "filter": None, "dir": "bgremoval", "runtime": False, "note": "Registry only: the app removes backgrounds with classical GrabCut."},
    "image_understanding": {"label": "Image understanding", "hf": "image-text-to-text", "filter": "gguf", "dir": "vision", "runtime": False, "note": "Registry only: no runtime adapter yet."},
}
PICKLE_EXT = (".ckpt", ".pt", ".pth", ".pkl", ".pickle")


def _client() -> httpx.Client:
    if prefs.get("offline_mode"):
        raise AppError("Offline mode is on. Turn it off in Settings to search or download from Hugging Face.", 409, "offline")
    headers = {"User-Agent": "creator-hub/1.0"}
    tok = prefs.get("hf_token")
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    return httpx.Client(base_url=get_settings().hf_endpoint, headers=headers, timeout=30, follow_redirects=True)


def _quote_repo(repo: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+", repo):
        raise AppError("Invalid repository id", 400)
    return repo


def search(query: str = "", task: str | None = None, library: str | None = None, sort: str = "downloads", limit: int = 24, license_id: str | None = None,
           max_params_b: float | None = None, quantization: str | None = None) -> list[dict]:
    params: dict = {"limit": min(100, limit), "sort": sort, "direction": -1}
    if query:
        params["search"] = query
    flt: list[str] = []
    if task and task in MODEL_TASKS:
        params["pipeline_tag"] = MODEL_TASKS[task]["hf"]
        if MODEL_TASKS[task]["filter"]:
            flt.append(MODEL_TASKS[task]["filter"])
    if library:
        flt.append(library)
    if license_id:
        flt.append(f"license:{license_id}")
    if quantization:
        params["search"] = f"{params.get('search', '')} {quantization}".strip()
    if flt:
        params["filter"] = flt
    with _client() as c:
        r = c.get("/api/models", params=params)
    if r.status_code != 200:
        raise AppError(f"Hugging Face search failed ({r.status_code})", 502, "hf_error")
    out = []
    for m in r.json():
        tags = m.get("tags", [])
        lid = next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), None)
        params_b = estimator.parse_params_b(m.get("id", ""))
        if max_params_b and params_b and params_b > max_params_b:
            continue
        out.append({"repo_id": m.get("id"), "downloads": m.get("downloads", 0), "likes": m.get("likes", 0), "pipeline_tag": m.get("pipeline_tag"), "library": m.get("library_name"),
                    "tags": tags[:30], "license": lid, "params_b": params_b, "gated": bool(m.get("gated")), "updated": m.get("lastModified") or m.get("createdAt")})
    return out


def info(repo: str, revision: str = "main") -> dict:
    repo = _quote_repo(repo)
    with _client() as c:
        r = c.get(f"/api/models/{repo}/revision/{quote(revision, safe='')}", params={"blobs": "true"})
        if r.status_code == 404:
            raise AppError("Model not found on Hugging Face (it may be private or gated)", 404, "not_found")
        if r.status_code in (401, 403):
            raise AppError("This model requires accepting its terms on Hugging Face and an access token (Settings → Downloads).", 403, "gated")
        if r.status_code != 200:
            raise AppError(f"Hugging Face error {r.status_code}", 502, "hf_error")
        d = r.json()
        card = ""
        try:
            cr = c.get(f"/{repo}/raw/{quote(revision, safe='')}/README.md")
            card = cr.text if cr.status_code == 200 else ""
        except Exception:
            pass
    tags = d.get("tags", [])
    lid = (d.get("cardData") or {}).get("license") or next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), None)
    files = [{"path": s["rfilename"], "size": s.get("size") or (s.get("lfs") or {}).get("size") or 0, "sha256": (s.get("lfs") or {}).get("sha256")} for s in d.get("siblings", [])]
    for f in files:
        f["quant"] = estimator.parse_quant(f["path"].rsplit("/", 1)[-1]) if f["path"].lower().endswith(".gguf") else ""
        f["pickle_risk"] = f["path"].lower().endswith(PICKLE_EXT) or f["path"].rsplit("/", 1)[-1].startswith("pytorch_model")
    return {"repo_id": d.get("id", repo), "revision": d.get("sha") or revision, "tags": tags, "pipeline_tag": d.get("pipeline_tag"), "library": d.get("library_name"),
            "license": lic.classify(lid, d.get("gated")), "gated": bool(d.get("gated")), "files": files, "card": card[:60000], "downloads": d.get("downloads", 0), "likes": d.get("likes", 0)}


def default_files(files: list[dict], task: str) -> list[str]:
    names = [f["path"] for f in files]
    if any(n.lower().endswith(".gguf") for n in names):
        return []  # user must choose a quantization
    skip = re.compile(r"(^\.git|\.md$|\.png$|\.jpg$|\.gif$|\.txt$.*license|onnx_data$)", re.I)
    keep = [f for f in files if not skip.search(f["path"]) and not f["pickle_risk"]]
    if task in ("image_generation", "image_editing"):
        single = [f for f in keep if f["path"].endswith(".safetensors") and "/" not in f["path"]]
        if single:
            return [min(single, key=lambda f: f["size"] or 1e18)["path"]]
    return [f["path"] for f in keep]
