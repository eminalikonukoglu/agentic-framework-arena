"""Compare Ruff findings by file, rule, and message against the checked-in baseline."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / ".github" / "ruff-baseline.json"


def findings() -> Counter[tuple[str, str, str]]:
    ruff = shutil.which("ruff")
    if ruff is None:
        raise SystemExit("Ruff is missing from PATH")  # noqa: TRY003
    result = subprocess.run(  # noqa: S603 - fixed arguments and resolved Ruff binary
        [ruff, "check", "--output-format", "json", "."],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode not in {0, 1}:
        raise SystemExit(result.stderr or f"Ruff exited with {result.returncode}")
    return Counter(
        (Path(item["filename"]).relative_to(ROOT).as_posix(), item["code"], item["message"])
        for item in json.loads(result.stdout)
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--update", action="store_true", help="Rewrite the baseline for reviewed changes."
    )
    args = parser.parse_args()
    current = findings()
    if args.update:
        rows = [[*key, count] for key, count in sorted(current.items())]
        lines = ",\n".join(f"  {json.dumps(row)}" for row in rows)
        BASELINE.write_text(f"[\n{lines}\n]\n", encoding="utf-8")
        return 0
    saved_rows = json.loads(BASELINE.read_text(encoding="utf-8"))
    saved = Counter({
        (path, code, message): count for path, code, message, count in saved_rows
    })
    regressions = current - saved
    for (path, code, message), count in sorted(regressions.items()):
        print(f"{path}: {code} {message} (+{count})")
    print(f"{sum(current.values())} Ruff findings, {sum(regressions.values())} new.")
    return int(bool(regressions))


if __name__ == "__main__":
    raise SystemExit(main())
