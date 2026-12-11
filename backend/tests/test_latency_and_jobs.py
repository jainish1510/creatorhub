"""Latency budgets, job-queue correctness under load, and subprocess control. Budgets are deliberately
generous (CI machines vary) but would fail on the polling/hash-twice/N+1 patterns they guard against."""
import hashlib
import os
import statistics
import threading
import time

import pytest

from app.core import proc
from app.core.errors import AppError, Cancelled
from app.jobs import manager as M
from conftest import upload, wait_job


@pytest.fixture()
def handlers():
    added = []

    def reg(name, lane="cpu"):
        def deco(fn):
            M.HANDLERS[name] = (fn, lane)
            added.append(name)
            return fn
        return deco

    yield reg
    for n in added:
        M.HANDLERS.pop(n, None)


# ------------------------------------------------------------------ job queue
def test_cpu_lane_never_exceeds_its_limit(client, handlers):
    client.put("/api/settings", json={"values": {"cpu_concurrency": 2}})
    live, peak, lock = [0], [0], threading.Lock()

    @handlers("t.busy")
    def busy(ctx):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        time.sleep(0.15)
        with lock:
            live[0] -= 1

    ids = [M.manager.submit("t.busy", {}, "b") for _ in range(12)]
    for i in ids:
        assert M.manager.wait(i, 30)["status"] == "succeeded"
    assert peak[0] == 2  # used the allowance fully, never more


def test_low_memory_serialises_everything(client, handlers):
    client.put("/api/settings", json={"values": {"cpu_concurrency": 4, "low_memory": True}})
    live, peak, lock = [0], [0], threading.Lock()

    @handlers("t.busy2")
    def busy(ctx):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        time.sleep(0.05)
        with lock:
            live[0] -= 1

    for i in [M.manager.submit("t.busy2", {}, "b") for _ in range(6)]:
        M.manager.wait(i, 30)
    assert peak[0] == 1


def test_gpu_lane_is_strictly_one_at_a_time(client, handlers):
    live, peak, lock = [0], [0], threading.Lock()

    @handlers("t.gpu", "gpu")
    def g(ctx):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        time.sleep(0.05)
        with lock:
            live[0] -= 1

    for i in [M.manager.submit("t.gpu", {}, "g") for _ in range(6)]:
        M.manager.wait(i, 30)
    assert peak[0] == 1


def test_job_dispatch_and_wait_latency(client, handlers):
    @handlers("t.noop")
    def noop(ctx):
        return {"ok": True}

    times = []
    for _ in range(15):
        t0 = time.perf_counter()
        jid = M.manager.submit("t.noop", {}, "n")
        assert M.manager.wait(jid, 10)["status"] == "succeeded"
        times.append(time.perf_counter() - t0)
    assert statistics.median(times) < 0.15, times  # event-driven; polling loops of 0.2-0.5 s would fail this
    assert max(times) < 0.8


def test_burst_of_200_jobs_drains_quickly_with_no_loss(client, handlers):
    done = []

    @handlers("t.count")
    def count(ctx):
        done.append(ctx.payload["i"])

    t0 = time.time()
    ids = [M.manager.submit("t.count", {"i": i}, "c") for i in range(200)]
    for i in ids:
        M.manager.wait(i, 60)
    assert sorted(done) == list(range(200)) and time.time() - t0 < 20


def test_cancel_running_job_is_prompt_and_cancel_queued_never_runs(client, handlers):
    ran = []

    @handlers("t.loop")
    def loop(ctx):
        ran.append(ctx.payload.get("n"))
        for _ in range(1000):
            ctx.check()
            time.sleep(0.01)

    client.put("/api/settings", json={"values": {"cpu_concurrency": 1}})
    first = M.manager.submit("t.loop", {"n": 1}, "l")
    queued = M.manager.submit("t.loop", {"n": 2}, "l")
    time.sleep(0.2)
    M.manager.cancel(queued)  # still waiting behind the first
    t0 = time.time()
    M.manager.cancel(first)
    assert M.manager.wait(first, 5)["status"] == "cancelled" and time.time() - t0 < 1.0
    assert M.manager.wait(queued, 5)["status"] == "cancelled"
    time.sleep(0.3)
    assert ran == [1]


