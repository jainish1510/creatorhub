"""Local LLM adapters. Both talk only to loopback addresses: nothing here can reach a cloud API."""
from __future__ import annotations

import json
import logging
import socket
import subprocess
import threading
import time
from abc import ABC, abstractmethod
from typing import Callable, Iterator
from urllib.parse import urlparse

import httpx

from ..core.errors import AppError, ModelMissing
from ..core.proc import find_exe
from ..db.models import ModelRecord
from ..db.session import session_scope
from ..services import estimator, hardware, prefs, resources

log = logging.getLogger("creatorhub.llm")
LLM_TASKS = ("instruction", "text_generation")
INSTALL_HINT = "Open Model Center, pick a small instruction-tuned GGUF model (for example a 1.5B–3B model at Q4_K_M), and download it. You also need the llama.cpp `llama-server` binary (download it from the llama.cpp releases page and put it on PATH or in the app's bin folder) or a running Ollama."


def assert_loopback(url: str) -> str:
    u = urlparse(url)
    host = (u.hostname or "").lower()
    if u.scheme not in ("http", "https") or host not in ("127.0.0.1", "localhost", "::1"):
        raise AppError("Only local (loopback) inference servers are allowed. Cloud endpoints are never used.", 400, "not_local")
    return url.rstrip("/")


class LLMAdapter(ABC):
    name = "llm"
    model_label = ""

    @abstractmethod
    def stream(self, messages: list[dict], *, max_tokens: int = 1024, temperature: float = 0.8, seed: int | None = None,
               json_schema: dict | None = None, cancel: Callable[[], bool] | None = None) -> Iterator[str]: ...

    def unload(self) -> None:
        pass

    def chat(self, messages: list[dict], **kw) -> str:
        return "".join(self.stream(messages, **kw))


# ---------------------------------------------------------------------- llama.cpp
_proc: subprocess.Popen | None = None
_proc_key: tuple | None = None
_proc_port: int = 0
_proc_lock = threading.Lock()


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _stop_server() -> None:
    global _proc, _proc_key
    with _proc_lock:
        if _proc and _proc.poll() is None:
            _proc.terminate()
            try:
                _proc.wait(10)
            except Exception:
                _proc.kill()
        _proc, _proc_key = None, None


class LlamaServerAdapter(LLMAdapter):
    name = "llama.cpp"

    def __init__(self, model_path: str | None = None, base_url: str | None = None, ctx: int = 4096, n_gpu_layers: int = 0, label: str = ""):
        self.model_path, self.ctx, self.ngl, self.model_label = model_path, ctx, n_gpu_layers, label or (model_path or "")
        self.base_url = assert_loopback(base_url) if base_url else None

    def _ensure(self) -> str:
        global _proc, _proc_key, _proc_port
        if self.base_url:
            return self.base_url
        exe = find_exe("llama-server")
        if not exe:
            raise ModelMissing("llama.cpp `llama-server` was not found", "engine", INSTALL_HINT)
        key = (self.model_path, self.ctx, self.ngl)
        resources.manager.use("llm", _stop_server)
        with _proc_lock:
            if _proc and _proc.poll() is None and _proc_key == key:
                return f"http://127.0.0.1:{_proc_port}"
        _stop_server()
        port = _free_port()
        # argv is built only from validated values (a path from our own registry, ints we computed)
        cmd = [exe, "-m", str(self.model_path), "--host", "127.0.0.1", "--port", str(port), "-c", str(self.ctx), "-ngl", str(self.ngl)]
        log.info("starting llama-server: ctx=%s ngl=%s", self.ctx, self.ngl)
        with _proc_lock:
            _proc = subprocess.Popen(cmd, env=resources.engine_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, shell=False)
            _proc_key, _proc_port = key, port
        url = f"http://127.0.0.1:{port}"
        t0 = time.time()
        while time.time() - t0 < 180:
            if _proc.poll() is not None:
                _stop_server()
                raise AppError("llama-server exited while loading the model. It may not fit in memory; try a smaller model or enable Low-memory mode.", 500, "engine_failed")
            try:
                if httpx.get(url + "/health", timeout=2).status_code == 200:
                    return url
            except Exception:
                pass
            time.sleep(0.5)
        _stop_server()
        raise AppError("Timed out waiting for llama-server to load the model", 504, "engine_timeout")

    def stream(self, messages, *, max_tokens=1024, temperature=0.8, seed=None, json_schema=None, cancel=None):
        url = self._ensure()
        body: dict = {"messages": messages, "stream": True, "max_tokens": max_tokens, "temperature": temperature}
        if seed is not None:
            body["seed"] = seed
        if json_schema:
            body["response_format"] = {"type": "json_object", "schema": json_schema}
        try:
            with httpx.stream("POST", url + "/v1/chat/completions", json=body, timeout=httpx.Timeout(600, connect=10)) as r:
                if r.status_code != 200:
                    raise AppError(f"LLM server error {r.status_code}: {r.read().decode()[:300]}", 502, "engine_error")
                for line in r.iter_lines():
                    if cancel and cancel():
                        return
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        return
                    try:
                        delta = json.loads(data)["choices"][0].get("delta", {}).get("content")
                    except Exception:
                        continue
                    if delta:
                        yield delta
        except httpx.HTTPError as e:
            raise AppError(f"Could not reach the local LLM server: {e}", 502, "engine_unreachable")

    def unload(self) -> None:
        if not self.base_url:
            _stop_server()


