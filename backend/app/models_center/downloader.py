"""Resumable, verified downloads from the Hub. Runs as an `io` job; state lives in model_downloads."""
from __future__ import annotations

import hashlib
import logging
import shutil
from pathlib import Path

import httpx

from ..core.config import get_settings
from ..core.errors import AppError, Cancelled
from ..db.models import ModelDownload
from ..db.session import session_scope
from ..jobs.manager import JobContext, RetryableError, manager, register
from ..services import prefs
from . import hf, license as lic, registry

log = logging.getLogger("creatorhub.downloads")
pause_flags: set[int] = set()


def make_plan(repo: str, revision: str, task: str, files: list[str] | None) -> dict:
    if task not in hf.MODEL_TASKS:
        raise AppError("Unknown model task", 400)
    d = hf.info(repo, revision)
    chosen_paths = files if files is not None else hf.default_files(d["files"], task)
    by = {f["path"]: f for f in d["files"]}
    missing = [p for p in chosen_paths if p not in by]
    if missing:
        raise AppError(f"File not in repository: {missing[0]}", 400)
    chosen = [by[p] for p in chosen_paths]
    if not chosen:
        raise AppError("Choose at least one file to download (for GGUF repositories, pick a quantization).", 400)
    total = sum(f["size"] for f in chosen)
    dest = registry.dest_for(task, repo)
    dest.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(dest).free
    warnings = []
    if total > free * 0.95:
        warnings.append(f"Not enough free disk space: need {total/2**30:.1f} GB, have {free/2**30:.1f} GB.")
    if total > 8 * 2**30:
        warnings.append("This is a very large download (over 8 GB).")
    if any(f["pickle_risk"] for f in chosen):
        warnings.append("Selected files use a pickle-based format, which can execute code when loaded. Prefer .safetensors or .gguf.")
    if d["license"]["class"] in ("restricted", "unknown"):
        warnings.append(d["license"]["message"])
    gguf = [f for f in chosen if f["path"].lower().endswith(".gguf")]
    if len(gguf) > 1 or any("-of-" in f["path"] for f in gguf):
        warnings.append("Multiple GGUF files selected (split models must be merged for most runtimes). Normally pick one file.")
    return {"repo_id": repo, "revision": d["revision"], "task": task, "files": chosen, "total_bytes": total, "free_bytes": free, "dest": str(dest), "license": d["license"],
            "warnings": warnings, "blocking": [w for w in warnings if w.startswith("Not enough")], "confirm_token": registry.confirm_token(repo, d["revision"], chosen), "tags": d["tags"]}


def create_download(plan: dict, token: str) -> int:
    if token != registry.confirm_token(plan["repo_id"], plan["revision"], plan["files"]):
        raise AppError("Download was not confirmed. Review the download plan first.", 400, "not_confirmed")
    if plan["blocking"]:
        raise AppError(plan["blocking"][0], 409, "no_space")
    with session_scope() as db:
        row = ModelDownload(repo_id=plan["repo_id"], revision=plan["revision"], task=plan["task"], files=plan["files"], dest=plan["dest"], bytes_total=plan["total_bytes"],
                            meta={"license": plan["license"], "tags": plan["tags"]})
        db.add(row)
        db.flush()
        did = row.id
    start(did)
    return did


def start(download_id: int) -> int:
    pause_flags.discard(download_id)
    with session_scope() as db:
        r = db.get(ModelDownload, download_id)
        r.state, r.error = "queued", ""
    jid = manager.submit("model.download", {"download_id": download_id}, title="Download model", max_attempts=3)
    with session_scope() as db:
        r = db.get(ModelDownload, download_id)
        r.meta = {**r.meta, "job_id": jid}
    return jid


def pause(download_id: int) -> None:
    with session_scope() as db:
        r = db.get(ModelDownload, download_id)
        jid = (r.meta or {}).get("job_id") if r else None
    pause_flags.add(download_id)
    if jid:
        manager.cancel(jid)


