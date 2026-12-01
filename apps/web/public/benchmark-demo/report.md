# AFA native SDK pilot

Real SDK orchestration with scripted mock responses. Provider tokens are unavailable. Latency medians and token medians use successful runs. Sample counts are shown.

- **Orchestration** · native_sdk
- **Model mode** · scripted_mock
- **Model** · scripted-fixture-model
- **Source commit** · —
- **Uncommitted source** · —
- **Dependency lock SHA-256** · 44cab199d12cee17140af4d4a77e619df1bd061a3e8d90bcf1e62158beddaf1f
- **SDK versions** · langgraph 1.0.5, google-adk 1.20.0
- **Timing scope** · SDK graph or session setup and execution, after SDK imports

| Task | Framework | Passed / attempted | Failed | Median ms | Median tokens | Token samples | Token source |
| --- | --- | --- | --- | --- | --- | --- | --- |
| doc-review | langgraph | 3/3 | 0 | 29.887 | — | 0 | mock_no_provider |
| doc-review | google-adk | 3/3 | 0 | 4.656 | — | 0 | mock_no_provider |
| order-lookup | langgraph | 3/3 | 0 | 8.611 | — | 0 | mock_no_provider |
| order-lookup | google-adk | 3/3 | 0 | 4.272 | — | 0 | mock_no_provider |
| invoice-json | langgraph | 3/3 | 0 | 14.025 | — | 0 | mock_no_provider |
| invoice-json | google-adk | 3/3 | 0 | 6.412 | — | 0 | mock_no_provider |

The accompanying runs.json contains fixture hashes, checks, and every repetition.
Reproduce from the source checkout with `uv run --project benchmarks/pilot --locked python -m benchmarks.pilot`.