def test_failures_are_recorded_and_do_not_kill_workers(client, handlers):
    @handlers("t.boom")
    def boom(ctx):
        raise RuntimeError("kaboom")

    @handlers("t.apperr")
    def apperr(ctx):
        raise AppError("needs a model", 400, "no_model", {"x": 1})

    @handlers("t.ok")
    def ok(ctx):
        return {"fine": 1}

    a, b = M.manager.submit("t.boom", {}, "x"), M.manager.submit("t.apperr", {}, "x")
    assert "kaboom" in M.manager.wait(a, 10)["error"]
    r = M.manager.wait(b, 10)
    assert r["status"] == "failed" and r["result"]["code"] == "no_model"
    for _ in range(10):  # all four cpu workers must still be alive
        assert M.manager.wait(M.manager.submit("t.ok", {}, "ok"), 10)["result"] == {"fine": 1}


def test_retry_then_give_up(client, handlers):
    calls = []

    @handlers("t.flaky")
    def flaky(ctx):
        calls.append(1)
        raise M.RetryableError("transient")

    jid = M.manager.submit("t.flaky", {}, "f", max_attempts=2)
    r = M.manager.wait(jid, 15)
    assert r["status"] == "failed" and len(calls) == 2


def test_unknown_job_type_and_actions_on_missing_jobs(client):
    with pytest.raises(AppError):
        M.manager.submit("nope.nothing", {})
    for action in ("cancel", "retry", "pause", "resume"):
        assert client.post(f"/api/jobs/999999/{action}").status_code in (200, 404, 400)
    assert client.post("/api/jobs/1/explode").status_code in (400, 404, 422)


def test_event_bus_slow_client_cannot_block_publishers(client):
    import asyncio

    from app.jobs.bus import bus

    q = bus.subscribe()
    t0 = time.time()
    for i in range(5000):  # nobody is reading: the queue is bounded and drops instead of blocking
        bus.publish({"type": "x", "i": i})
    assert time.time() - t0 < 2
    time.sleep(0.3)
    assert q.qsize() <= 2000
    bus.unsubscribe(q)


# ------------------------------------------------------------------ subprocess control
FF = lambda: proc.find_exe("ffmpeg")  # noqa: E731


def test_proc_cancel_kills_promptly():
    flag = {"c": False}
    threading.Timer(0.4, lambda: flag.update(c=True)).start()
    t0 = time.time()
    with pytest.raises(Cancelled):
        proc.run([FF(), "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=25", "-t", "600", "-f", "null", "-"], cancel=lambda: flag["c"])
    assert time.time() - t0 < 2.0


def test_proc_timeout_kills():
    t0 = time.time()
    with pytest.raises(AppError) as e:
        proc.run([FF(), "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=25", "-t", "600", "-f", "null", "-"], timeout=0.6)
    assert e.value.code == "timeout" and time.time() - t0 < 3


def test_proc_fast_command_has_no_fixed_delay():
    ts = []
    for _ in range(10):
        t0 = time.perf_counter()
        proc.run([FF(), "-version"])
        ts.append(time.perf_counter() - t0)
    assert statistics.median(ts) < 0.2  # no sleep(0.05)/poll(0.2) floors


def test_proc_callback_exception_does_not_orphan_the_process():
    def bad(line):
        raise ValueError("callback failed")

    with pytest.raises(ValueError):
        proc.run([FF(), "-f", "lavfi", "-i", "testsrc=size=64x64:rate=25", "-t", "600", "-progress", "pipe:1", "-f", "null", "-"], on_stdout_line=bad)
    time.sleep(0.3)
    assert not proc._active


def test_proc_large_stderr_does_not_deadlock():
    r = proc.run([FF(), "-v", "debug", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=25", "-t", "2", "-f", "null", "-"], timeout=30, check=False)
    assert r.returncode == 0 and len(r.stderr) > 1000


def test_proc_failure_reports_stderr_tail_and_nonzero():
    with pytest.raises(AppError) as e:
        proc.run([FF(), "-v", "error", "-i", "/definitely/not/here.mp4", "-f", "null", "-"])
    assert e.value.code == "process_failed" and "stderr" in e.value.details


# ------------------------------------------------------------------ preferences cache
def test_prefs_reads_are_cached_and_writes_visible_immediately(client):
    from app.services import prefs

    prefs.get("low_memory")
    t0 = time.perf_counter()
    for _ in range(5000):
        prefs.get("cpu_concurrency")
    assert time.perf_counter() - t0 < 0.25  # was one DB session per call
    client.put("/api/settings", json={"values": {"cpu_concurrency": 3}})
    assert prefs.get("cpu_concurrency") == 3
    client.put("/api/settings", json={"values": {"cpu_concurrency": 1}})
    assert prefs.get("cpu_concurrency") == 1


def test_prefs_rolled_back_write_is_never_visible(client):
    from app.db.session import session_scope
    from app.services import prefs

    prefs.get("quality")
    try:
        with session_scope() as db:
            prefs.set_many(db, {"quality": "high"})
            assert prefs.get("quality", db) == "high"  # visible inside its own transaction
            raise RuntimeError("abort")
    except RuntimeError:
        pass
    assert prefs.get("quality") == "balanced"


def test_prefs_new_app_instance_does_not_see_old_cache(tmp_path):
    from app.core.config import Settings
    from app.main import create_app
    from fastapi.testclient import TestClient
    from app.services import prefs

    for n, val in ((1, True), (2, False)):
        s = Settings(data_root=tmp_path / f"d{n}", token="t", port=8765)
        with TestClient(create_app(s), base_url="http://127.0.0.1:8765", headers={"X-CH-Token": "t"}) as c:
            if val:
                c.put("/api/settings", json={"values": {"low_memory": True}})
            assert prefs.get("low_memory") is val


# ------------------------------------------------------------------ API latency budgets
def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * p))]


