import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from fastapi.testclient import TestClient

os.environ["NO_PROXY"] = "127.0.0.1,localhost"
os.environ["no_proxy"] = "127.0.0.1,localhost"
for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
    os.environ.pop(k, None)

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

TOKEN = "test-token"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, app):
        self.port = free_port()
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="error"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        for _ in range(100):
            if self.server.started:
                break
            time.sleep(0.05)
        return self

    def __exit__(self, *a):
        self.server.should_exit = True
        self.thread.join(5)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"


@pytest.fixture()
def hf_endpoint(monkeypatch):
    monkeypatch.setenv("HF_ENDPOINT", "http://127.0.0.1:1")
    yield


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_ENDPOINT", os.environ.get("HF_ENDPOINT", "http://127.0.0.1:1"))
    s = Settings(data_root=tmp_path / "data", token=TOKEN, port=8765)
    app = create_app(s)
    with TestClient(app, base_url="http://127.0.0.1:8765", headers={"X-CH-Token": TOKEN}) as c:
        c.settings = s
        yield c


@pytest.fixture(scope="session")
def sample_video(tmp_path_factory):
    d = tmp_path_factory.mktemp("media")
    out = d / "sample.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25:duration=8", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=8", "-shortest", "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


@pytest.fixture(scope="session")
def sample_image(tmp_path_factory):
    from PIL import Image, ImageDraw

    p = tmp_path_factory.mktemp("img") / "pic.png"
    im = Image.new("RGB", (400, 300), "#3366cc")
    ImageDraw.Draw(im).ellipse((120, 80, 280, 240), fill="#ffcc00")
    im.save(p)
    return p


@pytest.fixture(scope="session")
def sample_audio(tmp_path_factory):
    d = tmp_path_factory.mktemp("aud")
    out = d / "tone.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=330:duration=3", str(out)], check=True)
    return out


def upload(client, path: Path, project_id=None, name=None):
    with open(path, "rb") as f:
        r = client.post("/api/assets/upload", files={"file": (name or path.name, f)}, data={"project_id": str(project_id)} if project_id else {})
    assert r.status_code == 200, r.text
    return r.json()


def wait_job(client, jid, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = client.get(f"/api/jobs/{jid}").json()
        if j["status"] in ("succeeded", "failed", "cancelled", "interrupted"):
            return j
        time.sleep(0.1)
    raise TimeoutError(f"job {jid} still {j['status']}")


# ---------------------------------------------------------------- test-only fake servers
import hashlib  # noqa: E402
import json  # noqa: E402

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse  # noqa: E402


def make_fake_llm(calls: list):
    """Stands in for llama-server / any OpenAI-compatible LOCAL server. Test-only."""
    app = FastAPI()

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/v1/chat/completions")
    async def chat(req: Request):
        body = await req.json()
        calls.append(body)
        user = body["messages"][-1]["content"]
        if body.get("response_format"):
            if "ratings" in json.dumps(body["response_format"]):
                text = json.dumps({"ratings": [{"id": 0, "score": 9, "title": "Top clip", "reason": "Strong hook"}, {"id": 1, "score": 3, "title": "Meh", "reason": "Rambling"}]})
            elif "key_points" in json.dumps(body["response_format"]):
                text = json.dumps({"summary": "A talk about editing.", "key_points": ["Cut early", "Use captions", "Hook fast"], "notable_quotes": ["Cut early"], "tone": "friendly"})
            else:
                text = json.dumps({"items": ["Option one", "Option two", "Option three"]})
        else:
            text = f"FAKE-OUTPUT[{body.get('seed')}] " + user.split("Topic:")[-1][:40].strip()

        async def gen():
            for i in range(0, len(text), 8):
                yield "data: " + json.dumps({"choices": [{"delta": {"content": text[i:i + 8]}}]}) + "\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream")

    return app


@pytest.fixture()
def fake_llm():
    calls: list = []
    with Server(make_fake_llm(calls)) as srv:
        srv.calls = calls
        yield srv


def make_fake_hub(root: Path, files: dict[str, bytes], wrong_sha: set[str] = frozenset()):
    app = FastAPI()
    for name, data in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)
    stats = {"range_requests": []}
    app.state.stats = stats

    def siblings():
        out = []
        for name, data in files.items():
            sha = hashlib.sha256(data).hexdigest()
            if name in wrong_sha:
                sha = "0" * 64
            out.append({"rfilename": name, "size": len(data), "lfs": {"sha256": sha, "size": len(data)}})
        return out

    @app.get("/api/models")
    def search(search: str = ""):
        return [{"id": "acme/tiny-chat-GGUF", "downloads": 1234, "likes": 5, "pipeline_tag": "text-generation", "library_name": "gguf", "tags": ["gguf", "license:apache-2.0"]},
                {"id": "acme/big-7B-GGUF", "downloads": 99, "likes": 1, "pipeline_tag": "text-generation", "tags": ["gguf", "license:other"], "gated": False}]

    @app.get("/api/models/{org}/{name}/revision/{rev}")
    def info(org: str, name: str, rev: str):
        lic = "apache-2.0" if "tiny" in name else "llama3"
        return {"id": f"{org}/{name}", "sha": "abc123", "tags": ["gguf", f"license:{lic}"], "pipeline_tag": "text-generation", "cardData": {"license": lic}, "gated": False, "siblings": siblings()}

    @app.get("/{org}/{name}/raw/{rev}/README.md")
    def card(org: str, name: str, rev: str):
        return PlainTextResponse("# Tiny chat\nA tiny test model.")

    @app.get("/{org}/{name}/resolve/{rev}/{path:path}")
    def resolve(org: str, name: str, rev: str, path: str, request: Request):
        if request.headers.get("range"):
            stats["range_requests"].append(request.headers["range"])
        return FileResponse(root / path)

    return app


@pytest.fixture()
def hub(tmp_path, monkeypatch):
    data = {"tiny-q4_k_m.gguf": os.urandom(3 * 1024 * 1024 + 123), "tiny-q8_0.gguf": os.urandom(1024 * 1024), "README.md": b"# readme"}
    root = tmp_path / "hubfiles"
    app = make_fake_hub(root, data, wrong_sha={"tiny-q8_0.gguf"})
    with Server(app) as srv:
        srv.files, srv.app_ = data, app
        monkeypatch.setenv("HF_ENDPOINT", srv.url)
        yield srv
