"""Adversarial and boundary tests: hostile input, abusive sizes, injection attempts, concurrency."""
import json
import re
import struct
import threading
import time
import zlib

import pytest
from fastapi.testclient import TestClient

from conftest import TOKEN, upload

H = {"Host": "127.0.0.1:8765"}


def anon(client, **kw):
    return TestClient(client.app, base_url="http://127.0.0.1:8765", **kw)


# ------------------------------------------------------------------ guard
@pytest.mark.parametrize("host", ["evil.example", "127.0.0.1.evil.example:8765", "localhost:8765@evil.example", "[::1]:9999", "127.0.0.1:8766", ""])
def test_bad_host_variants_rejected(client, host):
    c = TestClient(client.app, base_url="http://127.0.0.1:8765", headers={"X-CH-Token": TOKEN})
    r = c.get("/api/projects", headers={"Host": host})
    assert r.status_code == 403


@pytest.mark.parametrize("origin", ["null", "http://127.0.0.1:8766", "http://127.0.0.1.evil.example", "https://127.0.0.1:8765", "file://", "http://localhost:8765/"])
def test_bad_origin_variants_rejected(client, origin):
    assert client.get("/api/projects", headers={"Origin": origin}).status_code == 403


def test_cross_site_fetch_metadata_rejected_even_with_token(client):
    assert client.get("/api/projects", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.get("/api/projects", headers={"Sec-Fetch-Site": "same-origin"}).status_code == 200
    # the HTML page itself (which carries the token) must not be fetchable cross-site either
    assert client.get("/", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403


@pytest.mark.parametrize("token", ["", " ", TOKEN + "x", TOKEN[:-1], TOKEN.upper(), "A" * 10000, "%00", TOKEN + "\x00"])
def test_token_variants_rejected(client, token):
    try:
        r = anon(client).get("/api/projects", headers={"X-CH-Token": token})
    except Exception:  # an illegal header value is refused by the client itself, which is also fine
        return
    assert r.status_code == 403


def test_token_in_query_must_be_exact_and_single(client):
    c = anon(client)
    assert c.get(f"/api/projects?token={TOKEN}x").status_code == 403
    assert c.get("/api/projects?token=").status_code == 403
    assert c.get(f"/api/projects?token=bad&token={TOKEN}").status_code == 403  # first value wins; no parameter-pollution bypass


def test_all_api_routes_need_a_token(client):
    c = anon(client)
    spec = client.get("/api/openapi.json").json()["paths"]
    assert len(spec) > 60
    n = 0
    for p, ops in spec.items():
        if p == "/api/health":
            continue
        for method in ops:
            if method.upper() in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                url = re.sub(r"\{[^}]+\}", "1", p)
                assert c.request(method.upper(), url).status_code == 403, (method, p)
                n += 1
    assert n > 80


def test_security_headers_on_every_response_kind(client):
    for r in (client.get("/api/health"), client.get("/api/projects"), client.get("/api/nope"), client.get("/"), anon(client).get("/api/projects")):
        h = r.headers
        assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
        assert "frame-ancestors 'none'" in h["content-security-policy"] and "script-src 'self'" in h["content-security-policy"]
        assert h["referrer-policy"] == "no-referrer"


def test_body_size_caps(client):
    big = "x" * (17 * 1024 * 1024)
    r = client.post("/api/projects", content=json.dumps({"name": big}), headers={"content-type": "application/json"})
    assert r.status_code == 413
    # no content-length (chunked) must be counted too
    def gen():
        for _ in range(20):
            yield b"a" * (1024 * 1024)
    r = client.post("/api/projects", content=gen(), headers={"content-type": "application/json"})
    assert r.status_code == 413


# ------------------------------------------------------------------ paths and files
def test_static_path_traversal(client):
    for p in ("/../../etc/passwd", "/..%2f..%2fetc/passwd", "/%2e%2e/%2e%2e/etc/passwd", "/assets/../../../etc/passwd", "//etc/passwd", "/..\\..\\windows\\win.ini"):
        r = client.get(p)
        assert "root:" not in r.text and "[fonts]" not in r.text.lower(), p


@pytest.mark.parametrize("name", ["../../evil.png", "..\\..\\evil.png", "/etc/passwd.png", "C:\\Windows\\x.png", "a" * 500 + ".png", "x.png\x00.exe", "con.png", "..png", "   .png"])
def test_hostile_upload_filenames_stay_confined(client, sample_image, name):
    with open(sample_image, "rb") as f:
        r = client.post("/api/assets/upload", files={"file": (name, f)})
    assert r.status_code in (200, 400), r.text  # refusing a strange name is fine; accepting must be safe
    if r.status_code == 400:
        return
    a = r.json()
    p = client.settings.data_root / a["path"]
    assert p.resolve().is_relative_to(client.settings.data_root.resolve())
    assert len(p.name) < 200 and "/" not in a["name"] and "\\" not in a["name"] and "\x00" not in a["name"]


def test_upload_content_must_match_extension(client, tmp_path):
    exe = tmp_path / "evil.mp4"
    exe.write_bytes(b"MZ\x90\x00" + b"\x00" * 200)
    r = client.post("/api/assets/upload", files={"file": ("evil.mp4", exe.read_bytes())})
    assert r.status_code == 400
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
    assert client.post("/api/assets/upload", files={"file": ("pic.mp4", png)}).status_code == 400
    assert client.post("/api/assets/upload", files={"file": ("page.html", b"<script>alert(1)</script>")}).status_code in (400, 415)
    assert client.post("/api/assets/upload", files={"file": ("empty.png", b"")}).status_code == 400
    assert client.post("/api/assets/upload", files={"file": ("noext", b"hello")}).status_code in (200, 400)  # never a crash


def test_upload_size_boundary(client, sample_image):
    assert client.put("/api/settings", json={"values": {"max_upload_gb": 0.00002}}).status_code == 200  # ~21 KB
    data = sample_image.read_bytes()
    limit = int(0.00002 * 2**30)
    assert len(data) < limit
    assert client.post("/api/assets/upload", files={"file": ("a.png", data)}).status_code == 200
    padded = data + b"\0" * (limit - len(data) + 1)  # one byte over
    assert client.post("/api/assets/upload", files={"file": ("b.png", padded)}).status_code == 413
    leftovers = list(client.settings.tmp_dir.glob("up-*"))
    assert leftovers == []  # a rejected upload leaves nothing behind


def _png(w, h):
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\x00" * ((w + 7) // 8) for _ in range(h))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 1, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def test_decompression_bomb_image_is_refused_not_decoded(client):
    bomb = _png(30000, 30000)  # 900 MP: tiny file, enormous when decoded
    assert len(bomb) < 5_000_000
    r = client.post("/api/assets/upload", files={"file": ("bomb.png", bomb)})
    if r.status_code == 200:
        aid = r.json()["id"]
        t = client.get(f"/api/assets/{aid}/thumb")
        assert t.status_code in (404, 400, 500) or t.headers["content-type"] == "image/jpeg"
        assert client.get("/api/health").status_code == 200  # still alive and not out of memory


def test_asset_file_endpoint_cannot_read_outside(client, sample_image, tmp_path):
    a = upload(client, sample_image)
    # a tampered database row pointing outside the data root must be refused
    from app.db.models import Asset
    from app.db.session import session_scope
    with session_scope() as db:
        db.get(Asset, a["id"]).path = "../../../../etc/passwd"
    r = client.get(f"/api/assets/{a['id']}/file")
    assert r.status_code in (400, 404) and "root:" not in r.text


def test_register_local_model_rules(client, tmp_path):
    for bad in ("/etc/passwd", "/nonexistent/model.gguf", "../../etc/shadow", ""):
        assert client.post("/api/models/import-local", json={"path": bad, "task": "instruction"}).status_code == 400
    f = tmp_path / "x.gguf"
    f.write_bytes(b"GGUF" + b"\0" * 100)
    assert client.post("/api/models/import-local", json={"path": str(f), "task": "not-a-task"}).status_code == 400
    assert client.post("/api/models/import-local", json={"path": str(f), "task": "instruction"}).status_code == 200
    big = tmp_path / "many"
    big.mkdir()
    for i in range(5100):
        (big / f"f{i}").write_bytes(b"")
    t0 = time.time()
    r = client.post("/api/models/import-local", json={"path": str(big), "task": "instruction"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "too_many_files" and time.time() - t0 < 5


# ------------------------------------------------------------------ injection
INJECT = ["'; DROP TABLE assets; --", "\" OR 1=1 --", "%", "_", "\\", "%' OR '1'='1", "a" * 150, "\u202e\x00evil", "{{7*7}}", "<script>alert(1)</script>", "$(touch /tmp/pwned)", "`id`", "; rm -rf /"]


@pytest.mark.parametrize("payload", INJECT)
def test_search_inputs_are_inert(client, sample_image, payload):
    upload(client, sample_image, name="normal.png")
    r = client.get("/api/assets", params={"q": payload, "tag": payload[:100]})
    assert r.status_code == 200
    assert client.get("/api/assets").json()["total"] >= 1  # table intact


def test_like_wildcards_match_literally(client, sample_image):
    with open(sample_image, "rb") as f:
        client.post("/api/assets/upload", files={"file": ("a.png", f)}, data={"tags": "100%,a_b"})
    with open(sample_image, "rb") as f:
        client.post("/api/assets/upload", files={"file": ("b.png", f)}, data={"tags": "plain"})
    n = lambda **p: client.get("/api/assets", params=p).json()["total"]  # noqa: E731
    assert n(q="%") == 1 and n(tag="100%") == 1 and n(tag="%") == 0  # "%" is a literal, not "match everything"
    assert n(q="_") == 1 and n(q="zz_") == 0
    assert n(q="plain") == 1


def test_shell_metacharacters_in_names_never_execute(client, sample_video, tmp_path):
    marker = tmp_path / "pwned"
    name = f"a;touch {marker};b$(touch {marker}).mp4"
    a = upload(client, sample_video, name=name)
    r = client.post("/api/video/render", json={"edl": {"clips": [{"asset_id": a["id"], "start": 0, "end": 1}], "resolution": "480p"}, "name": f"x;touch {marker}"})
    assert r.status_code == 200
    from conftest import wait_job
    assert wait_job(client, r.json()["job_id"], 90)["status"] == "succeeded"
    assert not marker.exists()


def test_proc_allowlist_and_argv_discipline(tmp_path):
    from app.core import proc
    from app.core.errors import AppError
    for bad in (["sh", "-c", "id"], ["/bin/bash"], ["python3", "-c", "1"], ["curl", "http://x"], ["ffmpeg;id"], []):
        with pytest.raises(AppError):
            proc.run(bad)
    with pytest.raises(AppError):
        proc.run(["ffmpeg", 5])  # type: ignore[list-item]
    ff = proc.find_exe("ffmpeg")
    marker = tmp_path / "m"
    r = proc.run([ff, "-version", f"; touch {marker}"], check=False)  # extra args are literal argv items
    assert not marker.exists()


# ------------------------------------------------------------------ EDL / subtitles abuse
def edl_job(client, edl):
    return client.post("/api/video/render", json={"edl": edl, "name": "t"})


def test_edl_boundaries(client, sample_video):
    a = upload(client, sample_video)["id"]
    ok = {"clips": [{"asset_id": a, "start": 0, "end": 1}]}
    assert edl_job(client, ok).status_code == 200
    bad_cases = [
        {"clips": []},
        {"clips": [{"asset_id": a, "start": 0, "end": 1}] * 61},
        {"clips": [{"asset_id": a, "start": 5, "end": 5}]},
        {"clips": [{"asset_id": a, "start": 5, "end": 1}]},
        {"clips": [{"asset_id": a, "start": -1, "end": 1}]},
        {"clips": [{"asset_id": a, "start": 0, "end": 1, "speed": 0}]},
        {"clips": [{"asset_id": a, "start": 0, "end": 1, "speed": 100}]},
        {"clips": [{"asset_id": a, "start": 0, "end": 1, "volume": -1}]},
        {"clips": [{"asset_id": a, "start": 0, "end": 1}], "crf": 0},
        {"clips": [{"asset_id": a, "start": 0, "end": 1}], "fps": 100000},
        {"clips": [{"asset_id": a, "start": 0, "end": 1}], "rotate": 45},
        {"clips": [{"asset_id": a, "start": 0, "end": 1}], "aspect": "7:3; rm"},
        {"clips": [{"asset_id": a, "start": 0, "end": 1}], "crop": {"x": 2, "y": 0, "w": 1, "h": 1}},
        {"clips": [{"asset_id": "1; ls", "start": 0, "end": 1}]},
        {"clips": [{"asset_id": a, "start": 0, "end": "abc"}]},
    ]
    for b in bad_cases:
        r = edl_job(client, b)
        assert r.status_code == 422, (b, r.text)
    assert edl_job(client, {"clips": [{"asset_id": a, "start": 0, "end": 1}] * 60}).status_code == 200  # exactly at the limit


def test_edl_infinity_and_nan_rejected(client, sample_video):
    a = upload(client, sample_video)["id"]
    for val in ("Infinity", "-Infinity", "NaN"):
        body = '{"edl":{"clips":[{"asset_id":%d,"start":0,"end":%s}]},"name":"t"}' % (a, val)
        r = client.post("/api/video/render", content=body, headers={"content-type": "application/json"})
        assert r.status_code == 422, val


def test_edl_unknown_asset_is_clean_error(client):
    r = edl_job(client, {"clips": [{"asset_id": 99999, "start": 0, "end": 1}]})
    if r.status_code == 200:
        from conftest import wait_job
        j = wait_job(client, r.json()["job_id"])
        assert j["status"] == "failed" and "traceback" not in (j["error"] or "").lower()
    else:
        assert r.status_code in (400, 404, 422)


def test_ass_injection_is_neutralised():
    from app.media.subtitles import to_ass
    evil = "x\nDialogue: 0,0:00:00.00,0:09:00.00,Default,,0,0,0,,{\\pos(0,0)}INJECTED\r\n[Script Info]\x00\u2028"
    out = to_ass([{"start": 0, "end": 1, "text": evil}], {"font": "Arial,\nInjected", "size": "NaN", "align": "5,0,0", "primary": "zz", "bold": "yes"}, 640, 360)
    dialogue = [l for l in out.splitlines() if l.startswith("Dialogue:")]
    assert len(dialogue) == 1  # the newline did not create a second event
    assert "{\\pos" not in out and "\x00" not in out and "\u2028" not in out
    assert [l for l in out.splitlines() if l.startswith("[")] == ["[Script Info]", "[V4+ Styles]", "[Events]"]  # no new section
    style = [l for l in out.splitlines() if l.startswith("Style:")][0]
    assert style.count(",") == 22  # field count is intact


def test_ass_karaoke_words_sanitised_and_extreme_values():
    from app.media.subtitles import to_ass
    cue = {"start": float("nan"), "end": 1e300, "text": "a", "words": [{"word": "hi{\\fs999}\n", "start": 0, "end": 1}, {"word": "bad"}]}
    out = to_ass([cue], {"preset": "highlight"}, 2, 2)
    assert "\\fs999" not in out and "\n\n\n" not in out
    to_ass([], "nonexistent-style", 640, 360)
    to_ass([{}], None, 640, 360)  # a cue with no fields must not crash


# ------------------------------------------------------------------ settings, secrets
def test_secrets_never_leak(client):
    client.put("/api/settings", json={"values": {"hf_token": "hf_SECRETSECRET123456"}})
    for path in ("/api/settings", "/api/settings/export", "/api/dashboard", "/api/logs", "/api/system/performance"):
        assert "SECRETSECRET" not in client.get(path).text, path
    rep = client.post("/api/logs/report")
    assert "SECRETSECRET" not in rep.text


def test_settings_reject_unknown_keys_and_wrong_types(client):
    put = lambda **v: client.put("/api/settings", json={"values": v})  # noqa: E731
    assert put(__proto__={"x": 1}, not_a_setting=1, cpu_concurrency=2).status_code == 200
    after = client.get("/api/settings").json()["values"]
    assert "not_a_setting" not in after and "__proto__" not in after
    bad = [{"cpu_concurrency": "lots"}, {"cpu_concurrency": -5}, {"cpu_concurrency": 10**9}, {"cpu_concurrency": 1.5}, {"cpu_concurrency": True},
           {"gpu_index": "x"}, {"gpu_index": 99}, {"gpu_index": -2}, {"llm_base_url": "http://evil.example:80"}, {"llm_base_url": "http://127.0.0.1@evil.example/"},
           {"llm_base_url": "http://localhost.evil.example"}, {"llm_base_url": "file:///etc/passwd"}, {"comfyui_url": "http://evil.example"}, {"ollama_url": "http://10.0.0.5:11434"},
           {"device": "tpu"}, {"quality": ["x"]}, {"low_memory": "yes"}, {"max_upload_gb": -1}, {"max_upload_gb": 0}, {"max_upload_gb": "big"}, {"default_language": {"a": 1}}, {"favorite_tools": "x"}, {"favorite_tools": [1]}]
    for b in bad:
        r = put(**b)
        assert r.status_code in (400, 422), (b, r.status_code)
    s = client.get("/api/settings").json()["values"]
    assert s["llm_base_url"] == "" and s["cpu_concurrency"] == 2 and "evil" not in s["comfyui_url"]
    assert put(cpu_concurrency=4, llm_base_url="http://127.0.0.1:8080", max_upload_gb=1).status_code == 200  # the valid edges still work
    assert put(cpu_concurrency=1).status_code == 200 and put(cpu_concurrency=5).status_code == 400 and put(cpu_concurrency=0).status_code == 400


def test_settings_import_cannot_set_secrets(client):
    assert client.post("/api/settings/import", json={"app": "creatorhub", "preferences": {"hf_token": "stolen", "low_memory": True}}).status_code == 200
    v = client.get("/api/settings").json()["values"]
    assert v["hf_token"] is False and v["low_memory"] is True
    # an imported file may not do what the Settings page cannot
    for bad in ({"llm_base_url": "http://evil.example"}, {"cpu_concurrency": 10**9}, {"comfyui_url": "http://8.8.8.8"}):
        assert client.post("/api/settings/import", json={"app": "creatorhub", "preferences": bad}).status_code == 400
    assert client.get("/api/settings").json()["values"]["llm_base_url"] == ""


# ------------------------------------------------------------------ boundaries on parameters
@pytest.mark.parametrize("params,expected", [({"limit": 0}, 422), ({"limit": 501}, 422), ({"limit": -1}, 422), ({"offset": -1}, 422), ({"limit": 1}, 200), ({"limit": 500}, 200), ({"limit": "x"}, 422), ({"sort": "'; --"}, 200)])
def test_pagination_boundaries(client, params, expected):
    assert client.get("/api/assets", params=params).status_code == expected


def test_not_found_and_bad_ids(client):
    for p in ("/api/assets/0", "/api/assets/-1", "/api/assets/99999999999999999999", "/api/assets/abc", "/api/projects/999999", "/api/jobs/999999", "/api/models/999999"):
        r = client.get(p)
        assert r.status_code in (404, 422), (p, r.status_code)
        assert "Traceback" not in r.text


def test_every_error_is_json_with_a_message(client):
    for r in (client.get("/api/nope"), client.post("/api/projects", json={}), client.post("/api/projects", content="{not json", headers={"content-type": "application/json"}),
              client.post("/api/projects", json={"name": 5}), client.get("/api/assets/zzz")):
        assert r.status_code >= 400
        assert "Traceback" not in r.text and "File \"/" not in r.text


def test_huge_and_odd_text_fields(client):
    assert client.post("/api/projects", json={"name": "x" * 200_000}).status_code in (200, 413, 422)
    assert client.post("/api/projects", json={"name": "🎬" * 50 + "\u0000"}).status_code in (200, 422)
    assert client.post("/api/assets/text", json={"content": "x" * 5_000_001, "name": "a"}).status_code == 422
    r = client.post("/api/assets/text", json={"content": "ok", "name": "../../escape.txt"})
    assert r.status_code == 200 and (client.settings.data_root / r.json()["path"]).resolve().is_relative_to(client.settings.data_root.resolve())


# ------------------------------------------------------------------ concurrency
def test_concurrent_requests_do_not_corrupt_state(client):
    errors = []

    def worker(i):
        try:
            for j in range(10):
                r = client.post("/api/projects", json={"name": f"p{i}-{j}"})
                assert r.status_code == 200
                assert client.get("/api/projects").status_code == 200
                assert client.put("/api/settings", json={"values": {"low_memory": bool(j % 2)}}).status_code == 200
        except Exception as e:  # noqa: BLE001
            errors.append(repr(e))

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    assert not errors, errors[:3]
    names = [p["name"] for p in client.get("/api/projects").json()]
    assert len(names) == len(set(names)) == 80


def test_parallel_uploads(client, sample_image):
    out, errs = [], []

    def go(i):
        try:
            out.append(upload(client, sample_image, name=f"p{i}.png")["id"])
        except Exception as e:  # noqa: BLE001
            errs.append(repr(e))

    ts = [threading.Thread(target=go, args=(i,)) for i in range(12)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    assert not errs and len(set(out)) == 12
    paths = {a["path"] for a in client.get("/api/assets").json()["items"]}
    assert len(paths) == 12  # no two uploads share a file
