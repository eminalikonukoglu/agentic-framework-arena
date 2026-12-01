"""Reference binding to replace with an upstream SDK's workflow."""

from typing import Any

from benchmarks.pilot.adapters import Step


def run_example(steps: dict[str, Step]) -> dict[str, Any]:
    """Call each supplied step using a fresh state per repetition."""
    values: dict[str, Any] = {}
    for step in steps.values():
        step(values)
    return values
