"""Halka C [3-06/10-08]: öksüz sidecar GC (boot-time sweep) regresyon testi."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from arena_api.experiments import ArenaState


def _seed_state(path: Path, experiment_ids: list[str]) -> None:
    experiments = {
        exp_id: {"id": exp_id, "status": "completed", "candidates": [], "events": []}
        for exp_id in experiment_ids
    }
    path.write_text(
        json.dumps({"projects": {}, "specs": {}, "experiments": experiments, "candidates": {}, "exports": {}}),
        encoding="utf-8",
    )


def test_orphan_sidecars_removed_but_live_ones_kept(tmp_path):
    state_file = tmp_path / "arena_state.json"
    _seed_state(state_file, ["exp_live"])
    events_dir = tmp_path / "events"
    cand_dir = tmp_path / "candidates"
    events_dir.mkdir()
    cand_dir.mkdir()
    (events_dir / "exp_ghost.json").write_text("{}", encoding="utf-8")
    (cand_dir / "exp_ghost.json").write_text("{}", encoding="utf-8")
    (events_dir / "exp_live.json").write_text('{"events": []}', encoding="utf-8")
    (cand_dir / "exp_live.json").write_text('{"candidates": {}}', encoding="utf-8")

    ArenaState(state_file)

    assert not (events_dir / "exp_ghost.json").exists()
    assert not (cand_dir / "exp_ghost.json").exists()
    assert (events_dir / "exp_live.json").exists()
    assert (cand_dir / "exp_live.json").exists()


def test_stale_tmp_files_swept_fresh_ones_kept(tmp_path):
    state_file = tmp_path / "arena_state.json"
    _seed_state(state_file, [])
    events_dir = tmp_path / "events"
    events_dir.mkdir()
    stale = events_dir / "exp_x.json.999.deadbeef.tmp"
    stale.write_text("{}", encoding="utf-8")
    old = time.time() - 7200
    os.utime(stale, (old, old))
    fresh = events_dir / "exp_y.json.999.cafebabe.tmp"
    fresh.write_text("{}", encoding="utf-8")

    ArenaState(state_file)

    assert not stale.exists()
    assert fresh.exists()


def test_missing_sidecar_dirs_do_not_crash_boot(tmp_path):
    state_file = tmp_path / "arena_state.json"
    _seed_state(state_file, [])
    ArenaState(state_file)  # events/ / candidates/ yok — sessiz geçmeli
