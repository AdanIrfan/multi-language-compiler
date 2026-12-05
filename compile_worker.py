"""Isolated compile/run worker.

Started by sandbox.py as a separate, short-lived Python process
(`python -I compile_worker.py`). It reads one JSON job from stdin, applies
OS resource limits to itself, runs the compiler pipeline and writes JSON
lines to stdout:

    {"token": ..., "type": "analysis", ...}   once the stages are built
    {"token": ..., "type": "execution", ...}  after the program has run

Sending the analysis first means the parent can still show tokens, tree
and TAC when the program is killed for exceeding its time limit.
"""

import io
import json
import os
import sys
import time
from contextlib import redirect_stdout

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)   # -I mode does not add the script directory


def apply_limits(cpu_seconds, memory_mb):
    """POSIX resource limits. Silently skipped where unsupported (Windows)."""
    try:
        import resource
    except ImportError:
        return False

    def limit(name, value):
        res = getattr(resource, name, None)
        if res is None:
            return
        try:
            soft, hard = resource.getrlimit(res)
            if hard != resource.RLIM_INFINITY:
                value = min(value, hard)
            resource.setrlimit(res, (value, value if name != "RLIMIT_CPU" else value + 1))
        except (ValueError, OSError):
            pass

    limit("RLIMIT_CPU", cpu_seconds)                  # SIGXCPU after N CPU seconds
    limit("RLIMIT_AS", memory_mb * 1024 * 1024)       # address-space (memory) cap
    limit("RLIMIT_FSIZE", 0)                          # may not write files
    limit("RLIMIT_NPROC", 0)                          # may not fork/spawn processes
    limit("RLIMIT_CORE", 0)
    return True


def main():
    out = sys.stdout                 # protocol channel (captured by parent)
    job = json.loads(sys.stdin.read())
    token = job["token"]
    sys.stdin = io.StringIO("")      # user code must not see the job

    def send(payload):
        payload["token"] = token
        out.write(json.dumps(payload, ensure_ascii=False) + "\n")
        out.flush()

    limited = apply_limits(job.get("cpu_seconds", 5), job.get("memory_mb", 512))

    from c_compiler import CCompiler
    from cpp_compiler import CppCompiler
    from python_compiler import PythonCompiler
    compilers = {"C": CCompiler, "C++": CppCompiler, "Python": PythonCompiler}

    compiler = compilers[job["language"]](job["code"], job.get("stdin", ""))
    log = io.StringIO()
    t0 = time.perf_counter()
    with redirect_stdout(log):
        analysis = compiler.analyze()
    compile_ms = (time.perf_counter() - t0) * 1000
    send({
        "type": "analysis",
        "stages": analysis.to_dict(),
        "diagnostics": [d.to_dict() for d in analysis.diagnostics],
        "log": log.getvalue(),
        "compile_ms": round(compile_ms, 2),
        "limits_applied": limited,
    })

    run_log = io.StringIO()
    t1 = time.perf_counter()
    with redirect_stdout(run_log):
        execution = compiler.run(analysis)
    send({
        "type": "execution",
        "status": execution.status,
        "stdout": execution.stdout,
        "stderr": execution.stderr,
        "exit_code": execution.exit_code,
        "log": run_log.getvalue(),
        "execute_ms": round((time.perf_counter() - t1) * 1000, 2),
    })


if __name__ == "__main__":
    main()
