"""Safe subprocess handling: argv lists only, executable allowlist, cancellation."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .config import get_settings
from .errors import AppError, Cancelled

ALLOWED_EXES = {"ffmpeg", "ffprobe", "llama-server", "piper", "realesrgan-ncnn-vulkan", "nvidia-smi"}
_active: dict[int, subprocess.Popen] = {}


def find_exe(name: str) -> str | None:
    bin_dir = get_settings().bin_dir
    for cand in (bin_dir / name, bin_dir / f"{name}.exe"):
        if cand.exists():
            return str(cand)
    return shutil.which(name)


@dataclass
class RunResult:
    returncode: int
    stdout: str
    stderr: str


def run(args: list[str], *, cwd: str | Path | None = None, timeout: float | None = None,
        cancel: Callable[[], bool] | None = None, on_stdout_line: Callable[[str], None] | None = None,
        allow_python: bool = False, check: bool = True, stdin_text: str | None = None) -> RunResult:
    if not args or not all(isinstance(a, str) for a in args):
        raise AppError("Invalid command", 500, "bad_command")
    exe = Path(args[0]).name.lower().removesuffix(".exe")
    py_ok = allow_python and os.path.realpath(args[0]) == os.path.realpath(sys.executable)
    if exe not in ALLOWED_EXES and not py_ok:
        raise AppError(f"Executable not allowed: {exe}", 500, "bad_command")
    proc = subprocess.Popen(args, cwd=str(cwd) if cwd else None, stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", shell=False)
    _active[proc.pid] = proc
    err_buf: list[str] = []
    out_buf: list[str] = []
    killed = {"cancel": False, "timeout": False}

    def read_err():
        for line in proc.stderr:  # type: ignore[union-attr]
            err_buf.append(line)
            if len(err_buf) > 4000:
                del err_buf[:2000]

    finished = threading.Event()

    def watch():
        start = time.time()
        # wakes immediately when the process ends; otherwise checks cancel/timeout a few times a second
        while not finished.wait(0.1 if cancel else min(1.0, timeout or 1.0)):
            if cancel and cancel():
                killed["cancel"] = True
                proc.kill()
                return
            if timeout and time.time() - start > timeout:
                killed["timeout"] = True
                proc.kill()
                return

    if stdin_text is not None:
        def feed():
            try:
                proc.stdin.write(stdin_text)  # type: ignore[union-attr]
                proc.stdin.close()  # type: ignore[union-attr]
            except Exception:
                pass

        threading.Thread(target=feed, daemon=True).start()
    err_thread = threading.Thread(target=read_err, daemon=True)
    err_thread.start()
    if cancel or timeout:
        threading.Thread(target=watch, daemon=True).start()
    try:
        for line in proc.stdout:  # type: ignore[union-attr]
            line = line.rstrip("\n")
            if on_stdout_line:
                on_stdout_line(line)
            else:
                out_buf.append(line)
        proc.wait()
    except BaseException:
        proc.kill()  # a failing line callback must not leave an orphan process running
        raise
    finally:
        finished.set()
        _active.pop(proc.pid, None)
    err_thread.join(2)
    stderr = "".join(err_buf)
    if killed["cancel"]:
        raise Cancelled()
    if killed["timeout"]:
        raise AppError("The process timed out", 504, "timeout")
    if check and proc.returncode != 0:
        raise AppError(f"{exe} failed", 500, "process_failed", {"stderr": stderr[-2000:]})
    return RunResult(proc.returncode, "\n".join(out_buf), stderr)


def kill_all() -> None:
    for p in list(_active.values()):
        try:
            p.kill()
        except Exception:
            pass
