"""Programmatic uvicorn launcher for the Arena API (Faz 2.1-A + 2.2).

Why this exists (rev-2 plan §2.1/§2.2):
- The bare `cmd /k python -m uvicorn ...` startup used the Windows Proactor event
  loop; an accept-path OSError there closes the listening socket (CPython
  asyncio/proactor_events) and the API "dies" while its process stays alive (F-02).
  This launcher pins the asyncio loop to the **Selector** event loop on Windows,
  which does not exhibit that failure mode.
- uvicorn output now goes to a rotating file (`logs/api.log`) as well as the
  console, so the traceback of any future crash is actually recorded (the report's
  "riskiest unknown").

Run via `scripts/supervise_api.py` (recommended) or directly:
    python apps/api/src/arena_api/serve.py --host 127.0.0.1 --port 8080
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]  # .../agentic_framework_arena

# Same bootstrap list run_system.bat uses; makes `python serve.py` self-sufficient.
_SRC_PATHS = (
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


def _bootstrap_syspath() -> None:
    for rel in _SRC_PATHS:
        candidate = str(ROOT / rel)
        if candidate not in sys.path:
            sys.path.insert(0, candidate)


def _log_config() -> dict[str, object]:
    log_dir = ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "default": {
                "()": "uvicorn.logging.DefaultFormatter",
                "fmt": "%(asctime)s %(levelprefix)s %(message)s",
                "datefmt": "%Y-%m-%d %H:%M:%S",
            },
            "access": {
                "()": "uvicorn.logging.AccessFormatter",
                "fmt": '%(asctime)s %(levelprefix)s %(client_addr)s - "%(request_line)s" %(status_code)s',
                "datefmt": "%Y-%m-%d %H:%M:%S",
            },
        },
        "handlers": {
            "file": {
                "class": "logging.handlers.RotatingFileHandler",
                "formatter": "default",
                "filename": str(log_dir / "api.log"),
                "maxBytes": 5_000_000,
                "backupCount": 5,
                "encoding": "utf-8",
                "delay": True,
            },
        },
        "loggers": {
            # rev-2 gate finding: stderr is a PIPE under the supervisor — a slow
            # consumer blocks the event loop for seconds on every access-log line.
            # The rotating file above is the durable record; console is noise.
            "uvicorn": {"handlers": ["file"], "level": "INFO", "propagate": False},
            "uvicorn.error": {"level": "INFO"},
            "uvicorn.access": {"handlers": ["file"], "level": "INFO", "propagate": False},
            "arena": {"handlers": ["file"], "level": "INFO", "propagate": False},
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Arena API launcher (selector loop + file logging)")
    parser.add_argument("--host", default=os.getenv("ARENA_API_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("ARENA_API_PORT", "8080")))
    args = parser.parse_args()

    _bootstrap_syspath()
    import uvicorn

    from arena_api.main import create_app

    app = create_app()
    config = uvicorn.Config(
        app,
        host=args.host,
        port=args.port,
        loop="asyncio",
        log_config=_log_config(),
        access_log=True,
    )
    server = uvicorn.Server(config)

    async def _serve() -> None:
        await server.serve()

    # Pin the Selector event loop on Windows (Faz 2.1-A, Option A).
    if sys.platform == "win32":
        try:  # Python 3.12+: clean, no deprecated policy API
            with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner_runner:
                runner_runner.run(_serve())
            return
        except (AttributeError, TypeError):  # pragma: no cover - older runtimes
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(_serve())


if __name__ == "__main__":
    main()
