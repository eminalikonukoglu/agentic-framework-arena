"""Render benchmark summaries as portable Markdown and HTML."""

from html import escape
from typing import Any

HEADERS = (
    "Task", "Framework", "Passed / attempted", "Failed", "Median ms",
    "Median tokens", "Token samples", "Token source",
)


def summary_rows(report: dict[str, Any]) -> list[tuple[object, ...]]:
    return [
        (
            row["task_id"],
            row["framework"],
            f"{row['passed']}/{row['attempted']}",
            row["failed"],
            row["median_latency_ms"],
            row["median_tokens"],
            row["token_sample_count"],
            ", ".join(row["usage_sources"]),
        )
        for row in report["summary"]
    ]


def _display(value: object) -> str:
    return "—" if value is None else str(value)


def markdown_cell(value: object) -> str:
    text = escape(" ".join(_display(value).splitlines()))
    return text.replace("|", "&#124;").replace("`", "&#96;")


def markdown_table(headers: tuple[str, ...], rows: list[tuple[object, ...]]) -> str:
    def line(values: tuple[object, ...]) -> str:
        return "| " + " | ".join(map(markdown_cell, values)) + " |"

    return "\n".join([line(headers), line(("---",) * len(headers)), *map(line, rows)])


def metadata(report: dict[str, Any]) -> list[tuple[str, object]]:
    return [
        ("Orchestration", report["execution"]),
        ("Model mode", report["model_mode"]),
        ("Model", report["model"]),
        ("Source commit", report["source_commit"]),
        ("Uncommitted source", report["source_dirty"]),
        ("Dependency lock SHA-256", report["lock_sha256"]),
        ("SDK versions", ", ".join(f"{k} {v}" for k, v in report["framework_versions"].items())),
        ("Timing scope", report["timing_scope"]),
    ]


def interpretation(report: dict[str, Any]) -> str:
    common = "Latency medians and token medians use successful runs. Sample counts are shown."
    if report["model_mode"] == "scripted_mock":
        return (
            "Real SDK orchestration with scripted mock responses. "
            f"Provider tokens are unavailable. {common}"
        )
    return f"Real SDK orchestration with live provider calls on the public tasks. {common}"


def markdown_report(report: dict[str, Any]) -> str:
    lines = [
        "# AFA native SDK pilot",
        "",
        interpretation(report),
        "",
        *[f"- **{key}** · {markdown_cell(value)}" for key, value in metadata(report)],
        "",
        markdown_table(HEADERS, summary_rows(report)),
        "",
        "The accompanying runs.json contains fixture hashes, checks, and every repetition.",
        "Reproduce from the source checkout with "
        "`uv run --project benchmarks/pilot --locked python -m benchmarks.pilot`.",
        "",
    ]
    return "\n".join(lines)


def html_report(report: dict[str, Any]) -> str:
    def cells(tag: str, values: tuple[object, ...]) -> str:
        return "".join(f"<{tag}>{escape(_display(value))}</{tag}>" for value in values)

    rows = "\n".join(f"<tr>{cells('td', row)}</tr>" for row in summary_rows(report))
    details = "".join(
        f"<dt>{key}</dt><dd>{escape(_display(value))}</dd>"
        for key, value in metadata(report)
    )
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AFA native SDK pilot report</title>
<style>
body {{ font: 1rem/1.6 system-ui, sans-serif; max-width: 68rem; margin: 3rem auto; padding: 1rem }}
dt {{ font-weight: 650 }} dd {{ margin-left: 0; overflow-wrap: anywhere }}
div {{ overflow-x: auto }} table {{ width: 100%; border-collapse: collapse; text-align: left }}
td, th {{ border-bottom: 1px solid #aaa; padding: .6rem }}
</style>
<h1>AFA native SDK pilot</h1>
<p>{escape(interpretation(report))}</p>
<dl>{details}</dl>
<div><table><thead><tr>{cells('th', HEADERS)}</tr></thead>
<tbody>{rows}</tbody></table></div>
<p><a href="runs.json">Download all runs and fixture hashes</a></p>
</html>
"""