def timed(fn, n=30):
    out = []
    for _ in range(n):
        t0 = time.perf_counter()
        r = fn()
        out.append(time.perf_counter() - t0)
        assert r.status_code == 200
    return out


def test_core_endpoints_stay_fast(client):
    for path, budget in (("/api/health", 0.05), ("/api/projects", 0.1), ("/api/settings", 0.1), ("/api/jobs", 0.1), ("/api/dashboard", 0.4), ("/api/assets", 0.1)):
        ts = timed(lambda: client.get(path))
        assert pct(ts, 0.9) < budget, (path, pct(ts, 0.9))


def test_listing_1000_assets_is_fast_and_paginates(client, sample_image):
    from app.db.models import Asset
    from app.db.session import session_scope

    with session_scope() as db:
        db.add_all([Asset(kind="image", name=f"a{i}.png", path=f"library/x{i}.png", sha256=f"{i:064d}", size=1, mime="image/png", tags=["t"], origin="imported") for i in range(1000)])
    for params in ({}, {"q": "a99"}, {"tag": "t", "limit": 50}, {"kind": "image", "sort": "name", "offset": 900}):
        ts = timed(lambda: client.get("/api/assets", params=params), 10)
        assert pct(ts, 0.9) < 0.35, (params, ts)
    assert client.get("/api/assets", params={"limit": 500}).json()["items"].__len__() == 500
    assert client.get("/api/assets", params={"offset": 999, "limit": 5}).json()["items"].__len__() == 1


def test_upload_hash_is_correct_and_fast(client, tmp_path):
    from PIL import Image

    p = tmp_path / "big.png"
    Image.frombytes("RGB", (1500, 1500), os.urandom(1500 * 1500 * 3)).save(p, compress_level=0)  # ~6.7 MB
    data = p.read_bytes()
    t0 = time.time()
    a = upload(client, p)
    assert time.time() - t0 < 3
    assert a["sha256"] == hashlib.sha256(data).hexdigest() and a["size"] == len(data)


def test_video_upload_does_not_block_on_thumbnail(client, sample_video):
    t0 = time.time()
    a = upload(client, sample_video)
    first = time.time() - t0
    assert first < 2.5
    r = client.get(f"/api/assets/{a['id']}/thumb")  # created lazily on first request
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    t0 = time.perf_counter()
    assert client.get(f"/api/assets/{a['id']}/thumb").status_code == 200
    assert time.perf_counter() - t0 < 0.1


def test_media_serving_supports_range_requests(client, sample_video):
    a = upload(client, sample_video)
    full = client.get(f"/api/assets/{a['id']}/file")
    part = client.get(f"/api/assets/{a['id']}/file", headers={"Range": "bytes=0-99"})
    assert part.status_code == 206 and len(part.content) == 100 and part.content == full.content[:100]
    assert client.get(f"/api/assets/{a['id']}/file", headers={"Range": "bytes=999999999-"}).status_code == 416


def test_spa_index_is_cached_and_carries_token(client, tmp_path):
    dist = tmp_path / "fake-dist"  # never touch the real frontend build
    client.settings.frontend_dist = dist
    dist.mkdir(parents=True, exist_ok=True)
    (dist / "index.html").write_text("<html><head></head><body>hi</body></html>")
    r = client.get("/some/route")
    assert 'name="ch-token"' in r.text and r.headers["cache-control"] == "no-store"
    (dist / "index.html").write_text("<html><head></head><body>changed</body></html>")
    time.sleep(0.01)
    assert "changed" in client.get("/other").text  # cache follows the file's mtime
    (dist / "assets").mkdir(exist_ok=True)
    (dist / "assets" / "x-abc123.js").write_text("1")
    assert "immutable" in client.get("/assets/x-abc123.js").headers["cache-control"]
