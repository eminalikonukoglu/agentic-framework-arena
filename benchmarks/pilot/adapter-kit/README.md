# AFA native SDK adapter kit

An adapter binds named AFA workflow steps to an upstream SDK. It receives callables
for model decisions, a local tool, and the answer. It returns the final workflow
state for scoring. The pilot owns provider credentials, fixtures, checks, ordering
and metric provenance.

1. Copy [example_adapter.py](example_adapter.py) to a module under
   `benchmarks/pilot`. Replace its reference binding with the SDK's graph,
   workflow or session primitives.
2. Add a pinned upstream package to the pilot `pyproject.toml` and run
   `uv lock --project benchmarks/pilot`. Leave the application lock untouched.
3. Add the SDK id and distribution name to `PACKAGES` in `adapters.py`, register
   the runner there, and include the id in `FRAMEWORKS` in `harness.py`. Supply
   an import in `preload_sdks()`.
4. Start each repetition with empty state. Invoke each named step exactly once
   in the declared order. Keep live credentials and network calls inside the
   AFA model gateway. Let a failing step propagate to the benchmark runner.
5. Verify all public fixtures and report invariants. Update the test's expected
   framework count and registration assertions when adding an SDK.

```bash
uv run --project benchmarks/pilot --python 3.12 --locked python -m unittest benchmarks.pilot.test_pilot
uv run --project benchmarks/pilot --python 3.12 --locked python -m benchmarks.pilot --repetitions 2
```

Also run the main project's WorkerProtocol conformance suite with its normal
workspace environment. See the root README for the complete workspace test setup.

```bash
uv run --locked python -m pytest tests/contract/worker_conformance
```
