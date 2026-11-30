"""Experiment state, persistence and the background orchestrator."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import statistics
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from arena_api import runner
from arena_kernel.errors import ArenaError, IllegalStateTransitionError, ResourceNotFoundError
from arena_kernel.ids import generate_id

logger = logging.getLogger("arena.api.persistence")

MAX_EVENTS = 5000
MAX_REPETITIONS = 10
DEFAULT_THRESHOLD = 0.90

ACTIVE = {"running", "paused", "cancelling"}  # F-37: cancelling is a live, recoverable state
RUNNABLE = {"built", "completed", "cancelled", "failed"}

# Sources that carry exact, non-estimated token counts (ADR-0006): provider-reported
# ledger records, directly measured values, and BPE-derived counts over the exact wire payload.
EXACT_USAGE_SOURCES = {"measured", "provider_reported", "derived"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


_WIN_PATH_RE = re.compile(r"[A-Za-z]:\\(?:[^\\:\s\"']+\\)*[^\\:\s\"']*")


def _mask_paths(text: str) -> str:
    """Strip local filesystem paths from error text before it reaches clients/logs."""
    return _WIN_PATH_RE.sub("<path>", text)


class ArenaState:
    """In-memory stores guarded by a lock and persisted to a JSON file."""

    def __init__(self, state_file: Path | None) -> None:
        self.lock = threading.RLock()
        self.state_file = state_file
        # --- debounced background persistence (Faz 1.1, rev-2 plan) ---
        # save() never touches the disk and never raises; a single sweeper task
        # (created on the event loop, where all mutations happen) serializes the
        # state under the lock and hands the payload to a worker thread for the
        # actual file I/O (unique tmp + fsync + retried os.replace).
        self._dirty = threading.Event()
        self._write_pending = False
        self._sweeper_task: asyncio.Task[None] | None = None
        self.persist_healthy = True
        self.last_persist_error: str | None = None
        self.last_persist_at: str | None = None
        self.projects: dict[str, dict[str, Any]] = {}
        self.specs: dict[str, dict[str, Any]] = {}
        self.experiments: dict[str, dict[str, Any]] = {}
        self.candidates: dict[str, dict[str, Any]] = {}
        self.exports: dict[str, dict[str, Any]] = {}
        self._pause: dict[str, threading.Event] = {}
        self._cancel: dict[str, threading.Event] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._load()

    # ------------------------------------------------------------------ persistence
    def _load(self) -> None:
        if not self.state_file or not self.state_file.exists():
            return
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError):
            return
        except ValueError:
            # F-47: a corrupt state file must NOT be silently wiped by the next save.
            # Move it aside (readable evidence), log loudly, and start empty.
            timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
            backup = self.state_file.with_name(f"arena_state.corrupt-{timestamp}.json")
            try:
                os.replace(self.state_file, backup)
                logger.error(
                    "state file is corrupt; backed up to %s and starting with an empty state",
                    backup.name,
                )
            except OSError:
                logger.error("state file is corrupt and could not be backed up; starting empty")
            return
        self.projects = data.get("projects", {})
        self.specs = data.get("specs", {})
        self.experiments = data.get("experiments", {})
        self.candidates = data.get("candidates", {})
        self.exports = data.get("exports", {})
        for exp in self.experiments.values():  # a restart interrupts running work
            if exp["status"] in ACTIVE:
                exp["status"] = "failed"
                exp["error"] = "Sunucu yeniden başlatıldığı için çalışma yarıda kesildi."
                for cid in exp["candidates"]:
                    cand = self.candidates.get(cid)
                    if cand and cand["status"] in {"queued", "running"}:
                        cand["status"] = "failed"
            elif exp.get("events"):
                # Faz 1.3: migrate legacy in-state event logs of terminal
                # experiments to their per-experiment file so the main state
                # stops growing monotonically.
                try:
                    self._offload_terminal_events(exp)
                except OSError as exc:  # never let migration break startup
                    logger.warning("event offload failed for %s: %s", exp.get("id"), exc)

    def save(self) -> None:
        """Schedule a debounced background persist. Never raises, never blocks on I/O.

        Called from async handlers (event-loop thread) → a sweeper task serializes
        state under the lock and offloads the disk write to a worker thread.
        Called from sync contexts (tests, shutdown) → synchronous hardened write.
        """
        if not self.state_file:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            self.flush_now()
            return
        self._dirty.set()
        if self._sweeper_task is None or self._sweeper_task.done():
            self._sweeper_task = loop.create_task(self._persist_sweeper())

    async def _persist_sweeper(self) -> None:
        """Single loop-side sweeper: dump (under lock, mutation-safe) then write off-loop."""
        while True:
            if not self._dirty.is_set():
                await asyncio.sleep(0.1)
                continue
            if self._write_pending:  # a payload is already queued; keep the dirty flag
                await asyncio.sleep(0.05)
                continue
            self._dirty.clear()
            with self.lock:  # dumps on the loop thread: no cross-thread dict iteration
                payload = self._serialize()
            self._write_pending = True
            try:
                await asyncio.to_thread(self._write_payload, payload)
            finally:
                self._write_pending = False

    def _serialize(self) -> str:
        return json.dumps(
            {
                "projects": self.projects,
                "specs": self.specs,
                "experiments": self.experiments,
                "candidates": self.candidates,
                "exports": self.exports,
            },
            ensure_ascii=False,
        )

    def _write_payload(self, payload: str) -> None:
        """Disk I/O for one payload: unique tmp → fsync → os.replace, 5 retries. Never raises."""
        target = self.state_file
        if target is None:
            return
        tmp = target.with_name(f"arena_state.{os.getpid()}.{uuid.uuid4().hex}.tmp")
        last_exc: OSError | None = None
        for attempt in range(5):
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                with open(tmp, "w", encoding="utf-8") as fh:
                    fh.write(payload)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(tmp, target)
                self.persist_healthy = True
                self.last_persist_error = None
                self.last_persist_at = now_iso()
                return
            except OSError as exc:
                last_exc = exc
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
                time.sleep(min(0.8, 0.05 * (2**attempt)))  # 50→800 ms backoff (thread-side)
        # All retries failed: keep the dirty flag so the sweeper retries later.
        self.persist_healthy = False
        self.last_persist_error = f"{type(last_exc).__name__}: {last_exc}"
        logger.error("state persist failed after 5 attempts: %s", self.last_persist_error)
        self._dirty.set()

    def flush_now(self) -> None:
        """Synchronous hardened persist (tests, shutdown). Never raises."""
        if not self.state_file:
            return
        with self.lock:
            payload = self._serialize()
        self._write_payload(payload)

    # ------------------------------------------------------------------ lookups
    def experiment(self, exp_id: str) -> dict[str, Any]:
        exp = self.experiments.get(exp_id)
        if not exp:
            raise ResourceNotFoundError("Experiment", exp_id)
        return exp

    def candidate(self, candidate_id: str) -> dict[str, Any]:
        cand = self.candidates.get(candidate_id)
        if not cand:
            raise ResourceNotFoundError("Candidate", candidate_id)
        return cand

    # ------------------------------------------------------------------ views
    def usage_totals(self, candidate_ids: list[str]) -> dict[str, Any]:
        """Aggregate exact token consumption over the given candidates (ledger-based, ADR-0006).

        Never estimated: values come from each candidate's recorded usage, which is
        written by the Model Gateway usage ledger. Candidates without measured usage
        (not yet run) are excluded and counted in ``candidates_pending``.
        """
        totals = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "reasoning_tokens": 0,
            "cached_prompt_tokens": 0,
            "requests": 0,
        }
        sources: set[str] = set()
        counted = 0
        pending = 0
        for cid in candidate_ids:
            usage = self.candidates.get(cid, {}).get("usage")
            if not usage:
                pending += 1
                continue
            counted += 1
            for key in ("prompt_tokens", "completion_tokens", "reasoning_tokens", "cached_prompt_tokens", "requests"):
                totals[key] += int(usage.get(key) or 0)
            sources.add(usage.get("source", "unknown"))
        totals["total_tokens"] = totals["prompt_tokens"] + totals["completion_tokens"]
        totals["candidates_counted"] = counted
        totals["candidates_pending"] = pending
        if len(sources) == 1:
            totals["source"] = next(iter(sources))
        else:
            totals["source"] = "mixed" if sources else "none"
        # "none" means no model call was made at all: a total of 0 is still exact.
        totals["exact"] = all(s in EXACT_USAGE_SOURCES or s == "none" for s in sources)
        return totals

    def candidate_view(self, cand: dict[str, Any]) -> dict[str, Any]:
        """Candidate without the (large) source code."""
        return {k: v for k, v in cand.items() if k != "code"}

    def summary(self, exp: dict[str, Any]) -> dict[str, Any]:
        cands = [self.candidates[c] for c in exp["candidates"] if c in self.candidates]
        completed = [c for c in cands if c["status"] == "completed"]
        failed = [c for c in cands if c["status"] == "failed"]
        cancelled = [c for c in cands if c["status"] == "cancelled"]
        return {
            "id": exp["id"],
            "spec_id": exp["spec_id"],
            "status": exp["status"],
            "objective": exp.get("objective", ""),
            "created_at": exp["created_at"],
            "started_at": exp.get("started_at"),
            "finished_at": exp.get("finished_at"),
            "frameworks": [c["framework_id"] for c in cands],
            "completed_count": len(completed),
            "failed_count": len(failed),
            "cancelled_count": len(cancelled),
            "finished_count": len(completed) + len(failed) + len(cancelled),
            "total_count": len(cands),
            "model_snapshot": exp["model_snapshot"],
            "usage_totals": self.usage_totals(exp["candidates"]),
        }

    def detail(self, exp: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            body = {k: v for k, v in exp.items() if k != "events"}
            body["event_count"] = len(exp.get("events", []))
            body["candidate_details"] = [
                self.candidate_view(self.candidates[c]) for c in exp["candidates"] if c in self.candidates
            ]
            body["summary"] = self.summary(exp)
            return json.loads(json.dumps(body, default=str))

    # ------------------------------------------------------------------ events
    def add_event(self, exp: dict[str, Any], framework_id: str | None, etype: str, payload: dict[str, Any]) -> None:
        with self.lock:
            events: list[dict[str, Any]] = exp.setdefault("events", [])
            seq = exp["event_seq"] = exp.get("event_seq", 0) + 1
            events.append(
                {"seq": seq, "ts": now_iso(), "framework_id": framework_id, "type": etype, "payload": payload}
            )
            if len(events) > MAX_EVENTS:
                del events[: len(events) - MAX_EVENTS]

    def events_after(self, exp: dict[str, Any], after: int, limit: int = 500) -> dict[str, Any]:
        if exp.get("events_offloaded"):
            # Terminal experiment: event log lives in its own file now.
            if self.state_file is None:
                items: list[dict[str, Any]] = []
            else:
                path = self.state_file.parent / "events" / f"{exp['id']}.json"
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    items = [e for e in data.get("events", []) if e["seq"] > after][:limit]
                except (OSError, ValueError):
                    items = []
            return {"events": json.loads(json.dumps(items, default=str)), "last_seq": exp.get("event_seq", 0)}
        with self.lock:
            items = [e for e in exp.get("events", []) if e["seq"] > after][:limit]
            return {"events": json.loads(json.dumps(items, default=str)), "last_seq": exp.get("event_seq", 0)}

    # ------------------------------------------------------------------ lifecycle
    def build(self, exp: dict[str, Any], frameworks: list[str]) -> list[str]:
        if exp["status"] not in {"created", "built"}:
            raise IllegalStateTransitionError(exp["status"], "built")
        with self.lock:
            # Idempotent rebuild (F-14): rebuilding an already-built experiment with the
            # exact same framework list keeps the existing candidate ids (and their
            # measured history) instead of silently regenerating everything.
            current = [self.candidates[c]["framework_id"] for c in exp["candidates"] if c in self.candidates]
            if exp["status"] == "built" and current == list(frameworks):
                return list(exp["candidates"])
            for cid in exp["candidates"]:
                self.candidates.pop(cid, None)
            ids: list[str] = []
            for fw in frameworks:
                cid = generate_id("can")
                self.candidates[cid] = {
                    "id": cid,
                    "experiment_id": exp["id"],
                    "framework_id": fw,
                    "status": "ready",
                    "code": runner.load_skeleton_source(fw),
                    "metrics": None,
                    "evaluation": None,
                    "usage": None,
                    "progress": {"repetitions_done": 0, "repetitions_total": exp["repetitions"]},
                    "measured": None,
                    "telemetry": {"agents": [], "links": []},
                    "event_count": 0,
                    "error": None,
                }
                ids.append(cid)
            exp["candidates"] = ids
            exp["status"] = "built"
        self.save()
        return ids

    def start(self, exp: dict[str, Any]) -> None:
        if exp["status"] not in RUNNABLE:
            raise IllegalStateTransitionError(exp["status"], "running")
        previous_status = exp["status"]
        with self.lock:
            exp.update(
                {"status": "running", "started_at": now_iso(), "finished_at": None, "error": None, "events": [], "event_seq": 0}
            )
            for cid in exp["candidates"]:
                cand = self.candidates[cid]
                cand.update(
                    {
                        "status": "queued",
                        # Snapshot the skeleton actually executed by this run: a
                        # rebuild may not have happened since the previous run, so
                        # the build-time copy can be stale.
                        "code": runner.load_skeleton_source(cand["framework_id"]),
                        "metrics": None,
                        "evaluation": None,
                        "usage": None,
                        "measured": None,
                        "error": None,
                        "telemetry": {"agents": [], "links": []},
                        "event_count": 0,
                        "progress": {"repetitions_done": 0, "repetitions_total": exp["repetitions"]},
                    }
                )
        self._pause[exp["id"]] = threading.Event()
        self._cancel[exp["id"]] = threading.Event()
        # F-04: spawn the orchestrator FIRST, persist afterwards. A persist failure
        # must never leave a "running" experiment without its orchestrator task
        # (the old order created unrecoverable zombies). save() itself never raises
        # anymore; the rollback below guards the exotic create_task failure path.
        try:
            task = asyncio.create_task(self._orchestrate(exp["id"]))
        except Exception:
            with self.lock:
                exp["status"] = previous_status
            self._pause.pop(exp["id"], None)
            self._cancel.pop(exp["id"], None)
            raise
        self._tasks[exp["id"]] = task
        task.add_done_callback(lambda t, exp_id=exp["id"]: self._on_orchestrator_done(exp_id, t))
        self.save()

    def _on_orchestrator_done(self, exp_id: str, task: asyncio.Task[None]) -> None:
        """Safety net: log and terminalize if the orchestrator task dies unexpectedly."""
        if task.cancelled():
            return
        exc = task.exception()
        if exc is None:
            return
        logger.error("orchestrator crashed for %s: %r", exp_id, exc)
        with self.lock:
            exp = self.experiments.get(exp_id)
            if exp and exp["status"] in ACTIVE:
                exp["status"] = "failed"
                exp["error"] = f"Orkestratör beklenmedik şekilde sonlandı: {type(exc).__name__}: {exc}"
                exp["finished_at"] = now_iso()
        self.save()

    def pause(self, exp: dict[str, Any]) -> None:
        with self.lock:  # check-then-act must be atomic vs. the orchestrator's final write (report 03 §1.2)
            self._heal_zombie(exp)
            self._reject_if_cancel_pending(exp, "pause")
            if exp["status"] != "running" or exp.get("finished_at"):
                raise IllegalStateTransitionError(exp["status"], "paused")
            self._pause[exp["id"]].set()
            exp["status"] = "paused"
            self.add_event(exp, None, "experiment.paused", {})
        self.save()

    def resume(self, exp: dict[str, Any]) -> None:
        with self.lock:
            self._heal_zombie(exp)
            self._reject_if_cancel_pending(exp, "resume")
            if exp["status"] != "paused" or exp.get("finished_at"):
                raise IllegalStateTransitionError(exp["status"], "running")
            self._pause[exp["id"]].clear()
            exp["status"] = "running"
            self.add_event(exp, None, "experiment.resumed", {})
        self.save()

    def cancel(self, exp: dict[str, Any]) -> None:
        with self.lock:
            self._heal_zombie(exp)
            if exp["status"] == "cancelling":
                return  # idempotent: a pending cancel stays pending (no duplicate event)
            if exp["status"] not in ACTIVE or exp.get("finished_at"):
                raise IllegalStateTransitionError(exp["status"], "cancelled")
            self._cancel[exp["id"]].set()
            self._pause[exp["id"]].clear()
            # F-37: surface the pending-cancel window instead of silently staying "running".
            exp["status"] = "cancelling"
            self.add_event(exp, None, "experiment.cancel_requested", {})
            self.add_event(exp, None, "experiment.cancelling", {})
        self.save()

    def _reject_if_cancel_pending(self, exp: dict[str, Any], action: str) -> None:
        """F-08/F-37: a pending cancel wins over pause/resume — refuse them explicitly."""
        ev = self._cancel.get(exp["id"])
        if ev is not None and ev.is_set():
            raise ArenaError(
                code="CANCEL_PENDING",
                message=f"İptal talebi beklemede; '{action}' yapılamaz. Deney kısa sürede terminal duruma geçecek.",
                retryable=False,
                details={"experiment_id": exp["id"], "requested_action": action},
            )

    def _heal_zombie(self, exp: dict[str, Any]) -> None:
        """Repair unrecoverable states before any transition is evaluated.

        1. finished_at set while status is still active (the legacy race).
        2. status active but no orchestrator task alive (F-04 zombie: save crashed
           between the status write and task creation, or the task died). Without
           this, cancel was the only verb that healed the first kind and *nothing*
           healed the second — the experiment was stuck forever.
        """
        if exp.get("finished_at") and exp["status"] in ACTIVE:
            exp["status"] = "failed" if exp.get("error") else "completed"
            return
        if exp["status"] in ACTIVE:
            task = self._tasks.get(exp["id"])
            if task is None or task.done():
                exp["status"] = "failed"
                exp["error"] = exp.get("error") or "Orkestratör görevi bulunamadı; deney kurtarılamaz durumdaydı."
                exp["finished_at"] = now_iso()

    # ------------------------------------------------------------------ orchestrator
    async def _orchestrate(self, exp_id: str) -> None:
        exp = self.experiments[exp_id]
        cancel = self._cancel[exp_id]
        pause = self._pause[exp_id]
        try:
            fixture = runner.fixture_state()
            exp["fixture"] = fixture
            if not fixture["integrity_verified"]:
                raise RuntimeError("Benchmark fixture bütünlük doğrulaması başarısız (sha256 uyuşmuyor).")
            self.add_event(exp, None, "experiment.started", {"frameworks": len(exp["candidates"])})
            for cid in list(exp["candidates"]):
                if cancel.is_set():
                    break
                await self._run_candidate(exp, self.candidates[cid], fixture, cancel, pause)
            with self.lock:
                runner.normalize_scores([self.candidates[c] for c in exp["candidates"]])
                if cancel.is_set():
                    for cid in exp["candidates"]:
                        cand = self.candidates[cid]
                        if cand["status"] in {"queued", "running"}:
                            cand["status"] = "cancelled"
                    exp["status"] = "cancelled"
                else:
                    exp["status"] = "completed"
                exp["finished_at"] = now_iso()
            self.add_event(exp, None, f"experiment.{exp['status']}", {})
        except Exception as exc:
            with self.lock:
                exp["status"] = "failed"
                exp["error"] = _mask_paths(f"{type(exc).__name__}: {exc}")
                exp["finished_at"] = now_iso()
                for cid in exp["candidates"]:
                    cand = self.candidates[cid]
                    if cand["status"] in {"queued", "running"}:
                        cand["status"] = "failed"
            self.add_event(exp, None, "experiment.failed", {"error": exp["error"]})
        finally:
            with self.lock:
                # Faz 1.3: terminal experiments drop their (bounded) event log into a
                # dedicated file so the main state file stops growing monotonically.
                try:
                    self._offload_terminal_events(exp)
                except OSError as exc:
                    logger.warning("event offload failed for %s: %s", exp_id, exc)
            self.save()

    def _offload_terminal_events(self, exp: dict[str, Any]) -> None:
        """Move a terminal experiment's event log to data/events/{exp_id}.json (once)."""
        if not self.state_file or exp.get("events_offloaded") or not exp.get("events"):
            return
        events_dir = self.state_file.parent / "events"
        events_dir.mkdir(parents=True, exist_ok=True)
        path = events_dir / f"{exp['id']}.json"
        if not path.exists():
            payload = {"experiment_id": exp["id"], "last_seq": exp.get("event_seq", 0), "events": exp["events"]}
            tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(payload, ensure_ascii=False))
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
        exp["events_offloaded"] = True
        exp["events"] = []

    async def _run_candidate(
        self,
        exp: dict[str, Any],
        cand: dict[str, Any],
        fixture: dict[str, Any],
        cancel: threading.Event,
        pause: threading.Event,
    ) -> None:
        fw = cand["framework_id"]
        with self.lock:
            cand["status"] = "running"
        self.add_event(exp, fw, "run.started", {})
        reps: list[dict[str, Any]] = []
        all_events: list[dict[str, Any]] = []
        usage_totals = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "reasoning_tokens": 0,
            "cached_prompt_tokens": 0,
            "requests": 0,
        }
        usage_source: str | None = None

        def on_event(record: dict[str, Any]) -> None:
            self.add_event(exp, fw, record["type"], record["payload"])

        for repetition in range(1, exp["repetitions"] + 1):
            while pause.is_set() and not cancel.is_set():
                await asyncio.sleep(0.1)
            if cancel.is_set():
                break
            result = await asyncio.to_thread(
                runner.run_worker, fw, exp["id"], cand["id"], repetition, on_event, cancel
            )
            if result["error"] == "cancelled":
                break
            ok = result["error"] is None
            score = (
                runner.score_output(result["output"], fixture["labeled_conflicts"], exp["threshold"])
                if ok
                else runner.score_output(None, fixture["labeled_conflicts"], exp["threshold"])
            )
            # Exact usage for this repetition, recorded by the Model Gateway ledger (ADR-0006).
            ledger_usage = result["usage"]
            tokens = ledger_usage["total_tokens"]
            usage_totals["prompt_tokens"] += ledger_usage["prompt_tokens"]
            usage_totals["completion_tokens"] += ledger_usage["completion_tokens"]
            usage_totals["reasoning_tokens"] += ledger_usage.get("reasoning_tokens") or 0
            usage_totals["cached_prompt_tokens"] += ledger_usage.get("cached_prompt_tokens") or 0
            usage_totals["requests"] += ledger_usage["requests_count"]
            usage_source = ledger_usage["usage_source"] if ledger_usage["requests_count"] else "none"
            reps.append({"ok": ok, "score": score, "tokens": tokens, "duration_ms": result["duration_ms"], "error": result["error"]})
            if repetition == 1:
                all_events = result["events"]
            with self.lock:
                cand["progress"]["repetitions_done"] = repetition
                cand["event_count"] += len(result["events"])
            await asyncio.sleep(0)

        with self.lock:
            if not reps:
                cand["status"] = "cancelled"
                return
            n = len(reps)
            successes = sum(1 for r in reps if r["ok"])
            last = reps[-1]["score"]
            durations = [r["duration_ms"] for r in reps]
            # F-21: the wall-clock duration that feeds the speed score is the MEDIAN of
            # the repetitions, not the mean — a single scheduler hiccup no longer
            # dominates the field-relative speed score and flip-flops the winner.
            median_duration = statistics.median(durations)
            cand["measured"] = {
                "repetitions": n,
                "successes": successes,
                "avg_f1": sum(r["score"]["conflict_f1"] for r in reps) / n,
                "avg_duration_ms": sum(durations) / n,
                "median_duration_ms": median_duration,
                "avg_tokens": sum(r["tokens"] for r in reps) / n,
            }
            cand["evaluation"] = {
                "schema_pass": all(r["score"]["schema_pass"] for r in reps),
                "conflict_f1": round(cand["measured"]["avg_f1"], 4),
                "precision": round(sum(r["score"]["precision"] for r in reps) / n, 4),
                "recall": round(sum(r["score"]["recall"] for r in reps) / n, 4),
                "predicted_conflicts": last["predicted_conflicts"],
                "labeled_conflicts": last["labeled_conflicts"],
                "eligible": all(r["score"]["eligible"] for r in reps),
                "criteria": last["criteria"],
                "threshold": exp["threshold"],
            }
            cand["usage"] = {
                # exact totals across all repetitions, straight from the gateway ledger (ADR-0006)
                "total_tokens": usage_totals["prompt_tokens"] + usage_totals["completion_tokens"],
                "prompt_tokens": usage_totals["prompt_tokens"],
                "completion_tokens": usage_totals["completion_tokens"],
                "reasoning_tokens": usage_totals["reasoning_tokens"],
                "cached_prompt_tokens": usage_totals["cached_prompt_tokens"],
                "requests": usage_totals["requests"],
                "source": usage_source or "unknown",
                "exact": (usage_source or "unknown") in EXACT_USAGE_SOURCES or usage_source == "none",
                "note": (
                    "İşçi hiç model çağrısı yapmadı; LLM token tüketimi kesin olarak 0."
                    if (usage_source or "") == "none"
                    else "Token değerleri Model Gateway usage ledger'ındaki fiziksel istek kayıtlarından gelir (ADR-0006); tahmin içermez."
                ),
            }
            cand["duration_ms"] = round(cand["measured"]["median_duration_ms"], 3)
            cand["telemetry"] = runner.build_telemetry(all_events)
            cand["error"] = next((r["error"] for r in reps if r["error"]), None)
            cand["status"] = "completed" if successes else "failed"
            runner.normalize_scores([self.candidates[c] for c in exp["candidates"]])
        self.add_event(
            exp,
            fw,
            "run.finished",
            {"status": cand["status"], "f1": cand["evaluation"]["conflict_f1"], "eligible": cand["evaluation"]["eligible"]},
        )
        self.save()
