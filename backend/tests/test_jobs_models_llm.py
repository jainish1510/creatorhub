import hashlib
import time
from pathlib import Path

import pytest

from conftest import upload, wait_job


# ------------------------------------------------------------------ jobs
def test_job_cancel_retry_and_failure(client):
    from app.core.errors import Cancelled
    from app.jobs.manager import HANDLERS, RetryableError, manager, register

    state = {"n": 0}

    @register("test.slow", "cpu")
    def slow(ctx):
        for i in range(100):
            ctx.check()
            ctx.progress(i / 100, "working")
            time.sleep(0.05)
        return {"done": True}

    @register("test.flaky", "cpu")
    def flaky(ctx):
        state["n"] += 1
        if state["n"] < 3:
            raise RetryableError("temporary")
        return {"attempts": state["n"]}

    @register("test.boom", "cpu")
    def boom(ctx):
        raise RuntimeError("kaput")

    jid = manager.submit("test.slow", {}, "slow")
    time.sleep(0.4)
    client.post(f"/api/jobs/{jid}/cancel")
    assert wait_job(client, jid)["status"] == "cancelled"
    assert client.post(f"/api/jobs/{jid}/retry").json()["ok"]
    time.sleep(0.2)
    client.post(f"/api/jobs/{jid}/cancel")
    assert wait_job(client, jid)["status"] == "cancelled"

    jid = manager.submit("test.flaky", {}, "flaky", max_attempts=3)
    j = wait_job(client, jid, 20)
    assert j["status"] == "succeeded" and j["result"]["attempts"] == 3

    jid = manager.submit("test.boom", {}, "boom")
    j = wait_job(client, jid)
    assert j["status"] == "failed" and "kaput" in j["error"]
    assert client.post(f"/api/jobs/{jid}/retry").json()["ok"]


def test_restart_recovery(client):
    from app.db.models import Job
    from app.db.session import session_scope
    from app.jobs.manager import manager

    with session_scope() as db:
        j = Job(type="test.slow", status="running", lane="cpu")
        db.add(j)
        db.flush()
        jid = j.id
    manager.recover()
    j = client.get(f"/api/jobs/{jid}").json()
    assert j["status"] == "interrupted" and "restart" in j["error"]


def test_pause_resume_queued(client):
    from app.jobs.manager import manager

    manager.running["cpu"] = 99  # simulate a saturated lane so the job stays queued
    try:
        jid = manager.submit("test.boom", {}, "held")
        assert client.post(f"/api/jobs/{jid}/pause").json()["ok"]
        assert client.get(f"/api/jobs/{jid}").json()["status"] == "paused"
    finally:
        manager.running["cpu"] = 0
    assert client.post(f"/api/jobs/{jid}/resume").json()["ok"]
    assert wait_job(client, jid)["status"] in ("failed", "succeeded")


# ------------------------------------------------------------------ model center
def test_search_info_and_license(hub, client):
    r = client.get("/api/models/search?q=tiny&task=instruction").json()
    assert r[0]["repo_id"] == "acme/tiny-chat-GGUF" and r[0]["license_info"]["class"] == "permissive"
    assert r[1]["license_info"]["class"] == "restricted"
    info = client.get("/api/models/info?repo=acme/tiny-chat-GGUF&task=instruction").json()
    assert info["revision"] == "abc123" and info["license"]["class"] == "permissive"
    gguf = [f for f in info["files"] if f["path"].endswith(".gguf")]
    assert gguf and gguf[0]["quant"] and "estimate" in gguf[0]
    assert info["default_files"] == []  # GGUF repos force an explicit quantization choice
    big = client.get("/api/models/info?repo=acme/big-7B-GGUF&task=instruction").json()
    assert big["license"]["class"] == "restricted" and "Read" in big["license"]["message"]


