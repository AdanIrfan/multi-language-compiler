"""Run compile jobs in an isolated, resource-limited worker process.

Each job gets a fresh `python -I compile_worker.py` process:
  * a wall-clock timeout (the process is killed when it expires),
  * CPU-time, memory, file-write and process-creation limits (POSIX),
  * an empty environment and a throw-away working directory,
  * a cap on how much output is read back.

This is process-level isolation, suitable for a tool that listens only on
127.0.0.1. It is not a container: for a public deployment run the worker
inside a container/VM sandbox as well.
"""

import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WORKER = os.path.join(BASE_DIR, "compile_worker.py")

LANGUAGES = {
    "C": {"extension": "c", "label": "C"},
    "C++": {"extension": "cpp", "label": "C++"},
    "Python": {"extension": "py", "label": "Python 3"},
}

WALL_TIMEOUT_SECONDS = 10
CPU_LIMIT_SECONDS = 6
MEMORY_LIMIT_MB = 512
MAX_WORKER_OUTPUT = 8_000_000      # bytes of protocol output read back
MAX_CONCURRENT_JOBS = 4

_slots = threading.BoundedSemaphore(MAX_CONCURRENT_JOBS)


class SandboxBusy(Exception):
    """All worker slots are in use."""


def _parse_messages(raw, token):
    messages = {}
    for line in raw.decode("utf-8", "replace").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(msg, dict) and msg.get("token") == token and msg.get("type") in ("analysis", "execution"):
            messages[msg["type"]] = msg
    return messages


def run_job(language, code, stdin="", timeout=WALL_TIMEOUT_SECONDS, wait_for_slot=15):
    """Compile and run code. Returns the API result dictionary."""
    if language not in LANGUAGES:
        raise ValueError(f"Unsupported language: {language}")
    if not _slots.acquire(timeout=wait_for_slot):
        raise SandboxBusy("The compiler is busy, please try again in a moment")
    try:
        return _run(language, code, stdin or "", timeout)
    finally:
        _slots.release()


def _run(language, code, stdin, timeout):
    token = secrets.token_hex(16)
    job = json.dumps({
        "token": token, "language": language, "code": code, "stdin": stdin,
        "cpu_seconds": CPU_LIMIT_SECONDS, "memory_mb": MEMORY_LIMIT_MB,
    }).encode("utf-8")
    env = {"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1",
           "PATH": os.environ.get("PATH", "") if os.name == "nt" else "/usr/bin:/bin"}
    if os.name == "nt":
        env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", "")

    started = time.perf_counter()
    timed_out = False
    with tempfile.TemporaryDirectory(prefix="compiler-studio-") as workdir:
        proc = subprocess.Popen(
            [sys.executable, "-I", WORKER],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=workdir, env=env,
            start_new_session=(os.name != "nt"),
        )
        try:
            raw_out, raw_err = proc.communicate(job, timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            proc.kill()
            raw_out, raw_err = proc.communicate()
    elapsed_ms = (time.perf_counter() - started) * 1000

    raw_out = raw_out[:MAX_WORKER_OUTPUT]
    messages = _parse_messages(raw_out, token)
    analysis = messages.get("analysis")
    execution = messages.get("execution")
    return _build_result(language, analysis, execution, proc.returncode, timed_out,
                         raw_err.decode("utf-8", "replace"), elapsed_ms, timeout)


def _build_result(language, analysis, execution, returncode, timed_out, worker_err, elapsed_ms, timeout):
    result = {
        "language": language,
        "status": "internal_error",
        "success": False,
        "stdout": "",
        "stderr": "",
        "exit_code": None,
        "diagnostics": [],
        "stages": {"tokens": [], "parse_tree": None, "tac": [], "parse_table": {}},
        "output": "",
        "time_ms": {"compile": None, "execute": None, "total": round(elapsed_ms, 1)},
    }
    log = ""
    if analysis:
        result["stages"] = analysis["stages"]
        result["diagnostics"] = analysis["diagnostics"]
        result["time_ms"]["compile"] = analysis["compile_ms"]
        log = analysis["log"]

    if execution:
        result.update({k: execution[k] for k in ("status", "stdout", "stderr", "exit_code")})
        result["time_ms"]["execute"] = execution["execute_ms"]
        log += execution["log"]
    else:
        if timed_out:
            status, message = "timeout", f"Time limit exceeded: the program ran longer than {timeout} seconds and was stopped."
        elif returncode is not None and returncode < 0 and -returncode in (24, 9):   # SIGXCPU / SIGKILL
            status, message = "timeout", f"CPU time limit exceeded ({CPU_LIMIT_SECONDS} s); the program was stopped."
        elif "MemoryError" in worker_err:
            status, message = "limit_exceeded", f"Memory limit exceeded ({MEMORY_LIMIT_MB} MB); the program was stopped."
        elif analysis:
            status = "runtime_error"
            message = f"The program crashed (worker exit code {returncode})."
            tail = worker_err.strip().splitlines()[-1:] if worker_err.strip() else []
            if tail:
                message += f"\n{tail[0]}"
        else:
            status = "internal_error"
            message = "The compiler worker failed before producing a result."
            if worker_err.strip():
                message += "\n" + worker_err.strip().splitlines()[-1]
        result["status"] = status
        result["stderr"] = message
        log += f"\n[OUTPUT / RESULT]\n{message}\n"

    result["success"] = result["status"] == "success"
    result["output"] = log
    if not result["success"]:
        first = next((d["message"] for d in result["diagnostics"] if d["severity"] == "error"), None)
        result["error"] = first or result["stderr"] or result["status"]
    return result