def cancel(download_id: int) -> None:
    with session_scope() as db:
        r = db.get(ModelDownload, download_id)
        jid = (r.meta or {}).get("job_id") if r else None
        if r:
            r.state = "cancelled"
    if jid:
        manager.cancel(jid)
    with session_scope() as db:
        r = db.get(ModelDownload, download_id)
        if r:
            for f in r.files:
                Path(r.dest, f["path"] + ".part").unlink(missing_ok=True)


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 22), b""):
            h.update(c)
    return h.hexdigest()


@register("model.download", lane="io")
def run_download(ctx: JobContext) -> dict:
    did = ctx.payload["download_id"]
    with session_scope() as db:
        r = db.get(ModelDownload, did)
        if not r:
            raise AppError("Download not found", 404)
        r.state = "running"
        repo, rev, task, dest, files, total = r.repo_id, r.revision, r.task, Path(r.dest), list(r.files), r.bytes_total
        lic_info, tags = r.meta.get("license", {}), r.meta.get("tags", [])
    ep = get_settings().hf_endpoint
    headers = {"User-Agent": "creator-hub/1.0"}
    tok = prefs.get("hf_token")
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    done_before = 0
    try:
        with httpx.Client(timeout=httpx.Timeout(60, connect=15), follow_redirects=True, headers=headers) as c:
            for f in files:
                target = dest / f["path"]
                if registry_flat(task):
                    target = dest / Path(f["path"]).name
                target.parent.mkdir(parents=True, exist_ok=True)
                part = target.with_name(target.name + ".part")
                if target.exists() and (f["size"] == 0 or target.stat().st_size == f["size"]):
                    done_before += f["size"]
                    continue
                have = part.stat().st_size if part.exists() else 0
                url = f"{ep}/{repo}/resolve/{rev}/{f['path']}"
                hdr = {"Range": f"bytes={have}-"} if have else {}
                with c.stream("GET", url, headers=hdr) as resp:
                    if resp.status_code == 416:
                        have = f["size"]
                    elif resp.status_code in (401, 403):
                        raise AppError("Access denied. This model is gated; accept its terms on Hugging Face and add your token in Settings.", 403, "gated")
                    elif resp.status_code not in (200, 206):
                        raise RetryableError(f"Server returned {resp.status_code}")
                    else:
                        if resp.status_code == 200:
                            have = 0
                        with open(part, "ab" if have else "wb") as out:
                            n = have
                            last = 0.0
                            for chunk in resp.iter_bytes(1 << 20):
                                if ctx.cancelled():
                                    raise Cancelled()
                                out.write(chunk)
                                n += len(chunk)
                                cur = done_before + n
                                if cur - last > 4 * 2**20:
                                    last = cur
                                    ctx.progress(cur / total if total else 0, f"Downloading {Path(f['path']).name}")
                                    with session_scope() as db:
                                        db.get(ModelDownload, did).bytes_done = cur
                if f.get("sha256") and _sha(part) != f["sha256"]:
                    part.unlink(missing_ok=True)
                    raise AppError(f"Checksum mismatch for {f['path']}; the file was discarded. Try again.", 502, "bad_checksum")
                part.replace(target)
                done_before += f["size"]
    except Cancelled:
        with session_scope() as db:
            r = db.get(ModelDownload, did)
            if did in pause_flags:
                r.state = "paused"
            elif r.state != "cancelled":
                r.state = "cancelled"
        raise
    except (httpx.TransportError, RetryableError) as e:
        with session_scope() as db:
            db.get(ModelDownload, did).error = str(e) or "Network error"
        raise RetryableError(str(e) or "Network error")
    except AppError as e:
        with session_scope() as db:
            r = db.get(ModelDownload, did)
            r.state, r.error = "failed", e.message
        raise
    with session_scope() as db:
        r = db.get(ModelDownload, did)
        recs = registry.register_download(db, repo, rev, task, dest, files, lic_info, tags)
        r.state, r.bytes_done = "done", total
        r.model_id = recs[0].id if recs else None
    return {"models": len(recs)}


def registry_flat(task: str) -> bool:
    return task in ("image_generation", "image_editing")