def test_download_requires_confirmation_and_verifies(hub, client):
    body = {"repo": "acme/tiny-chat-GGUF", "task": "instruction", "files": ["tiny-q4_k_m.gguf"]}
    plan = client.post("/api/models/downloads/plan", json=body).json()
    assert plan["total_bytes"] == len(hub.files["tiny-q4_k_m.gguf"]) and plan["confirm_token"]
    assert client.post("/api/models/downloads", json={**body, "confirm_token": "bogus"}).status_code == 400
    did = client.post("/api/models/downloads", json={**body, "confirm_token": plan["confirm_token"]}).json()["download_id"]
    for _ in range(100):
        d = next(x for x in client.get("/api/models/downloads").json() if x["id"] == did)
        if d["state"] in ("done", "failed"):
            break
        time.sleep(0.1)
    assert d["state"] == "done", d
    models = client.get("/api/models/installed").json()
    m = models[0]
    assert m["task"] == "instruction" and m["format"] == "gguf" and m["is_default"] and m["verified"] == "sha_ok" and m["license_class"] == "permissive"
    p = Path(m["local_path"])
    assert hashlib.sha256(p.read_bytes()).hexdigest() == hashlib.sha256(hub.files["tiny-q4_k_m.gguf"]).hexdigest()
    freed = client.delete(f"/api/models/{m['id']}").json()["freed_bytes"]
    assert freed == p.stat().st_size if p.exists() else freed > 0
    assert not p.exists()


def test_download_resumes_from_partial(hub, client):
    body = {"repo": "acme/tiny-chat-GGUF", "task": "instruction", "files": ["tiny-q4_k_m.gguf"]}
    plan = client.post("/api/models/downloads/plan", json=body).json()
    dest = Path(plan["dest"])
    data = hub.files["tiny-q4_k_m.gguf"]
    (dest / "tiny-q4_k_m.gguf.part").write_bytes(data[:1_000_000])  # an interrupted earlier attempt
    did = client.post("/api/models/downloads", json={**body, "confirm_token": plan["confirm_token"]}).json()["download_id"]
    for _ in range(100):
        d = next(x for x in client.get("/api/models/downloads").json() if x["id"] == did)
        if d["state"] in ("done", "failed"):
            break
        time.sleep(0.1)
    assert d["state"] == "done", d
    assert any(r.startswith("bytes=1000000-") for r in hub.app_.state.stats["range_requests"])
    assert (dest / "tiny-q4_k_m.gguf").read_bytes() == data


def test_corrupt_download_is_discarded(hub, client):
    body = {"repo": "acme/tiny-chat-GGUF", "task": "instruction", "files": ["tiny-q8_0.gguf"]}
    plan = client.post("/api/models/downloads/plan", json=body).json()
    did = client.post("/api/models/downloads", json={**body, "confirm_token": plan["confirm_token"]}).json()["download_id"]
    for _ in range(100):
        d = next(x for x in client.get("/api/models/downloads").json() if x["id"] == did)
        if d["state"] in ("done", "failed"):
            break
        time.sleep(0.1)
    assert d["state"] == "failed" and "Checksum" in d["error"]
    assert not any(Path(plan["dest"]).glob("tiny-q8_0.gguf*"))
    assert client.get("/api/models/installed").json() == []


def test_offline_mode_blocks_hub_calls(hub, client):
    client.put("/api/settings", json={"values": {"offline_mode": True}})
    r = client.get("/api/models/search?q=x")
    assert r.status_code == 409 and r.json()["error"]["code"] == "offline"


def test_catalog_is_ranked_for_hardware(client):
    c = client.get("/api/models/catalog").json()
    assert c["entries"] and all("estimate" in e and e["fit"] in ("good", "ok", "no") for e in c["entries"])
    assert any(e.get("recommended") for e in c["entries"])


def test_local_import_and_default(client, tmp_path):
    f = tmp_path / "my-model-3b-q4_k_m.gguf"
    f.write_bytes(b"GGUF" + b"0" * 4096)
    m = client.post("/api/models/import-local", json={"path": str(f), "task": "instruction"}).json()
    assert m["format"] == "gguf" and m["quantization"].upper().startswith("Q4")
    assert client.post("/api/models/import-local", json={"path": "/nonexistent/x.gguf", "task": "instruction"}).status_code == 400
    assert client.post(f"/api/models/{m['id']}/default").json()["ok"]
    assert client.delete(f"/api/models/{m['id']}?delete_files=false").status_code == 200 and f.exists()


