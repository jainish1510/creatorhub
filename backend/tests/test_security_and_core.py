import pytest
from fastapi.testclient import TestClient

from conftest import TOKEN, upload, wait_job


def test_health_is_public(client):
    r = TestClient(client.app, base_url="http://127.0.0.1:8765").get("/api/health")
    assert r.status_code == 200


def test_token_required(client):
    c = TestClient(client.app, base_url="http://127.0.0.1:8765")
    assert c.get("/api/projects").status_code == 403
    assert c.get("/api/projects", headers={"X-CH-Token": "wrong"}).status_code == 403
    assert c.get("/api/projects", headers={"X-CH-Token": TOKEN}).status_code == 200
    assert c.get(f"/api/projects?token={TOKEN}").status_code == 200  # media elements pass it in the URL


def test_foreign_origin_and_host_rejected(client):
    assert client.get("/api/projects", headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/projects", headers={"Origin": "http://127.0.0.1:8765"}).status_code == 200
    c = TestClient(client.app, base_url="http://attacker.example:8765", headers={"X-CH-Token": TOKEN})
    assert c.get("/api/projects").status_code == 403  # DNS-rebinding style Host


def test_websocket_requires_token(client):
    c = TestClient(client.app, base_url="http://127.0.0.1:8765")
    host = {"Host": "127.0.0.1:8765"}
    with pytest.raises(Exception):
        with c.websocket_connect("/ws", headers=host):
            pass
    with pytest.raises(Exception):  # foreign origin even with a valid token
        with c.websocket_connect(f"/ws?token={TOKEN}", headers={**host, "Origin": "https://evil.example"}):
            pass
    with client.websocket_connect(f"/ws?token={TOKEN}", headers=host) as ws:
        assert ws.receive_json()["type"] == "system"


def test_hardware_and_dashboard(client):
    hw = client.get("/api/system/hardware").json()
    assert hw["tier"] in ("cpu-only", "gpu-4gb", "gpu-6gb", "gpu-8gb+") and hw["ram_total_mb"] > 0
    d = client.get("/api/dashboard").json()
    assert {"projects", "jobs", "storage", "models_by_task"} <= set(d)


def test_project_lifecycle_and_versions(client):
    p = client.post("/api/projects", json={"name": "My first video"}).json()
    assert (client.settings.projects_dir / p["folder"] / "originals").is_dir()
    client.patch(f"/api/projects/{p['id']}", json={"notes": "hello"})
    vs = client.get(f"/api/projects/{p['id']}/versions").json()
    assert vs and vs[0]["label"] in ("Created", "Autosave")
    manual = client.post(f"/api/projects/{p['id']}/versions", json={"label": "checkpoint"}).json()
    client.patch(f"/api/projects/{p['id']}", json={"notes": "changed"})
    client.post(f"/api/projects/{p['id']}/versions/{manual['id']}/restore")
    assert client.get(f"/api/projects/{p['id']}").json()["notes"] == "hello"
    client.put(f"/api/projects/{p['id']}/state", json={"timeline": {"clips": []}})
    assert client.get(f"/api/projects/{p['id']}").json()["meta"]["timeline"] == {"clips": []}


def test_upload_validation_and_immutability(client, sample_video, sample_image, tmp_path):
    p = client.post("/api/projects", json={"name": "Media"}).json()
    v = upload(client, sample_video, p["id"])
    assert v["kind"] == "video" and v["duration"] and abs(v["duration"] - 8) < 0.5 and v["is_original"]
    path = client.settings.data_root / v["path"] if not v["path"].startswith("/") else None
    import os
    import stat

    real = (client.settings.data_root / v["path"]).resolve()
    assert real.exists() and "originals" in str(real)
    assert not (real.stat().st_mode & stat.S_IWUSR), "originals are read-only"
    # extension lying about content
    fake = tmp_path / "fake.png"
    fake.write_bytes(b"MZ\x90\x00 not an image")
    with open(fake, "rb") as f:
        assert client.post("/api/assets/upload", files={"file": ("fake.png", f)}).status_code == 400
    exe = tmp_path / "evil.exe"
    exe.write_bytes(b"MZ\x90\x00")
    with open(exe, "rb") as f:
        assert client.post("/api/assets/upload", files={"file": ("evil.exe", f)}).status_code == 400
    # weird filenames are sanitised
    img = upload(client, sample_image, None, name="../../etc/pass wd?.png")
    assert ".." not in img["name"] and "/" not in img["name"]
    assert client.get(f"/api/assets/{img['id']}/thumb").status_code == 200


def test_range_requests_for_playback(client, sample_video):
    a = upload(client, sample_video)
    r = client.get(f"/api/assets/{a['id']}/file", headers={"Range": "bytes=0-99"})
    assert r.status_code == 206 and len(r.content) == 100


def test_asset_delete_rules(client, sample_image):
    a = upload(client, sample_image)
    kit = client.post("/api/brand", json={"name": "K", "logo_asset_id": a["id"]}).json()
    r = client.delete(f"/api/assets/{a['id']}")
    assert r.status_code == 409 and "Brand kit" in r.json()["error"]["message"]
    assert client.delete(f"/api/assets/{a['id']}?force=true").status_code == 200
    assert client.get(f"/api/assets/{a['id']}").status_code == 404
    dup_src = upload(client, sample_image)
    dup = client.post(f"/api/assets/{dup_src['id']}/duplicate").json()
    assert dup["id"] != dup_src["id"] and dup["sha256"] == dup_src["sha256"]


def test_collections_tags_search(client, sample_image):
    a = upload(client, sample_image)
    client.patch(f"/api/assets/{a['id']}", json={"tags": ["logo", "blue"], "favorite": True, "name": "Blue logo.png"})
    c = client.post("/api/collections", json={"name": "Brand"}).json()
    client.post(f"/api/collections/{c['id']}/assets/{a['id']}")
    assert client.get("/api/assets?tag=logo").json()["total"] == 1
    assert client.get("/api/assets?q=blue").json()["total"] == 1
    assert client.get(f"/api/assets?collection_id={c['id']}").json()["total"] == 1
    assert client.get("/api/assets?favorite=true").json()["total"] == 1


def test_path_confinement():
    from pathlib import Path

    from app.core.errors import AppError
    from app.services.storage import confine

    base = Path("/tmp/xx-base")
    base.mkdir(exist_ok=True)
    assert confine(base, "a/b.txt").name == "b.txt"
    with pytest.raises(AppError):
        confine(base, "../etc/passwd")
    with pytest.raises(AppError):
        confine(base, "/etc/passwd")


def test_settings_roundtrip_and_loopback_enforced(client):
    r = client.put("/api/settings", json={"values": {"low_memory": True, "hf_token": "hf_secretsecretsecret"}})
    v = r.json()["values"]
    assert v["low_memory"] is True and v["hf_token"] is True  # token never echoed back
    assert client.put("/api/settings", json={"values": {"llm_base_url": "https://api.openai.com/v1"}}).status_code == 400
    assert client.put("/api/settings", json={"values": {"llm_base_url": "http://127.0.0.1:9999"}}).status_code == 200
    exported = client.get("/api/settings/export").json()
    assert "hf_token" not in exported["preferences"]


def test_logs_and_error_report_redact(client):
    import logging

    logging.getLogger("creatorhub.test").warning("token hf_abcdefghijklmnop leaked?")
    rep = client.post("/api/logs/report").json()
    assert "hf_abcdefghijklmnop" not in rep["preview"]


def test_backup_and_restore(client, sample_image):
    a = upload(client, sample_image)
    client.post("/api/projects", json={"name": "Backed up"})
    jid = client.post("/api/backups", json={"include_media": False}).json()["job_id"]
    j = wait_job(client, jid)
    assert j["status"] == "succeeded", j
    name = client.get("/api/backups").json()[0]["name"]
    client.post("/api/projects", json={"name": "Created after backup"})
    assert client.post(f"/api/backups/{name}/restore").status_code == 200
    from app.services import backup

    from app.db import session as dbs

    dbs._engine.dispose()  # in real use the restore runs at startup, before the database is opened
    assert backup.apply_pending_restore() == name
    import sqlite3

    con = sqlite3.connect(client.settings.db_path)
    names = [r[0] for r in con.execute("select name from projects")]
    assert "Backed up" in names and "Created after backup" not in names


def test_storage_usage_and_empty_trash(client):
    u = client.get("/api/storage").json()
    assert u["disk_free"] > 0 and "trash" in u
    r = client.post("/api/storage/empty-trash")
    assert r.status_code == 200 and r.json()["freed_bytes"] >= 0


def test_gpu_selection_validated_and_pinned(client):
    r = client.put("/api/settings", json={"values": {"gpu_index": 3}})
    assert r.status_code == 400  # no such GPU (sandbox has none)
    assert client.put("/api/settings", json={"values": {"gpu_index": -1}}).status_code == 200
    from app.services import prefs, resources
    assert "CUDA_VISIBLE_DEVICES" not in resources.engine_env() or prefs.get("gpu_index") >= 0
