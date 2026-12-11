"""Persistent job queue with an AI lane (one heavy model at a time), a CPU lane and an IO lane."""
from __future__ import annotations

import logging
import queue
import threading
import time
import traceback
from typing import Callable

from ..core.errors import AppError, Cancelled
from ..db.models import Job, now
from ..db.session import session_scope
from ..services import prefs
from .bus import bus

log = logging.getLogger("creatorhub.jobs")
HANDLERS: dict[str, tuple[Callable, str]] = {}
LANES = ("gpu", "cpu", "io")


class RetryableError(Exception):
    """Raise from a handler to ask for a retry (attempts permitting)."""


def register(job_type: str, lane: str = "cpu"):
    def deco(fn):
        HANDLERS[job_type] = (fn, lane)
        return fn

    return deco


class JobContext:
    def __init__(self, job_id: int, payload: dict, manager: "JobManager"):
        self.job_id, self.payload, self._m = job_id, payload, manager
        self._last_pub = 0.0
        self._last_db = 0.0
        self.stage = ""

    def progress(self, p: float, stage: str | None = None) -> None:
        if stage is not None:
            self.stage = stage
        t = time.time()
        if t - self._last_pub > 0.1 or p >= 1:
            self._last_pub = t
            bus.publish({"type": "job.progress", "job_id": self.job_id, "progress": round(float(p), 4), "stage": self.stage})
        if t - self._last_db > 0.7:
            self._last_db = t
            with session_scope() as db:
                j = db.get(Job, self.job_id)
                if j:
                    j.progress, j.stage = float(p), self.stage

    def cancelled(self) -> bool:
        return self.job_id in self._m.cancel_flags

    def check(self) -> None:
        if self.cancelled():
            raise Cancelled()

    def emit(self, event: dict) -> None:
        bus.publish({**event, "job_id": self.job_id})


