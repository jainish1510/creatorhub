from conftest import upload, wait_job

SRT = "1\n00:00:00,000 --> 00:00:01,000\nThis is a very long caption that is read far too quickly by anyone at all\n\n2\n00:00:02,000 --> 00:00:05,000\nShort and fine.\n"


def test_caption_quality_tool(client):
    r = client.post("/api/tools/caption_quality/run", json={"params": {"text": SRT}}).json()["result"]
    types = {i["type"] for i in r["issues"]}
    assert "reading_speed" in types and "line_length" in types and not r["passed"]
    ok = client.post("/api/tools/caption_quality/run", json={"params": {"text": "1\n00:00:00,000 --> 00:00:03,000\nHello there.\n"}}).json()["result"]
    assert ok["passed"]


def test_onboarding_plan_and_flag(client):
    r = client.get("/api/onboarding/plan?goals=writing,video").json()
    tasks = [s["task"] for s in r["steps"]]
    assert tasks == ["instruction", "speech_recognition"]
    assert all(s["pick"] is None or s["pick"]["approx_mb"] > 0 for s in r["steps"])
    assert r["download_bytes"] >= 0 and "ffmpeg" in r["tools"]
    assert client.get("/api/settings").json()["values"]["onboarded"] is False
    client.put("/api/settings", json={"values": {"onboarded": True}})
    assert client.get("/api/settings").json()["values"]["onboarded"] is True


def test_estimate_without_history_is_honest(client):
    r = client.get("/api/video/estimate?seconds=30").json()
    assert r["seconds"] is None or r["seconds"] > 0
    assert r["basis"]


def test_proxy_made_and_served(client, sample_video):
    a = upload(client, sample_video)
    assert client.get(f"/api/assets/{a['id']}/proxy-status").json()["ready"] is False
    jid = client.post(f"/api/assets/{a['id']}/proxy").json()["job_id"]
    assert wait_job(client, jid)["status"] == "succeeded"
    assert client.get(f"/api/assets/{a['id']}/proxy-status").json()["ready"] is True
    r = client.get(f"/api/assets/{a['id']}/proxy")
    assert r.status_code == 200 and r.headers["content-type"] == "video/mp4"
    assert client.post(f"/api/assets/{a['id']}/proxy").json() == {"ready": True}


def test_brand_check_palette_and_logo(client, tmp_path, sample_video):
    from PIL import Image, ImageDraw
    logo = Image.new("RGB", (120, 120), "white")
    d = ImageDraw.Draw(logo)
    d.ellipse((10, 10, 110, 110), fill="#ff0000")
    d.polygon([(30, 90), (60, 20), (95, 85)], fill="#0000ff")
    d.rectangle((50, 50, 70, 100), fill="black")
    lp = tmp_path / "logo.png"
    logo.save(lp)
    canvas = Image.new("RGB", (1280, 720), "#f0f0f0")
    canvas.paste(logo.resize((190, 190)), (900, 80))
    cp = tmp_path / "thumb.png"
    canvas.save(cp)
    other = Image.new("RGB", (1280, 720), "#f0f0f0")
    op = tmp_path / "plain.png"
    other.save(op)
    la, ca, oa = upload(client, lp), upload(client, cp), upload(client, op)
    kit = client.post("/api/brand", json={"name": "K", "colors": ["#ff0000", "#0000ff"], "logo_asset_id": la["id"]}).json()
    by = {c["id"]: c for c in client.post(f"/api/brand/{kit['id']}/check", json={"asset_id": ca["id"]}).json()["checks"]}
    assert by["logo"]["ok"] is True and by["aspect"]["ok"] is True
    by2 = {c["id"]: c for c in client.post(f"/api/brand/{kit['id']}/check", json={"asset_id": oa["id"]}).json()["checks"]}
    assert by2["logo"]["ok"] is False
    v = upload(client, sample_video)
    rv = client.post(f"/api/brand/{kit['id']}/check", json={"asset_id": v["id"]}).json()
    assert any(c["id"] == "loudness" for c in rv["checks"])


def test_performance_report(client):
    r = client.get("/api/system/performance").json()
    assert "tips" in r and "job_stats" in r and r["ram_total_mb"] > 0


def test_recipes_and_new_templates_valid(client):
    from app.workflows import engine as W
    for t in W.TEMPLATES:
        errs = [e for e in W.validate_graph(t["graph"])]
        assert errs == [], (t["name"], errs)
    rs = client.get("/api/workflows/recipes").json()
    assert {r["id"] for r in rs} == {"shorts", "faceless", "titles", "social"}
    assert all(isinstance(r["missing"], list) for r in rs)
    r = client.post("/api/workflows/recipes/social/run", json={"value": "A reasonably long article about practising guitar every day."})
    assert r.status_code == 200 and r.json()["status"] in ("queued", "running", "failed")


def test_network_failure_is_a_clear_502(client, monkeypatch):
    import httpx
    from app.models_center import hf

    def boom(*a, **k):
        raise httpx.ConnectError("no route")
    monkeypatch.setattr(hf, "_client", boom)
    r = client.get("/api/models/info?repo=a/b&task=instruction")
    assert r.status_code == 502 and r.json()["error"]["code"] == "network"
