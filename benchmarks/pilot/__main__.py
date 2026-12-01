"""Run AFA's native SDK pilot and write a portable report bundle."""

import argparse
import json
import shutil
from pathlib import Path

from benchmarks.pilot.harness import TASK_IDS, TASKS, campaign
from benchmarks.pilot.reporting import html_report, markdown_report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--task", action="append", choices=TASK_IDS, help="Repeat to select multiple tasks."
    )
    parser.add_argument("--repetitions", type=int, default=3, choices=range(1, 21), metavar="1–20")
    parser.add_argument("--output", type=Path, default=Path("data/native-pilot"))
    parser.add_argument(
        "--live", action="store_true", help="Use the configured provider and incur model calls."
    )
    args = parser.parse_args()
    try:
        report = campaign(list(dict.fromkeys(args.task or TASK_IDS)), args.repetitions, args.live)
    except ValueError as exc:
        parser.error(str(exc))
    args.output.mkdir(parents=True, exist_ok=True)
    fixtures = args.output / "fixtures"
    fixtures.mkdir(exist_ok=True)
    for task in report["tasks"]:
        shutil.copyfile(TASKS / f"{task['id']}.json", fixtures / f"{task['id']}.json")
    shutil.copyfile(TASKS.parent / "uv.lock", args.output / "pilot.uv.lock")
    (args.output / "runs.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (args.output / "report.md").write_text(markdown_report(report), encoding="utf-8")
    (args.output / "report.html").write_text(html_report(report), encoding="utf-8")
    print(f"{len(report['runs'])} runs written to {args.output} ({report['model_mode']})")
    return 0 if all(row["passed"] for row in report["runs"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