# ---------------------------------------------------------------------- Ollama
class OllamaAdapter(LLMAdapter):
    name = "ollama"

    def __init__(self, model: str, base_url: str | None = None, ctx: int = 4096):
        self.model, self.model_label, self.ctx = model, model, ctx
        self.base_url = assert_loopback(base_url or prefs.get("ollama_url") or "http://127.0.0.1:11434")

    def stream(self, messages, *, max_tokens=1024, temperature=0.8, seed=None, json_schema=None, cancel=None):
        resources.manager.use("llm", self.unload)
        opts = {"temperature": temperature, "num_predict": max_tokens, "num_ctx": self.ctx}
        if seed is not None:
            opts["seed"] = seed
        body: dict = {"model": self.model, "messages": messages, "stream": True, "options": opts}
        if json_schema:
            body["format"] = json_schema
        try:
            with httpx.stream("POST", self.base_url + "/api/chat", json=body, timeout=httpx.Timeout(600, connect=10)) as r:
                if r.status_code != 200:
                    raise AppError(f"Ollama error {r.status_code}: {r.read().decode()[:300]}", 502, "engine_error")
                for line in r.iter_lines():
                    if cancel and cancel():
                        return
                    if not line:
                        continue
                    d = json.loads(line)
                    if d.get("message", {}).get("content"):
                        yield d["message"]["content"]
                    if d.get("done"):
                        return
        except httpx.HTTPError as e:
            raise AppError(f"Could not reach Ollama at {self.base_url}: {e}", 502, "engine_unreachable")

    def unload(self) -> None:
        try:
            httpx.post(self.base_url + "/api/generate", json={"model": self.model, "keep_alive": 0}, timeout=5)
        except Exception:
            pass


def ollama_models(base_url: str | None = None) -> list[dict]:
    try:
        url = assert_loopback(base_url or prefs.get("ollama_url") or "http://127.0.0.1:11434")
        r = httpx.get(url + "/api/tags", timeout=2)
        return r.json().get("models", []) if r.status_code == 200 else []
    except Exception:
        return []


def engines_status() -> dict:
    return {"llama_server": bool(find_exe("llama-server")), "ollama": bool(ollama_models()), "external_url": prefs.get("llm_base_url") or None}


# ---------------------------------------------------------------------- resolution
def default_llm_model() -> dict | None:
    from ..jobs.handlers import default_override

    ov = default_override.get()
    with session_scope() as db:
        q = db.query(ModelRecord).filter(ModelRecord.task.in_(LLM_TASKS), ModelRecord.status == "ready")
        if ov:
            m = db.get(ModelRecord, ov["id"])
            return {"id": m.id, "name": m.name, "path": m.local_path, "format": m.format, "size": m.size_bytes} if m else None
        m = q.filter(ModelRecord.is_default == True).first() or q.order_by(ModelRecord.id.desc()).first()  # noqa: E712
        if not m:
            return None
        return {"id": m.id, "name": m.name, "path": m.local_path, "format": m.format, "size": m.size_bytes}


def resolve_llm() -> LLMAdapter:
    q = resources.quality()
    ctx = q["ctx"]
    base = prefs.get("llm_base_url")
    if base:
        return LlamaServerAdapter(base_url=base, ctx=ctx, label="external local server")
    engine = prefs.get("llm_engine") or "auto"
    m = default_llm_model()
    if m and m["format"] == "ollama" and engine in ("auto", "ollama"):
        return OllamaAdapter(m["path"], ctx=ctx)
    if m and m["format"] == "gguf" and engine in ("auto", "llama_server"):
        if not find_exe("llama-server"):
            if engine == "auto" and ollama_models():
                return OllamaAdapter(ollama_models()[0]["name"], ctx=ctx)
            raise ModelMissing("A GGUF model is installed but the llama.cpp `llama-server` engine was not found", "engine", INSTALL_HINT)
        hw = hardware.profile()
        est = estimator.llm(m["size"], m["name"], hw, ctx)
        dev = prefs.get("device")
        ngl = 0 if (dev == "cpu" or prefs.get("low_memory") and not est["gpu_fully_fits"] and False) else est["n_gpu_layers"]
        if dev == "cpu":
            ngl = 0
        if not est["gpu_ok"] and not est["cpu_ok"]:
            resources.ensure_ram(est["ram_mb"], m["name"])
        return LlamaServerAdapter(model_path=m["path"], ctx=ctx, n_gpu_layers=ngl, label=m["name"])
    if engine in ("auto", "ollama"):
        om = ollama_models()
        if om:
            return OllamaAdapter(om[0]["name"], ctx=ctx)
    raise ModelMissing("No text-generation model is installed yet", "instruction", INSTALL_HINT)


def parse_json(text: str):
    """Extract the first JSON value from model output (tolerates prose or code fences around it)."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
    dec = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch in "{[":
            try:
                return dec.raw_decode(text[i:])[0]
            except json.JSONDecodeError:
                continue
    raise ValueError("no JSON found in model output")


def complete_json(llm: LLMAdapter, messages: list[dict], schema: dict, *, retries: int = 1, **kw):
    last = None
    for _ in range(retries + 1):
        out = llm.chat(messages, json_schema=schema, temperature=kw.pop("temperature", 0.4), **kw)
        try:
            return parse_json(out)
        except ValueError as e:
            last = e
    raise AppError(f"The model did not return valid structured output ({last}). Try again or use a larger model.", 502, "bad_model_output")
