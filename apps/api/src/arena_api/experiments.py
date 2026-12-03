"""Experiment state, persistence and the background orchestrator."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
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
TERMINAL = {"completed", "failed", "cancelled"}

# Sources that carry exact, non-estimated token counts (ADR-0006): provider-reported
# ledger records and BPE-derived counts over the exact wire payload. The mock's
# approximate counters are deliberately excluded — "mock" must never read as exact.
EXACT_USAGE_SOURCES = {"provider_reported", "derived"}

_USAGE_SOURCE_NOTES = {
    "provider_reported": "Token değerleri sağlayıcının kendi raporundan gelir (ADR-0006); tahmin içermez.",
    "derived": "Token değerleri BPE tokenlaştırıcıyla türetilmiştir (sağlayıcı raporu yok); yaklaşık sayım.",
    # Dürüstlük denetimi düzeltmesi: mock koşusunun token'ı yaklaşık sayımdır —
    # eski metin ("tahmin içermez") mock kaynak için yalancı kesinlik taşır.
    "mock": (
        "Mock model koşusu: token değerleri BPE tokenlaştırıcıyla YAKLAŞIK sayılmıştır"
        " — kesin faturalandırma ölçümü değildir."
    ),
    "estimated": "Token değerleri chars/4 sezgiseliyle TAHMİN edilmiştir — kesin ölçüm değildir.",
}


def _usage_note(source: str) -> str:
    """Kullanım kaynağına göre dürüst token notu (denetim kapanışı)."""
    if source == "none":
        return "İşçi hiç model çağrısı yapmadı; LLM token tüketimi kesin olarak 0."
    if source == "mixed":
        return (
            "Tekrarlar farklı kullanım kaynak tipi içerdiği için kaynak 'mixed' olarak raporlanır;"
            " değerler Model Gateway usage ledger'ındaki fiziksel istek kayıtlarından gelir (ADR-0006)."
        )
    return _USAGE_SOURCE_NOTES.get(
        source,
        "Token değerleri Model Gateway usage ledger'ındaki fiziksel istek kayıtlarından gelir (ADR-0006).",
    )


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


_WIN_PATH_RE = re.compile(r"[A-Za-z]:\\(?:[^\\:\s\"']+\\)*[^\\:\s\"']*")
# REV-3 D6: POSIX mutlak yolları da kapa. Baştaki '/' için kötde-olumsuzluk URL'leri
# ("https://...", "a/b" oranı) ve çift eğik çizgiyi dışarıda tutar; en az iki segment
# şartını altta arama (lookahead) sağlar.
_POSIX_PATH_RE = re.compile(r"(?<![\w/:])/(?=[\w.\-]+/[\w.\-]+)[\w.\-]+(?:/[\w.\-]+)*")


def _mask_paths(text: str) -> str:
    """Strip local filesystem paths (Windows + POSIX, REV-3 D6) from error text."""
    masked = _WIN_PATH_RE.sub("<path>", text)
    return _POSIX_PATH_RE.sub("<path>", masked)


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
        # Görev testleri için yüklenen veri belgeleri (F-feature): metadata
        # state'te, içerik diskte data/uploads/<id>/ altında yaşar.
        self.uploads: dict[str, dict[str, Any]] = {}
        # rev-2 gate finding: terminal candidates live in per-experiment sidecar
        # files; hydrated blobs are cached here (immutable after terminal → never
        # invalidated except by a re-run in start()). NOT part of _serialize.
        self._cand_cache: dict[str, dict[str, dict[str, Any]]] = {}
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
        self.uploads = data.get("uploads", {})
        migrated = False
        for exp in self.experiments.values():  # a restart interrupts running work
            # Ajan zenginleştirmesi bayrağı süreç-yaşam döngüsündedir; restart
            # sonrası yapışık kalırsa deney sonsuza kadar "busy" olur.
            exp.pop("refining", None)
            if exp["status"] in ACTIVE:
                exp["status"] = "failed"
                exp["error"] = "Sunucu yeniden başlatıldığı için çalışma yarıda kesildi."
                for cid in exp["candidates"]:
                    cand = self.candidates.get(cid)
                    if cand and cand["status"] in {"queued", "running"}:
                        cand["status"] = "failed"
                migrated = self._finalize_terminal_offload(exp) or migrated
            elif exp["status"] in TERMINAL:
                # Faz 1.3 + rev-2 gate finding: migrate legacy in-state event logs
                # AND candidate records of terminal experiments to their
                # per-experiment files so the main state file stops growing with
                # completed runs (a 15 MB dump froze the loop for ~300 ms per save).
                migrated = self._finalize_terminal_offload(exp) or migrated
        if migrated:
            self.save()  # sync (pre-serve): persist the slimmed state immediately
        self._sweep_orphan_sidecars()

    def _sweep_orphan_sidecars(self) -> None:
        """[3-06/10-08] Öksüz sidecar GC (boot-time, best-effort).

        Terminal offload her deneye iki sidecar yazar (events/, candidates/);
        deney state'ten silindiğinde dosyaları kalıyordu — 3.079 dosya/58 MB
        birikimi sınırsızdı. Burada yalnız KARŞILIĞI OLMAYAN dosyalar silinir
        (meşru offload'lara dokunulmaz); 1 saatten yeni .tmp kalıntıları da
        temizlenir (devam eden bir yazının sırtına basmamak için yaş eşiği var).
        """
        if self.state_file is None:
            return
        removed = 0
        for subdir in ("events", "candidates"):
            directory = self.state_file.parent / subdir
            if not directory.is_dir():
                continue
            for path in directory.iterdir():
                try:
                    if path.suffix == ".tmp":
                        if time.time() - path.stat().st_mtime > 3600:
                            path.unlink(missing_ok=True)
                            removed += 1
                        continue
                    if path.suffix != ".json" or path.stem in self.experiments:
                        continue
                    path.unlink(missing_ok=True)
                    removed += 1
                except OSError:
                    continue  # kilitlemiş dosya/kota: sessizce geç, koşuyu etkileme
        if removed:
            logger.info("öksüz sidecar temizliği: %d dosya silindi (%s)", removed, self.state_file.parent)

    def save(self) -> None:
        """Schedule a debounced background persist. Never raises, never blocks on I/O.

        Called from async handlers (event-loop thread) → a sweeper task serializes
        state OFF the loop thread (retry-safe) and offloads the disk write to a
        worker thread. Called from sync contexts (tests, shutdown) → synchronous
        hardened write.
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
        """Coalescing persister: nothing heavy ever runs on the loop thread.

        rev-2/3 (gate finding): the state file grew past 7 MB under sustained load
        and a loop-thread json.dumps of that size starved the event loop (health
        probes timed out, p95 latency ~1.5 s). Serialization now happens in the
        worker thread with a bounded retry against concurrent mutations; the loop
        only flips dirty/busy flags. Writes stay off-loop as before.
        """
        min_interval = 0.5  # coalesce storms: at most ~2 dumps/second
        last_dump = 0.0
        last_cost = 0.0
        while True:
            if not self._dirty.is_set() or self._write_pending:
                await asyncio.sleep(0.05)
                continue
            # Adaptive: on a slow disk (corporate EDR scans every replaced file),
            # back off so total disk share stays bounded (rev-2 gate finding).
            wait = max(0.5, min(5.0, 2.0 * last_cost)) - (time.monotonic() - last_dump)
            if wait > 0:
                await asyncio.sleep(wait)
            self._dirty.clear()
            self._write_pending = True
            started = time.monotonic()
            try:
                payload = await asyncio.to_thread(self._serialize_threadsafe)
                await asyncio.to_thread(self._write_payload, payload)
            except Exception as exc:  # pragma: no cover — the persister must never die
                logger.error("background persist failed; will retry: %r", exc)
                self._dirty.set()  # lost this cycle → retry on the next tick
            finally:
                self._write_pending = False
            took = time.monotonic() - started
            last_cost = took
            if took > 0.5:
                logger.warning("slow background persist: %.0f ms (state size drivers: experiments=%d candidates=%d)",
                               took * 1000, len(self.experiments), len(self.candidates))
            last_dump = time.monotonic()

    def _serialize_threadsafe(self) -> str:
        """Serialize off-loop. Concurrent mutations may resize dicts mid-walk →
        RuntimeError → bounded retry. A torn-but-valid snapshot is acceptable
        (atomic replace + the next save supersedes it). Last resort: exact dump
        under the lock."""
        for attempt in range(4):
            try:
                return self._serialize()
            except RuntimeError:
                if attempt == 3:
                    with self.lock:
                        return self._serialize()
                time.sleep(0.02 * (attempt + 1))
        raise AssertionError("unreachable")  # pragma: no cover

    def _serialize(self) -> str:
        return json.dumps(
            {
                "projects": self.projects,
                "specs": self.specs,
                "experiments": self.experiments,
                "candidates": self.candidates,
                "exports": self.exports,
                "uploads": self.uploads,
            },
            ensure_ascii=False,
            separators=(",", ":"),  # rev-2 gate finding: ~11% smaller dump, cheaper GIL hold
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
        # REV-3 D6: kalıcılık hata metni istemciye (/readyz, /v1/system/status)
        # yansıdığı için yerel yollar maskelenir.
        self.last_persist_error = _mask_paths(f"{type(last_exc).__name__}: {last_exc}")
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
        if cand:
            return cand
        # Terminal-offloaded experiment: locate the owner and hydrate from the
        # sidecar file (cached; immutable after terminal).
        for exp in self.experiments.values():
            if candidate_id in exp.get("candidates", []):
                return self.candidates_of(exp)[candidate_id]
        raise ResourceNotFoundError("Candidate", candidate_id)

    def _load_cand_file(self, exp_id: str) -> dict[str, dict[str, Any]]:
        if self.state_file is None:
            return {}
        path = self.state_file.parent / "candidates" / f"{exp_id}.json"
        try:
            return json.loads(path.read_text(encoding="utf-8")).get("candidates", {})
        except (OSError, ValueError):
            return {}

    def candidates_of(self, exp: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """cid → candidate map for one experiment.

        Active experiments live in ``state.candidates``; terminal experiments keep
        their records in an offloaded sidecar file (Faz 1.3 sibling of the event
        offload) that is hydrated on first access and cached — the file is
        immutable once terminal, so the cache never goes stale (start() clears it
        on a re-run).
        """
        ids = exp.get("candidates", [])
        live = {cid: self.candidates[cid] for cid in ids if cid in self.candidates}
        if exp.get("candidates_offloaded"):
            blob = self._cand_cache.get(exp["id"])
            if blob is None:
                blob = self._load_cand_file(exp["id"])
                self._cand_cache[exp["id"]] = blob
            for cid, cand in blob.items():
                live.setdefault(cid, cand)  # live records win if both exist
        return live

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

    def usage_totals_for(self, exp: dict[str, Any]) -> dict[str, Any]:
        """Per-experiment usage totals, offload-aware.

        Terminal experiments use the stats snapshot frozen at finalize (no file
        I/O); legacy terminal records without a snapshot get one backfilled from
        their hydrated sidecar file once.
        """
        if exp.get("candidates_offloaded"):
            self._ensure_terminal_snapshots(exp)
            snap = exp.get("usage_totals_snapshot")
            if snap is not None:
                return dict(snap)
        return self.usage_totals(list(exp.get("candidates", [])))

    def global_usage_totals(self) -> dict[str, Any]:
        """System-wide token usage: snapshots for terminal experiments, live
        aggregation for active ones. Replaces summing ``state.candidates`` raw,
        which under-counts once terminal candidates are offloaded."""
        numeric = (
            "prompt_tokens",
            "completion_tokens",
            "reasoning_tokens",
            "cached_prompt_tokens",
            "requests",
            "candidates_counted",
            "candidates_pending",
        )
        totals: dict[str, Any] = {k: 0 for k in numeric}
        totals["total_tokens"] = 0
        sources: set[str] = set()
        exact_all = True
        for exp in self.experiments.values():
            sub = self.usage_totals_for(exp)
            for k in numeric:
                totals[k] += int(sub.get(k) or 0)
            totals["total_tokens"] += int(sub.get("total_tokens") or 0)
            sources.add(sub.get("source", "none"))
            if not sub.get("exact", True):
                exact_all = False
        totals["source"] = next(iter(sources)) if len(sources) == 1 else ("mixed" if sources else "none")
        totals["exact"] = exact_all
        return totals

    def _ensure_terminal_snapshots(self, exp: dict[str, Any]) -> None:
        """Backfill the terminal stats snapshot for legacy offloaded experiments.

        No-op when the snapshot already exists (the normal path freezes it in
        memory right before the sidecar write). A backfill schedules one save so
        the snapshot lands in the main state file.
        """
        if not exp.get("candidates_offloaded"):
            return
        if "usage_totals_snapshot" in exp and "terminal_counts" in exp and "terminal_frameworks" in exp:
            return
        cands = list(self.candidates_of(exp).values())
        exp["usage_totals_snapshot"] = self.usage_totals(list(self.candidates_of(exp)))
        exp["terminal_frameworks"] = [c["framework_id"] for c in cands]
        exp["terminal_counts"] = {
            "completed": sum(1 for c in cands if c["status"] == "completed"),
            "failed": sum(1 for c in cands if c["status"] == "failed"),
            "cancelled": sum(1 for c in cands if c["status"] == "cancelled"),
        }
        exp["terminal_total"] = len(cands)
        self.save()

    def candidate_view(self, cand: dict[str, Any]) -> dict[str, Any]:
        """Candidate without the (large) source code."""
        return {k: v for k, v in cand.items() if k != "code"}

    def summary(self, exp: dict[str, Any]) -> dict[str, Any]:
        if exp.get("candidates_offloaded"):
            # Terminal + offloaded: answer purely from the frozen snapshot — the
            # experiments LIST renders this for every experiment on every poll,
            # so it must never touch sidecar files (gate finding: unbounded I/O).
            self._ensure_terminal_snapshots(exp)  # legacy backfill; no-op when present
            counts = exp.get("terminal_counts", {})
            completed = counts.get("completed", 0)
            failed = counts.get("failed", 0)
            cancelled = counts.get("cancelled", 0)
            frameworks = exp.get("terminal_frameworks", [])
            total = exp.get("terminal_total", len(exp.get("candidates", [])))
            usage = dict(exp.get("usage_totals_snapshot") or {})
        else:
            cands = [self.candidates[c] for c in exp["candidates"] if c in self.candidates]
            completed = sum(1 for c in cands if c["status"] == "completed")
            failed = sum(1 for c in cands if c["status"] == "failed")
            cancelled = sum(1 for c in cands if c["status"] == "cancelled")
            frameworks = [c["framework_id"] for c in cands]
            total = len(cands)
            usage = self.usage_totals(list(exp["candidates"]))
        return {
            "id": exp["id"],
            "spec_id": exp["spec_id"],
            "status": exp["status"],
            "objective": exp.get("objective", ""),
            "created_at": exp["created_at"],
            "started_at": exp.get("started_at"),
            "finished_at": exp.get("finished_at"),
            "frameworks": frameworks,
            "completed_count": completed,
            "failed_count": failed,
            "cancelled_count": cancelled,
            "finished_count": completed + failed + cancelled,
            "total_count": total,
            "model_snapshot": exp["model_snapshot"],
            "usage_totals": usage,
        }

    def detail(self, exp: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            body = {k: v for k, v in exp.items() if k != "events"}
            body["event_count"] = len(exp.get("events", []))
            cands_map = self.candidates_of(exp)
            body["candidate_details"] = [self.candidate_view(cands_map[c]) for c in exp["candidates"] if c in cands_map]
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
            return {
                "events": json.loads(json.dumps(items, default=str)),
                "last_seq": exp.get("event_seq", 0),
                # [3-02] İmleç sözleşmesi: okuyucu yalnız DÖNDÜRÜLEN son olaya ilerler;
                # limit kesmesinde başa (last_seq) zıplamak aradaki olayları kalıcı kaybettirirdi.
                "next_seq": items[-1]["seq"] if items else after,
            }
        with self.lock:
            items = [e for e in exp.get("events", []) if e["seq"] > after][:limit]
            return {
                "events": json.loads(json.dumps(items, default=str)),
                "last_seq": exp.get("event_seq", 0),
                "next_seq": items[-1]["seq"] if items else after,
            }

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
                    # Ajan zenginleştirmesi build uç noktasında yapılır; bu alan
                    # kodun kökenini dürüstçe raporlar (reference-skeleton |
                    # agent-refined | agent-refined-failed:<neden>).
                    "code_source": "reference-skeleton",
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
            # Re-run of a terminal experiment that had its records offloaded:
            # hydrate the candidates back into live state and drop the stale
            # sidecar files — this run supersedes them, and the next finalize
            # must write fresh ones (flag-presence would make the offload a
            # no-op and resurrect the old run's data).
            if exp.get("candidates_offloaded"):
                for cid, cand in self.candidates_of(exp).items():
                    self.candidates[cid] = cand
                exp.pop("candidates_offloaded", None)
                exp.pop("usage_totals_snapshot", None)
                exp.pop("terminal_frameworks", None)
                exp.pop("terminal_counts", None)
                exp.pop("terminal_total", None)
                self._cand_cache.pop(exp["id"], None)
                if self.state_file is not None:
                    sidecar = self.state_file.parent / "candidates" / f"{exp['id']}.json"
                    try:
                        sidecar.unlink(missing_ok=True)
                    except OSError as exc:  # stale file → offload skips the write; log loudly
                        logger.warning("stale candidate sidecar could not be removed for %s: %s", exp["id"], exc)
            if exp.get("events_offloaded"):
                exp.pop("events_offloaded", None)
                if self.state_file is not None:
                    sidecar = self.state_file.parent / "events" / f"{exp['id']}.json"
                    try:
                        sidecar.unlink(missing_ok=True)
                    except OSError as exc:
                        logger.warning("stale event sidecar could not be removed for %s: %s", exp["id"], exc)
            exp.update(
                {"status": "running", "started_at": now_iso(), "finished_at": None, "error": None, "events": [], "event_seq": 0}
            )
            for cid in exp["candidates"]:
                cand = self.candidates[cid]
                # Snapshot the skeleton actually executed by this run: a
                # rebuild may not have happened since the previous run, so
                # the build-time copy can be stale. EXCEPTION: agent-refined
                # code (code_source="agent-refined") is the deliberate build
                # artifact — re-running must execute the refined pipeline, not
                # silently resurrect the reference skeleton.
                refreshed_code = (
                    cand["code"]
                    if cand.get("code_source") == "agent-refined" and cand.get("code")
                    else runner.load_skeleton_source(cand["framework_id"])
                )
                cand.update(
                    {
                        "status": "queued",
                        "code": refreshed_code,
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
                # REV-3 D6: hata metni istemciye yansıyabilir → yollar maskelenir.
                exp["error"] = _mask_paths(f"Orkestratör beklenmedik şekilde sonlandı: {type(exc).__name__}: {exc}")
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
                # Healed-to-terminal: apply the same offload housekeeping as a
                # normal finalize (previously events were left in state here too).
                self._finalize_terminal_offload(exp)

    # ------------------------------------------------------------------ orchestrator
    async def _orchestrate(self, exp_id: str) -> None:
        exp = self.experiments[exp_id]
        cancel = self._cancel[exp_id]
        pause = self._pause[exp_id]
        try:
            staged_dir = self._stage_input_files(exp)
            if staged_dir is not None:
                # Özel yükleme yolu: girdi kullanıcının belgelerinden üretilir;
                # etiket yalnız beyan edildiyse vardır (yoksa dürüst etiketsiz mod).
                fixture = runner.custom_fixture_state(staged_dir, exp.get("expected_conflicts"))
            else:
                # Stok senaryo seçimi: deneyin senaryo alanı (varsayılan doc-review);
                # her senaryo kendi public+held-out çiftiyle gelir.
                fixture = runner.fixture_state(exp.get("scenario") or runner.DEFAULT_SCENARIO)
            exp["fixture"] = fixture
            if not fixture["integrity_verified"]:
                raise RuntimeError("Benchmark fixture bütünlük doğrulaması başarısız (sha256 uyuşmuyor).")
            self.add_event(exp, None, "experiment.started", {"frameworks": len(exp["candidates"])})
            # F-feature: 5 slotlu yuvarlanan zamanlayıcı. İlk 5 aday birlikte
            # başlar; biten her aday slotunu anında kuyruktaki sonraki adaya
            # devreder (10 framework ≈ 2 dalga, ama kesin tur beklemesi yok).
            await self._dispatch_candidates(exp, fixture, cancel, pause)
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
            # Faz 1.3 + rev-2 gate finding: terminal experiments drop their event
            # log AND candidate records into dedicated sidecar files; the fsync'd
            # writes happen off the lock and off the loop thread.
            await self._afinalize_terminal_offload(exp)
            self.save()

    async def _dispatch_candidates(
        self,
        exp: dict[str, Any],
        fixture: dict[str, Any],
        cancel: threading.Event,
        pause: threading.Event,
    ) -> None:
        """F-feature + ADR-012: aday koşumlarını seçilen zamanlayıcıyla dağıtır.

        Varsayılan (``semaphore``) davranış DEĞİŞMEZ; ``ARENA_EXPERIMENT_SCHEDULER``
        =``queue`` aday koşumlarını gerçek JobQueue üzerinden dağıtır
        (``ARENA_DATABASE_URL`` varsa kalıcı PostgreSQL kuyruğu, yoksa süreç-içi
        InMemory kuyruk — geri dönüş ``run.queue_fallback`` olayıyla dürüstçe
        raporlanır, sessiz değildir).
        """
        scheduler = (os.environ.get("ARENA_EXPERIMENT_SCHEDULER") or "semaphore").strip().lower()
        if scheduler == "queue":
            await self._orchestrate_via_queue(exp, fixture, cancel, pause)
            return
        # 5 slotlu yuvarlanan zamanlayıcı: ilk 5 aday birlikte başlar; biten her
        # aday slotunu anında kuyruktaki sonraki adaya devreder (10 framework
        # ≈ 2 dalga, ama kesin tur beklemesi yok).
        concurrency = max(1, min(10, int(exp.get("concurrency") or 5)))
        semaphore = asyncio.Semaphore(concurrency)

        async def _slotted(cid: str) -> None:
            async with semaphore:
                if cancel.is_set():
                    return
                await self._run_candidate(exp, self.candidates[cid], fixture, cancel, pause)

        results = await asyncio.gather(
            *(_slotted(cid) for cid in list(exp["candidates"])),
            return_exceptions=True,
        )
        for cid, outcome in zip(list(exp["candidates"]), results):
            if isinstance(outcome, BaseException) and not isinstance(
                outcome, asyncio.CancelledError
            ):
                self._on_candidate_error(exp, cid, outcome)

    def _on_candidate_error(self, exp: dict[str, Any], cid: str, exc: BaseException) -> None:
        """Tek adayın beklenmeyen hatası deneyi düşürmez; aday başarısız işaretlenir
        ve kayıt olaya yazılır (kalan adaylar çalışmayı sürdürür)."""
        with self.lock:
            cand = self.candidates.get(cid)
            if cand is not None and cand["status"] in {"queued", "running"}:
                cand["status"] = "failed"
                cand["error"] = _mask_paths(f"{type(exc).__name__}: {exc}")
        self.add_event(exp, cand["framework_id"] if cand else None, "run.scheduler_error", {
            "error": _mask_paths(f"{type(exc).__name__}: {exc}"),
        })

    def _make_experiment_queue(self, exp: dict[str, Any]) -> tuple[Any, int]:
        """Kuyruk modu kurulumu: kalıcı PG kuyruğu ya da dürüst InMemory geri dönüşü.

        ``(kuyruk, lease_saniyesi)`` döndürür; arka plan seçimi
        ``run.scheduler_mode`` olayıyla raporlanır.
        """
        from arena_controller.domain.jobs import InMemoryJobQueue, postgres_queue_from_env

        queue = postgres_queue_from_env()
        backend = "postgres-persistent"
        if queue is None:
            env_url = os.environ.get("ARENA_DATABASE_URL", "") or os.environ.get("DATABASE_URL", "")
            if env_url.strip():
                # URL vardı ama kuyruk kurulamadı — sessiz geri dönüş DÜRÜST DEĞİL:
                # nedeni run.queue_fallback olayıyla raporlanır.
                self.add_event(exp, None, "run.queue_fallback", {
                    "reason": (
                        "ARENA_DATABASE_URL/DATABASE_URL veriliydi ancak kuyruk"
                        " motoru kurulamadı; süreç-içi InMemory kuyrukla devam"
                    ),
                })
            queue = InMemoryJobQueue()
            backend = "in-memory"
        self.add_event(
            exp,
            None,
            "run.scheduler_mode",
            {"backend": backend, "jobs": len(exp["candidates"])},
        )
        lease_seconds = max(30, int(os.environ.get("ARENA_QUEUE_LEASE_SECONDS", "60") or "60"))
        return queue, lease_seconds

    async def _orchestrate_via_queue(
        self,
        exp: dict[str, Any],
        fixture: dict[str, Any],
        cancel: threading.Event,
        pause: threading.Event,
    ) -> None:
        """ADR-012 kapanışı: aday koşumlarını GERÇEK JobQueue üzerinden dağıtır.

        Davranış sözleşmesi (semaphore yoluyla aynı anlambilim, kuyruk mekaniğiyle):
        - ``ARENA_DATABASE_URL`` erişilebilirse kalıcı PostgreSQL kuyruğu
          (``FOR UPDATE SKIP LOCKED``), değilse süreç-içi InMemory kuyruk —
          seçim ``run.scheduler_mode`` olayıyla dürüstçe raporlanır.
        - Her aday tek atımlık bir iştir (``max_attempts=1``): beklenmeyen hata
          işi FAILED yapar, sessiz yeniden koşum OLMAZ (deneyci tekrarı
          repetitions ile denetlenir).
        - Worker'lar koşum sırasında lease heartbeat'ler (kiralanma süresi uzar;
          uzun koşumda ikinci worker çalması engellenir).
        - İptal: bekleyen işler ``cancel_queued`` ile CANCELLED edilir.
        """
        cids = list(exp["candidates"])
        if not cids:
            return
        queue, lease_seconds = self._make_experiment_queue(exp)
        for cid in cids:
            await queue.enqueue(
                "run_candidate",
                exp["id"],
                {"candidate_id": cid},
                max_attempts=1,  # tek atımlık: beklenmeyen hatada sessiz retry YOK
            )
        heartbeat_every = max(5, lease_seconds // 3)
        total = len(cids)
        done = {"count": 0}  # tek olay döngüsünde artar; kilit gerektirmez
        worker_count = max(1, min(10, int(exp.get("concurrency") or 5)))
        workers = [
            asyncio.create_task(
                self._queue_worker_loop(
                    exp,
                    fixture,
                    cancel,
                    pause,
                    queue,
                    f"{exp['id'][:8]}-{uuid.uuid4().hex[:6]}-{idx}",
                    lease_seconds,
                    heartbeat_every,
                    total,
                    done,
                )
            )
            for idx in range(worker_count)
        ]
        try:
            await asyncio.gather(*workers, return_exceptions=True)
        finally:
            if cancel.is_set():
                with contextlib.suppress(Exception):  # temizlik best-effort
                    await queue.cancel_queued(exp["id"])

    async def _queue_worker_loop(
        self,
        exp: dict[str, Any],
        fixture: dict[str, Any],
        cancel: threading.Event,
        pause: threading.Event,
        queue: Any,
        worker_id: str,
        lease_seconds: int,
        heartbeat_every: int,
        total: int,
        done: dict[str, int],
    ) -> None:
        """Tek kuyruk worker'ı: iş kirala → koş → tamamla; iş bitince çık."""
        while not cancel.is_set():
            job = await queue.lease_next(worker_id, lease_seconds=lease_seconds)
            if job is None:
                if done["count"] >= total:
                    return
                await asyncio.sleep(0.05)
                continue
            cid = str((job.payload or {}).get("candidate_id", ""))
            if done["count"] >= total:
                # Tüm adaylar bitti ama bayat bir iş geri kazanıldı: tüket.
                await queue.complete(job.id, worker_id)
                return
            cand = self.candidates.get(cid)
            if cand is None or cand["status"] not in {"queued", "running"}:
                # Bayat lease geri kazanıldı (nadiren): aday zaten terminal —
                # sessizce tüketilir, ikinci koşum yapılmaz.
                await queue.complete(job.id, worker_id)
                done["count"] += 1
                continue
            await self._run_queued_candidate(
                exp, fixture, cancel, pause, queue, job, worker_id, lease_seconds, heartbeat_every
            )
            done["count"] += 1

    async def _run_queued_candidate(
        self,
        exp: dict[str, Any],
        fixture: dict[str, Any],
        cancel: threading.Event,
        pause: threading.Event,
        queue: Any,
        job: Any,
        worker_id: str,
        lease_seconds: int,
        heartbeat_every: int,
    ) -> None:
        """Kiralanmış kuyruk işini koşturur: heartbeat + fail/complete işaretlemesi."""
        cid = str((job.payload or {}).get("candidate_id", ""))
        hb = asyncio.create_task(
            self._heartbeat_loop(queue, job.id, worker_id, lease_seconds, heartbeat_every)
        )
        try:
            await self._run_candidate(exp, self.candidates[cid], fixture, cancel, pause)
        except asyncio.CancelledError:
            await queue.complete(job.id, worker_id)
            raise
        except BaseException as exc:  # noqa: BLE001 — kuyruk işaretlemesi önce
            await queue.fail(job.id, worker_id, f"{type(exc).__name__}: {exc}")
            self._on_candidate_error(exp, cid, exc)
        else:
            await queue.complete(job.id, worker_id)
        finally:
            hb.cancel()

    @staticmethod
    async def _heartbeat_loop(
        queue: Any, job_id: str, worker_id: str, lease_seconds: int, heartbeat_every: int
    ) -> None:
        """Lease heartbeat'i: koşum sürerken kirayı periyodik uzatır."""
        while True:
            await asyncio.sleep(heartbeat_every)
            await queue.heartbeat(job_id, worker_id, extend_seconds=lease_seconds)

    def _data_dir(self) -> Path:
        return self.state_file.parent if self.state_file else Path("data")

    def upload_root(self) -> Path:
        """Yüklenen görev verisinin diskteki deposu: ``<data>/uploads``."""
        return self._data_dir() / "uploads"

    def _stage_input_files(self, exp: dict[str, Any]) -> Path | None:
        """Deneyin yüklediği belgeleri ``data/experiments/<id>/input/*.txt`` altına kopyalar.

        Iskeletler ``spec.input_ref``'in bulunduğu dizindeki kardeş ``*.txt``
        dosyalarını okur; bu yüzden .md/.json/.csv yüklemeler .txt ikizine
        normalize edilir (içerik değişmez, uzantı uyumlulaşır). Deney kaydındaki
        yükleme anlık görüntüsü (id+sha256) diskteki depoyla doğrulanır.
        """
        uploads = exp.get("uploads") or []
        if not uploads:
            return None
        input_dir = self._data_dir() / "experiments" / exp["id"] / "input"
        input_dir.mkdir(parents=True, exist_ok=True)
        staged = 0
        for record in uploads:
            # Anlık görüntü (id+sha256) kanıt demetidir; disk yolu TAM kayıttan
            # çözülür (görüntüde taşınmaz). Dosya içeriğinin sha256'sı anlık
            # görüntüdekiyle doğrulanır — depo sonradan değiştirilmişse koşum
            # açık bir hatayla durur, sessizce bayat veriyle çalışmaz.
            stored = record.get("stored_path") or (self.uploads.get(record["id"]) or {}).get("stored_path")
            if not stored:
                raise RuntimeError(f"Yükleme kaydında disk yolu bulunamadı: {record['id']}")
            source = Path(stored)
            if not source.is_absolute():
                source = self.upload_root() / source
            text_bytes = source.read_bytes()
            expected_hash = record.get("sha256")
            if expected_hash and hashlib.sha256(text_bytes).hexdigest() != expected_hash:
                raise RuntimeError(
                    f"Yüklenen belge bütünlüğü bozulmuş (sha256 uyuşmuyor): {record['filename']}"
                )
            text = text_bytes.decode("utf-8")
            stem = Path(record["filename"]).stem or "document"
            target = input_dir / f"{stem}.txt"
            target.write_text(text, encoding="utf-8", newline="\n")
            staged += 1
        if staged == 0:
            raise RuntimeError("Yüklenen görev verisi staging aşamasında hiç belge üretmedi.")
        return input_dir

    def upload_path(self, record: dict[str, Any]) -> Path:
        """Yükleme kaydının diskteki mutlak yolunu döndürür (merkezi çözümleme).

        Göreli yollar her zaman ``upload_root()``'a bağlıdır — depo kökü
        (testlerde monkeypatch edilebilen) tek doğruluk kaynağıdır.
        """
        path = Path(record["stored_path"])
        return path if path.is_absolute() else self.upload_root() / path

    # ---------------------------------------------------------------- terminal offload
    # rev-2 gate finding: the main state file grew to 15 MB (~87% candidate records
    # incl. generated source) and every save re-encoded it while holding the GIL,
    # stalling the loop for hundreds of ms under load. Terminal experiments now
    # drop their event log (Faz 1.3) AND candidate records into per-experiment
    # sidecar files; reads hydrate lazily via candidates_of().
    #
    # The write sequence is prepare → write → complete: the (possibly slow, fsync'd)
    # file I/O happens OUTSIDE the state lock, and the in-memory pop + flags only
    # happen AFTER a successful write — a failed write loses nothing (records stay
    # in live state) and the next terminal touch retries idempotently.

    def _prepare_terminal_offload(self, exp: dict[str, Any]) -> dict[str, Any]:
        """Snapshot list-view facts and copy the terminal payloads. NO file I/O —
        safe to call under the state lock. Returns the jobs for _write_offload_files."""
        exp_id = exp["id"]
        prep: dict[str, Any] = {"exp_id": exp_id, "events_payload": None, "candidates_payload": None}
        self._snapshot_terminal_stats(exp)
        if self.state_file is None:
            return prep
        events_dir = self.state_file.parent / "events"
        if exp.get("events") and not (events_dir / f"{exp_id}.json").exists():
            prep["events_payload"] = {
                "experiment_id": exp_id,
                "last_seq": exp.get("event_seq", 0),
                "events": list(exp["events"]),  # shallow copy: terminal events are frozen
            }
        cand_dir = self.state_file.parent / "candidates"
        if exp.get("candidates") and not exp.get("candidates_offloaded"):
            blob = {cid: dict(self.candidates[cid]) for cid in exp["candidates"] if cid in self.candidates}
            if blob:
                prep["candidates_payload"] = {"experiment_id": exp_id, "candidates": blob}
        return prep

    @staticmethod
    def _write_offload_files(prep: dict[str, Any], state_file: Path) -> None:
        """Sidecar writes: unique tmp → fsync → os.replace, one file per payload.
        Raises OSError; callers decide whether that aborts the offload (it must:
        flags are only set after a successful write)."""
        for subdir, key in (("events", "events_payload"), ("candidates", "candidates_payload")):
            payload = prep.get(key)
            if payload is None:
                continue
            target_dir = state_file.parent / subdir
            target_dir.mkdir(parents=True, exist_ok=True)
            path = target_dir / f"{prep['exp_id']}.json"
            if path.exists():  # already written by an earlier attempt: same frozen content
                continue
            tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(payload, ensure_ascii=False))
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)

    def _complete_terminal_offload(self, exp: dict[str, Any], prep: dict[str, Any]) -> None:
        """Apply the in-memory effects after a SUCCESSFUL sidecar write:
        drop the offloaded records from live state and set the flags. Idempotent."""
        if prep.get("events_payload") is not None or exp.get("events_offloaded"):
            exp["events_offloaded"] = True
            exp["events"] = []
        if prep.get("candidates_payload") is not None and not exp.get("candidates_offloaded"):
            for cid in prep["candidates_payload"]["candidates"]:
                self.candidates.pop(cid, None)
            exp["candidates_offloaded"] = True

    async def _afinalize_terminal_offload(self, exp: dict[str, Any]) -> None:
        """Async finalize for the orchestrator: sidecar fsyncs off the lock, off the loop."""
        if exp["status"] not in TERMINAL:
            return
        # C2 kapanışı: ARENA_DATABASE_URL verildiyse terminal deney kalıcı
        # arşive yansıtılır — adaylar hâlâ bellekte (offload'dan ÖNCE), böylece
        # sorgulanabilir kopya eksiksizdir. Arşiv hatası koşuyu ASLA etkilemez.
        snapshot = self._archive_snapshot(exp)
        if snapshot is not None:
            await asyncio.to_thread(self._mirror_archive, snapshot)
        with self.lock:
            prep = self._prepare_terminal_offload(exp)
        self.save()
        if prep["events_payload"] is None and prep["candidates_payload"] is None:
            return
        try:
            started = time.monotonic()
            await asyncio.to_thread(self._write_offload_files, prep, self.state_file)
            took = time.monotonic() - started
            if took > 0.5:
                logger.warning("slow terminal offload for %s: %.0f ms", exp.get("id"), took * 1000)
        except OSError as exc:
            # Nothing is lost: the records remain in live state; a later terminal
            # touch (or restart migration) retries the write.
            logger.warning("sidecar write failed for %s: %s", exp.get("id"), exc)
            return
        with self.lock:
            self._complete_terminal_offload(exp, prep)
            self.save()
    def _snapshot_terminal_stats(self, exp: dict[str, Any]) -> bool:
        """Freeze the list-view facts that would otherwise need the offloaded
        candidates (usage totals, per-status counts, framework list).

        Must run while the candidates are still in memory, i.e. during the
        prepare phase. Guarded so a repeated call never overwrites a real
        snapshot with an empty one (candidates are gone after the offload).
        Returns True when new snapshot keys were written.
        """
        if exp.get("candidates_offloaded") or exp.get("usage_totals_snapshot") is not None:
            return False
        ids = exp.get("candidates", [])
        cands = [self.candidates[c] for c in ids if c in self.candidates]
        exp["usage_totals_snapshot"] = self.usage_totals(ids)
        exp["terminal_frameworks"] = [c["framework_id"] for c in cands]
        exp["terminal_counts"] = {
            "completed": sum(1 for c in cands if c["status"] == "completed"),
            "failed": sum(1 for c in cands if c["status"] == "failed"),
            "cancelled": sum(1 for c in cands if c["status"] == "cancelled"),
        }
        exp["terminal_total"] = len(cands)
        return True

    def _archive_snapshot(self, exp: dict[str, Any]) -> dict[str, Any] | None:
        """Arşiv aynası için terminal anlık görüntüsü (kilit altında, adaylar dahil)."""
        with self.lock:
            if exp["status"] not in TERMINAL:
                return None
            return {
                "id": exp["id"],
                "project_id": exp.get("project_id") or "default",
                "spec_id": exp.get("spec_id") or f"spec_{exp['id']}",
                "spec_hash": exp.get("spec_hash") or "",
                "objective": exp.get("objective", ""),
                "model_snapshot": exp.get("model_snapshot") or "",
                "status": exp["status"],
                "started_at": exp.get("started_at"),
                "completed_at": exp.get("finished_at"),
                "candidates": [
                    {
                        "id": cid,
                        "framework_id": self.candidates[cid]["framework_id"],
                        "status": self.candidates[cid]["status"],
                        "metrics": self.candidates[cid].get("metrics"),
                        "evaluation": self.candidates[cid].get("evaluation"),
                        "usage": self.candidates[cid].get("usage"),
                    }
                    for cid in exp["candidates"]
                    if cid in self.candidates
                ],
            }

    def _mirror_archive(self, snapshot: dict[str, Any]) -> bool:
        """Arşiv aynası (thread'de çalışır); sqlalchemy yalnız ihtiyaç anında import edilir."""
        try:
            from arena_api.db.archive import mirror_experiment

            return mirror_experiment(snapshot, snapshot["candidates"])
        except Exception as exc:  # noqa: BLE001 — arşiv asla koşuyu etkilemez
            logger.warning("db archive unavailable for %s: %s", snapshot.get("id"), exc)
            return False

    def _finalize_terminal_offload(self, exp: dict[str, Any]) -> bool:
        """SYNC terminal housekeeping for the zombie heal and the startup migration
        (both rare/synchronous paths). Never raises; returns True when any
        in-memory structure changed (the startup migration uses this to decide
        whether a flush is needed). The orchestrator uses the async variant, which
        keeps the fsync'd writes off the state lock."""
        if exp["status"] not in TERMINAL:
            return False
        # C2 kapanışı: senkron yol (zombie heal / startup migrasyonu) da arşive yansıtır.
        snapshot = self._archive_snapshot(exp)
        if snapshot is not None:
            self._mirror_archive(snapshot)
        with self.lock:
            prep = self._prepare_terminal_offload(exp)
        changed = prep["events_payload"] is not None or prep["candidates_payload"] is not None
        if changed and self.state_file is not None:
            try:
                self._write_offload_files(prep, self.state_file)
            except OSError as exc:
                logger.warning("sidecar write failed for %s: %s", exp.get("id"), exc)
                return False
            with self.lock:
                self._complete_terminal_offload(exp, prep)
        else:
            # Nothing to write: still apply flags for already-offloaded content
            # (idempotent no-op when everything is settled).
            with self.lock:
                self._complete_terminal_offload(exp, prep)
        return changed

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
        # REV-3 D2: kullanım kaynağı son tekrardan EZİLMEZ; tüm tekrarların
        # kaynakları birleştirilir (tümü 0 çağrı → "none", karışık → "mixed",
        # aksi tek kaynak). Model çağrısı yapmayan tekrar kaynağa katkı vermez.
        usage_sources: set[str] = set()
        # A1: tekrar bazlı maliyet kapsamı sayaçları (aşağıda toplamaya girer).
        cost_reps_with_requests = 0
        cost_reps_priced = 0
        cost_sum = 0.0
        # D5: experiment kaydına create_experiment'te yerleştirilen kabul kuralı.
        acceptance_rule = exp.get("acceptance_rule") or None
        # A3 kapanışı: sampleCount artık GERÇEKTEN uygulanıyor — held-out örnek
        # seçimi burada bir kez planlanır ve her tekrar aynı planla skorlanır.
        sample_plan = runner.plan_sample_selection(fixture, acceptance_rule)

        def on_event(record: dict[str, Any]) -> None:
            self.add_event(exp, fw, record["type"], record["payload"])

        for repetition in range(1, exp["repetitions"] + 1):
            while pause.is_set() and not cancel.is_set():
                await asyncio.sleep(0.1)
            if cancel.is_set():
                break
            result = await asyncio.to_thread(
                runner.run_worker,
                fw,
                exp["id"],
                cand["id"],
                repetition,
                on_event,
                cancel,
                # Özel yükleme yolu: girdi deneyin staged belgelerinden gelir.
                fixture,
                # Ajan zenginleştirmesi yapıldıysa ÇALIŞAN kod da zenginleştirilmiş
                # metindir; referans iskelet durumunda diskten yüklenir (davranış aynı).
                cand["code"] if cand.get("code_source") == "agent-refined" else None,
            )
            if result["error"] == "cancelled":
                break
            ok = result["error"] is None
            plan_labels = sample_plan["labels"]
            primary_label = plan_labels[0] if plan_labels else None
            score = (
                runner.score_output(
                    result["output"],
                    primary_label,
                    exp["threshold"],
                    acceptance_rule,
                    labeled_aspects=sample_plan["aspects"] or None,
                    extra_labels=plan_labels[1:] or None,
                )
                if ok
                else runner.score_output(
                    None,
                    primary_label,
                    exp["threshold"],
                    acceptance_rule,
                    labeled_aspects=sample_plan["aspects"] or None,
                    extra_labels=plan_labels[1:] or None,
                )
            )
            rep_error = result["error"]
            # D5-a: zorunlu başarısızlık terimlerinden herhangi biri çıktıda göründüyse
            # bu tekrar FAIL sayılır; mesajda yalnız İSABET EDEN terim(ler) gösterilir.
            if ok and score.get("mandatory_failure_hit"):
                ok = False
                rep_error = (
                    "Kabul kuralı ihlali: mandatoryFailure terimi çıktıda bulundu"
                    f" ({', '.join(score.get('mandatory_failure_terms_hit') or [score.get('mandatory_failure_term', '')])})."
                )
            # Exact usage for this repetition, recorded by the Model Gateway ledger (ADR-0006).
            ledger_usage = result["usage"]
            tokens = ledger_usage["total_tokens"]
            usage_totals["prompt_tokens"] += ledger_usage["prompt_tokens"]
            usage_totals["completion_tokens"] += ledger_usage["completion_tokens"]
            usage_totals["reasoning_tokens"] += ledger_usage.get("reasoning_tokens") or 0
            usage_totals["cached_prompt_tokens"] += ledger_usage.get("cached_prompt_tokens") or 0
            usage_totals["requests"] += ledger_usage["requests_count"]
            if ledger_usage["requests_count"]:
                usage_sources.add(ledger_usage["usage_source"])
                # A1 kapanışı: maliyet kapsamı tekrar bazında izlenir — kısmi
                # kapsam varsa toplam maliyet YOK denir (uydurma toplam yok).
                cost_reps_with_requests += 1
                rep_cost = ledger_usage.get("cost_usd_estimate")
                if rep_cost is not None:
                    cost_reps_priced += 1
                    cost_sum += float(rep_cost)
            reps.append({
                "repetition": repetition,
                "ok": ok,
                "score": score,
                "tokens": tokens,
                "duration_ms": result["duration_ms"],
                "error": rep_error,
                "usage_source": ledger_usage["usage_source"] if ledger_usage["requests_count"] else "none",
                "requests": ledger_usage["requests_count"],
                # B kapanışı: yürütme modu (sdk | reference) tekrar kaydına işlenir.
                "execution_mode": result.get("execution_mode", "reference"),
            })
            if repetition == 1:
                all_events = result["events"]
                first_execution_mode = result.get("execution_mode", "reference")
                first_sdk_info = result.get("sdk")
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
            # Etiketsiz koşumda (özel yükleme + beyan edilmemiş etiket) F1 None
            # döner; ortalama da dürüstçe None kalır — sıfırla doldurulmaz.
            f1_values = [r["score"].get("conflict_f1") for r in reps]
            avg_f1 = sum(f1_values) / n if all(v is not None for v in f1_values) else None
            precision_values = [r["score"].get("precision") for r in reps]
            recall_values = [r["score"].get("recall") for r in reps]
            precision_mean = (
                sum(precision_values) / n if all(v is not None for v in precision_values) else None
            )
            recall_mean = sum(recall_values) / n if all(v is not None for v in recall_values) else None
            cand["measured"] = {
                "repetitions": n,
                "successes": successes,
                "avg_f1": avg_f1,
                "avg_duration_ms": sum(durations) / n,
                "median_duration_ms": median_duration,
                "avg_tokens": sum(r["tokens"] for r in reps) / n,
                "successful_median_duration_ms": statistics.median(
                    r["duration_ms"] for r in reps if r["ok"]
                ) if successes else None,
                "runs": [
                    {
                        "repetition": r["repetition"],
                        "execution_ok": r["ok"],
                        "acceptance_passed": r["ok"] and r["score"]["eligible"],
                        "duration_ms": round(r["duration_ms"], 3),
                        "tokens": r["tokens"] if r["requests"] else None,
                        "usage_source": r["usage_source"],
                    }
                    for r in reps
                ],
            }
            cand["evaluation"] = {
                "label_mode": last.get("label_mode"),
                # A2 kapanışı: eşleştirme modu dürüstçe raporlanır — "aspect"
                # gerçek eşleşme, "count-proxy" yalnız sayaç kıyasıdır.
                "match_mode": last.get("match_mode"),
                "sample_scores": last.get("sample_scores"),
                "aspect_match": last.get("aspect_match"),
                # A3 kapanışı: sampleCount seçiminin özeti (etiket listesi + not).
                "sample_selection": {
                    "requested": sample_plan["requested"],
                    "available": sample_plan["available"],
                    "used": sample_plan["used"],
                    "labeled_samples": sample_plan["labels"],
                    "note": sample_plan["note"],
                },
                "schema_pass": all(r["score"]["schema_pass"] for r in reps),
                "conflict_f1": round(avg_f1, 4) if avg_f1 is not None else None,
                "precision": round(precision_mean, 4) if precision_mean is not None else None,
                "recall": round(recall_mean, 4) if recall_mean is not None else None,
                "predicted_conflicts": last["predicted_conflicts"],
                "labeled_conflicts": last["labeled_conflicts"],
                "eligible": all(r["score"]["eligible"] for r in reps),
                "criteria": last["criteria"],
                # Gece döngüsü geliştirmesi: hard-gate izi üst düzeyde de taşınır;
                # UI "zorunlu başarısızlık tetiklendi" bilgisini criteria'yı
                # taramadan doğrudan görür (herhangi bir tekrarda isabet = True).
                "mandatory_failure_hit": any(
                    bool(r["score"].get("mandatory_failure_hit")) for r in reps
                ),
                "threshold": exp["threshold"],
            }
            # REV-3 D2: tekrarlar arası kaynak birleştirme.
            merged_source = (
                "none"
                if not usage_sources
                else next(iter(sorted(usage_sources))) if len(usage_sources) == 1
                else "mixed"
            )
            cand["usage"] = {
                # exact totals across all repetitions, straight from the gateway ledger (ADR-0006)
                "total_tokens": usage_totals["prompt_tokens"] + usage_totals["completion_tokens"],
                "prompt_tokens": usage_totals["prompt_tokens"],
                "completion_tokens": usage_totals["completion_tokens"],
                "reasoning_tokens": usage_totals["reasoning_tokens"],
                "cached_prompt_tokens": usage_totals["cached_prompt_tokens"],
                "requests": usage_totals["requests"],
                "source": merged_source,
                "exact": not usage_sources or all(s in EXACT_USAGE_SOURCES for s in usage_sources),
                "note": _usage_note(merged_source),
                # A1 kapanışı: katalog USD tahmini. Mock/estimated kaynakta ve
                # kısmi kapsamda None — sahte toplam üretilmez.
                "cost_usd_estimate": (
                    round(cost_sum, 6)
                    if usage_totals["requests"] > 0 and cost_reps_priced == cost_reps_with_requests
                    else None
                ),
                "cost_source": (
                    None
                    if usage_totals["requests"] == 0
                    else (
                        "catalog_estimate"
                        if cost_reps_priced == cost_reps_with_requests
                        else ("unavailable" if cost_reps_priced == 0 else "partial_coverage")
                    )
                ),
                "currency": "USD" if (usage_totals["requests"] > 0 and cost_reps_priced == cost_reps_with_requests) else None,
            }
            cand["duration_ms"] = round(cand["measured"]["median_duration_ms"], 3)
            # B kapanışı: adayın yürütme modu + SDK ayrıntısı (dürüst etiket).
            cand["execution_mode"] = first_execution_mode
            if first_sdk_info:
                cand["sdk"] = first_sdk_info
            cand["telemetry"] = runner.build_telemetry(all_events)
            # REV-3 D6: aday hata metni istemciye yansıyabilir → yollar maskelenir.
            cand["error"] = _mask_paths(next((r["error"] for r in reps if r["error"]), None) or "") or None
            cand["status"] = "completed" if successes else "failed"
            runner.normalize_scores([self.candidates[c] for c in exp["candidates"]])
        self.add_event(
            exp,
            fw,
            "run.finished",
            {"status": cand["status"], "f1": cand["evaluation"]["conflict_f1"], "eligible": cand["evaluation"]["eligible"]},
        )
        self.save()