class JobManager:
    def __init__(self):
        self.queues: dict[str, queue.Queue] = {l: queue.Queue() for l in LANES}
        self.cancel_flags: set[int] = set()
        self.running: dict[str, int] = {l: 0 for l in LANES}
        self.lock = threading.Condition()  # also wakes workers waiting for a free lane slot
        self._done: dict[int, threading.Event] = {}
        self.threads: list[threading.Thread] = []
        self.stop = threading.Event()
        self.started = False

    # ---- lifecycle
    def start(self) -> None:
        if self.started:
            return
        self.started = True
        self.stop.clear()
        self.recover()
        for lane, n in (() if self.threads else (("gpu", 1), ("cpu", 4), ("io", 3))):
            for i in range(n):
                t = threading.Thread(target=self._worker, args=(lane,), name=f"job-{lane}-{i}", daemon=True)
                t.start()
                self.threads.append(t)

    def recover(self) -> None:
        """After a restart: running jobs cannot be resumed (marked interrupted, retry offered); queued jobs go back in line."""
        with session_scope() as db:
            for j in db.query(Job).filter(Job.status == "running").all():
                j.status, j.error, j.finished_at = "interrupted", "Interrupted by an application restart. Retry to run it again.", now()
            queued = [(j.id, j.lane) for j in db.query(Job).filter(Job.status == "queued").order_by(Job.id).all()]
        for jid, lane in queued:
            self.queues[lane].put(jid)

    def shutdown(self) -> None:
        self.stop.set()
        with self.lock:
            self.lock.notify_all()
        from ..core import proc

        proc.kill_all()
        for t in self.threads:
            t.join(2)
        self.threads = []
        self.queues = {l: queue.Queue() for l in LANES}
        self.running = {l: 0 for l in LANES}
        self.cancel_flags.clear()
        self.started = False

    def limit(self, lane: str) -> int:
        if lane == "gpu":
            return 1
        if lane == "io":
            return max(1, int(prefs.get("download_concurrency") or 1))
        n = max(1, int(prefs.get("cpu_concurrency") or 2))
        return 1 if prefs.get("low_memory") else n

    # ---- api
    def submit(self, job_type: str, payload: dict | None = None, title: str = "", project_id: int | None = None, max_attempts: int = 1, lane: str | None = None) -> int:
        if job_type not in HANDLERS:
            raise AppError(f"Unknown job type {job_type}", 500)
        lane = lane or HANDLERS[job_type][1]
        with session_scope() as db:
            j = Job(type=job_type, title=title or job_type, lane=lane, payload=payload or {}, project_id=project_id, max_attempts=max_attempts)
            db.add(j)
            db.flush()
            jid = j.id
        bus.publish({"type": "job.created", "job_id": jid, "title": title or job_type, "lane": lane})
        self.queues[lane].put(jid)
        return jid

    def cancel(self, job_id: int) -> None:
        with session_scope() as db:
            j = db.get(Job, job_id)
            if not j:
                return
            if j.status == "running":
                self.cancel_flags.add(job_id)
                j.cancel_requested = True
            elif j.status in ("queued", "paused"):
                j.status, j.finished_at = "cancelled", now()
                bus.publish({"type": "job.status", "job_id": job_id, "status": "cancelled"})
                self._notify_done(job_id)

    def pause(self, job_id: int) -> bool:
        with session_scope() as db:
            j = db.get(Job, job_id)
            if j and j.status == "queued":
                j.status = "paused"
                bus.publish({"type": "job.status", "job_id": job_id, "status": "paused"})
                return True
        return False

    def resume(self, job_id: int) -> bool:
        with session_scope() as db:
            j = db.get(Job, job_id)
            if j and j.status == "paused":
                j.status, lane = "queued", j.lane
            else:
                return False
        self.queues[lane].put(job_id)
        bus.publish({"type": "job.status", "job_id": job_id, "status": "queued"})
        return True

    def retry(self, job_id: int) -> bool:
        with session_scope() as db:
            j = db.get(Job, job_id)
            if not j or j.status not in ("failed", "cancelled", "interrupted"):
                return False
            j.status, j.error, j.progress, j.attempts, j.finished_at, j.cancel_requested = "queued", "", 0.0, 0, None, False
            lane = j.lane
        self.cancel_flags.discard(job_id)
        self.queues[lane].put(job_id)
        bus.publish({"type": "job.status", "job_id": job_id, "status": "queued"})
        return True

    def wait(self, job_id: int, timeout: float = 60) -> dict:
        """Blocks until the job reaches a final state (event-driven; the DB is only the source of truth for the result)."""
        deadline = time.time() + timeout
        with self.lock:
            ev = self._done.setdefault(job_id, threading.Event())
        try:
            while True:
                with session_scope() as db:
                    j = db.get(Job, job_id)
                    if j and j.status in ("succeeded", "failed", "cancelled", "interrupted"):
                        return {"status": j.status, "result": j.result, "error": j.error}
                left = deadline - time.time()
                if left <= 0:
                    raise TimeoutError(f"job {job_id} did not finish")
                ev.wait(min(left, 1.0))
                ev.clear()
        finally:
            with self.lock:
                self._done.pop(job_id, None)

    def _notify_done(self, job_id: int) -> None:
        with self.lock:
            ev = self._done.get(job_id)
        if ev:
            ev.set()

    # ---- worker
    def _worker(self, lane: str) -> None:
        q = self.queues[lane]
        while not self.stop.is_set():
            try:
                jid = q.get(timeout=0.5)
            except queue.Empty:
                continue
            with self.lock:
                while not self.stop.is_set() and self.running[lane] >= self.limit(lane):
                    self.lock.wait(1.0)  # woken as soon as a running job in this lane finishes
                if self.stop.is_set():
                    return
                self.running[lane] += 1
            try:
                self._run(jid)
            finally:
                with self.lock:
                    self.running[lane] -= 1
                    self.lock.notify_all()

    def _run(self, jid: int) -> None:
        with session_scope() as db:
            j = db.get(Job, jid)
            if not j or j.status != "queued":
                return
            j.status, j.started_at, j.attempts, j.progress = "running", now(), j.attempts + 1, 0.0
            jtype, payload, attempts, max_attempts = j.type, dict(j.payload), j.attempts, j.max_attempts
        bus.publish({"type": "job.status", "job_id": jid, "status": "running"})
        ctx = JobContext(jid, payload, self)
        status, result, error = "succeeded", {}, ""
        try:
            fn, _ = HANDLERS[jtype]
            result = fn(ctx) or {}
        except Cancelled:
            status = "cancelled"
        except RetryableError as e:
            if attempts < max_attempts:
                self._requeue_later(jid, attempts)
                return
            status, error = "failed", str(e)
        except AppError as e:
            status, error = "failed", e.message
            result = {"code": e.code, "details": e.details}
            log.warning("job %s failed: %s", jid, e.message)
        except Exception as e:  # noqa: BLE001
            status, error = "failed", f"{type(e).__name__}: {e}"
            log.error("job %s crashed: %s", jid, traceback.format_exc())
        self.cancel_flags.discard(jid)
        with session_scope() as db:
            j = db.get(Job, jid)
            if j:
                j.status, j.result, j.error, j.finished_at = status, result, error, now()
                if status == "succeeded":
                    j.progress = 1.0
        bus.publish({"type": "job.status", "job_id": jid, "status": status, "error": error, "result": result if status == "succeeded" else None, "code": (result or {}).get("code") if status == "failed" else None})
        self._notify_done(jid)

    def _requeue_later(self, jid: int, attempts: int) -> None:
        delay = min(30, 2 ** attempts)
        with session_scope() as db:
            j = db.get(Job, jid)
            j.status, lane = "queued", j.lane
        bus.publish({"type": "job.status", "job_id": jid, "status": "queued", "note": f"retrying in {delay}s"})
        t = threading.Timer(delay, lambda: self.queues[lane].put(jid))
        t.daemon = True
        t.start()


manager = JobManager()