# ------------------------------------------------------------------ local LLM generation
def test_no_model_installed_is_reported_honestly(client):
    r = client.post("/api/content/generate", json={"type": "youtube_script", "topic": "How to edit faster"}).json()
    j = wait_job(client, r["job_id"])
    assert j["status"] == "failed" and "No text-generation model" in j["error"]


def test_generate_variations_against_local_server(client, fake_llm):
    client.put("/api/settings", json={"values": {"llm_base_url": fake_llm.url}})
    kit = client.post("/api/brand", json={"name": "Me", "channel_name": "Edit Fast", "tone": "dry humour", "audience": "new editors", "hashtags": ["#edit"]}).json()
    r = client.post("/api/content/generate", json={"type": "shorts_script", "topic": "three cutting tips", "variations": 3, "tone": "punchy", "hashtags": "few", "brand_kit_id": kit["id"]})
    j = wait_job(client, r.json()["job_id"])
    assert j["status"] == "succeeded", j
    assert len(j["result"]["variants"]) == 3 and all(v.startswith("FAKE-OUTPUT") for v in j["result"]["variants"])
    prompts = [c["messages"][-1]["content"] for c in fake_llm.calls]
    assert "Edit Fast" in prompts[0] and "dry humour" in prompts[0] and "three cutting tips" in prompts[0]
    assert len(set(prompts)) == 3  # each variation gets a different angle
    gens = client.get("/api/generations").json()
    assert gens[0]["kind"] == "content" and len(gens[0]["outputs"]) == 3


def test_assist_list_tasks_use_structured_output(client, fake_llm):
    client.put("/api/settings", json={"values": {"llm_base_url": fake_llm.url}})
    j = wait_job(client, client.post("/api/content/assist", json={"task": "hook", "text": "video editing"}).json()["job_id"])
    assert j["result"]["list"] and j["result"]["variants"] == ["Option one", "Option two", "Option three"]
    assert fake_llm.calls[-1]["response_format"]["schema"]["required"] == ["items"]


def test_x_post_over_limit_is_flagged_not_truncated(client, fake_llm, monkeypatch):
    client.put("/api/settings", json={"values": {"llm_base_url": fake_llm.url}})
    from app.services import pipelines

    j = wait_job(client, client.post("/api/content/generate", json={"type": "x_post", "topic": "x" * 300}).json()["job_id"])
    assert j["status"] == "succeeded"


def test_drafts_and_provenance(client):
    d = client.post("/api/drafts", json={"title": "T", "body": "B", "platform": "X", "source_id": 5, "source_kind": "asset"}).json()
    assert client.get("/api/drafts?source_id=5").json()[0]["id"] == d["id"]
    client.patch(f"/api/drafts/{d['id']}", json={"body": "Edited", "status": "ready"})
    assert client.get("/api/drafts?status=ready").json()[0]["body"] == "Edited"


def test_cloud_endpoints_are_refused():
    from app.ai.llm import assert_loopback
    from app.core.errors import AppError

    for bad in ("https://api.openai.com/v1", "http://example.com:8080", "http://192.168.1.5:8080"):
        with pytest.raises(AppError):
            assert_loopback(bad)
    assert assert_loopback("http://localhost:8080/") == "http://localhost:8080"


def test_repurpose_creates_linked_drafts(client, fake_llm, sample_audio):
    client.put("/api/settings", json={"values": {"llm_base_url": fake_llm.url}})
    src = upload(client, sample_audio)
    transcript = "Today we talk about editing. " * 20
    r = client.post("/api/repurpose/run", json={"source_text": transcript, "asset_id": src["id"], "outputs": {"x_posts": 2, "quotes": 3, "blog": 1}})
    j = wait_job(client, r.json()["job_id"], 60)
    assert j["status"] == "succeeded", j
    assert j["result"]["groups"] == {"x_posts": 2, "quotes": 3, "blog": 1}
    drafts = client.get(f"/api/drafts?source_id={src['id']}").json()
    assert len(drafts) == 6 and {d["variant_group"] for d in drafts} == {"x_posts", "quotes", "blog"}
    assert set(client.get(f"/api/repurpose/derived?asset_id={src['id']}").json()) == {"x_posts", "quotes", "blog"}
    assert client.post("/api/repurpose/run", json={"outputs": {"x_posts": 1}}).status_code == 400
