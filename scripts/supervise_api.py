"""Arena API supervisor (Faz 2.3): single-instance lock + HTTP health probe + restart.

run_system.bat now starts the API through this script instead of a bare uvicorn:

- **Single-instance lock** (`data/api.lock`, msvcrt byte-range lock): a second
  API instance cannot silently bind-conflict or double-persist the state file
  (F-03 trigger from the rev-2 audit: two live uvicorn instances were observed).
- **Real HTTP health probe** every 2 s (timeout 3 s): a process being "alive"
  without a LISTENING socket (the F-02 symptom) is detected as unhealthy; a
  busy-but-alive server answering within 3 s is NOT counted as a failure.
- **Auto-restart** after 3 consecutive failures: graceful CTRL_BREAK first
  (uvicorn shutdown → lifespan flush, no data loss), then hard tree-kill.
  Boot grace is re-granted per child, so a restart never cascades.
  `logs/supervisor.log`, API output to `logs/api.log` (via serve.py log config).

Usage:  python scripts/supervise_api.py [--host 127.0.0.1] [--port 8080]
"""

from __future__ import annotations

import argparse
import msvcrt
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK_FILE = ROOT / "data" / "api.lock"
LOG_DIR = ROOT / "logs"
SERVE_SCRIPT = ROOT / "apps" / "api" / "src" / "arena_api" / "serve.py"

_SYS_PATHS = (
    "packages/kernel/src",
    "packages/contracts/python/src",
    "packages/worker-sdk/python/src",
    "packages/shared-tool-sdk/src",
    "services/experiment_controller/src",
    "services/model_gateway/src",
    "services/tool_broker/src",
    "services/builder/src",
    "services/telemetry/src",
    "services/evaluation/src",
    "services/recommendation/src",
    "services/artifact_exporter/src",
    "apps/api/src",
    "apps/cli/src",
)


def _log(message: str) -> None:
    line = f"[{datetime.now(timezone.utc).isoformat()}] {message}"
    print(line, flush=True)
    try:
        LOG_DIR.mkdir(exist_ok=True)
        with open(LOG_DIR / "supervisor.log", "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def _acquire_single_instance_lock():
    """Return the open lock file handle, or None when another supervisor holds it."""
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    handle = open(LOCK_FILE, "a+")
    try:
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        handle.close()
        return None
    return handle


def _child_env() -> dict[str, str]:
    env = dict(os.environ)
    extra = os.pathsep.join(str(ROOT / rel) for rel in _SYS_PATHS)
    env["PYTHONPATH"] = extra + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    return env


def _start_child(host: str, port: int) -> subprocess.Popen[bytes]:
    _log(f"starting API child: {sys.executable} {SERVE_SCRIPT} --host {host} --port {port}")
    return subprocess.Popen(
        [sys.executable, str(SERVE_SCRIPT), "--host", host, "--port", str(port)],
        cwd=str(ROOT),
        env=_child_env(),
        # Own process group so the graceful CTRL_BREAK below reaches only the child.
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
    )


def _kill_tree(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    _log(f"killing API child tree pid={process.pid}")
    # Graceful first: CTRL_BREAK → uvicorn shuts down → lifespan flush persists
    # the debounced state (a hard kill loses the last <0.5 s of writes).
    try:
        process.send_signal(signal.CTRL_BREAK_EVENT)
    except (OSError, ValueError):
        pass
    try:
        process.wait(timeout=8)
        _log("child exited gracefully")
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            capture_output=True,
            check=False,
        )
    except OSError as exc:
        _log(f"taskkill failed ({exc}); falling back to terminate()")
        process.terminate()


def _probe(url: str, timeout: float = 1.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return response.status == 200
    except (urllib.error.URLError, OSError, TimeoutError):
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Arena API supervisor")
    parser.add_argument("--host", default=os.getenv("ARENA_API_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("ARENA_API_PORT", "8080")))
    parser.add_argument("--fail-threshold", type=int, default=3)
    args = parser.parse_args()

    lock = _acquire_single_instance_lock()
    if lock is None:
        _log("another API supervisor already holds data/api.lock — exiting (single-instance rule)")
        sys.exit(2)

    health_url = f"http://{args.host}:{args.port}/healthz"
    child = _start_child(args.host, args.port)
    child_started = time.monotonic()
    consecutive_failures = 0
    ever_healthy = False  # warm-up grace: don't count pre-boot failures (API needs ~5-8 s)
    BOOT_GRACE_S = 90  # per CHILD: every restart re-grants boot time (rev-2 gate finding:
    # a supervisor-lifetime grace turned every restart into a restart loop)
    PROBE_TIMEOUT_S = 3.0  # a busy-but-alive server answering in 1-3 s is NOT a failure
    _log(f"supervising {health_url} (restart after {args.fail_threshold} failed probes)")

    try:
        while True:
            time.sleep(2)
            if _probe(health_url, timeout=PROBE_TIMEOUT_S):
                consecutive_failures = 0
                ever_healthy = True
                continue
            if not ever_healthy or (time.monotonic() - child_started) < BOOT_GRACE_S:
                continue  # still warming up (first boot or a fresh restart)
            consecutive_failures += 1
            _log(f"health probe FAILED ({consecutive_failures}/{args.fail_threshold})")
            if consecutive_failures < args.fail_threshold:
                continue
            _log("failure threshold reached — restarting API child")
            _kill_tree(child)
            child = _start_child(args.host, args.port)
            child_started = time.monotonic()
            consecutive_failures = 0
            ever_healthy = False  # re-grant boot grace for the new child
    except KeyboardInterrupt:
        _log("supervisor interrupted; shutting down API child")
    finally:
        _kill_tree(child)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        lock.close()


if __name__ == "__main__":
    main()
