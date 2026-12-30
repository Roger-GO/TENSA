"""Write the tracker of what was checked: ``design/multiengine/coverage.md``.

    TENSA_COVERAGE_OUT=<folder> pytest server/tests/published
    python scripts/coverage_report.py <folder>

It joins three things. The checks of ``server/tests/published`` say which engine was held to
which value from outside, on which system. ``design/multiengine/workflows.csv`` is kept by
hand, a line for each workflow driven from end to end: through MCP or HTTP, or by hand in the
page. The table of analyses and engines comes from the package itself, so an analysis that
nothing has checked shows as a gap and not as an absence.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "design" / "multiengine"
KEPT = FOLDER / "published-checks.jsonl"
ENGINES = ("andes", "sienna", "pandapower", "veragrid")
KINDS = {"published": "published", "independent": "another program", "closed-form": "worked by hand"}


def _checks(folder: Path | None) -> list[dict]:
    """The checks kept in the repository, those of the test files that ran now replaced."""
    kept = [json.loads(line) for line in KEPT.read_text("utf-8").splitlines()] if KEPT.exists() else []
    if folder is None:
        return kept
    fresh = [json.loads(line) for file in sorted(folder.glob("*.jsonl")) for line in file.read_text("utf-8").splitlines()]
    ran = {(row["test"].split("[")[0], row["engine"]) for row in fresh}
    # The last run of a test counts.
    last = {(r["test"], r["engine"], r["system"], r["analysis"], r["quantity"]): r for r in fresh}
    rows = [row for row in kept if (row["test"].split("[")[0], row["engine"]) not in ran] + list(last.values())
    rows.sort(key=lambda r: (r["analysis"], r["system"], r["quantity"], r["engine"]))
    KEPT.write_text("".join(json.dumps(row) + "\n" for row in rows), "utf-8", newline="\n")
    return rows


def _number(value: float) -> str:
    return f"{value:.2g}"


def main() -> int:
    sys.path.insert(0, str(ROOT / "server" / "src"))
    from tensa.engines.analyses import ANALYSES

    checks = _checks(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
    flows = list(csv.DictReader((FOLDER / "workflows.csv").open(encoding="utf-8")))
    by: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in checks:
        by[row["analysis"], row["engine"]].append(row)
    lines = [
        "# What has been checked", "",
        "Written by `scripts/coverage_report.py`; do not edit. The checks are the tests in "
        "`server/tests/published`, and the workflows are the lines of `workflows.csv`.", "",
        "## By analysis and engine", "",
        "The number of checks against a value from outside TENSA and its engines. `none` marks an "
        "engine that has the analysis and was held to no such value, `-` one that does not have it. "
        "The last two columns count the workflows driven from end to end.", "",
        "| Analysis | " + " | ".join(ENGINES) + " | By MCP or HTTP | In the page |",
        "| --- | " + " | ".join("---" for _ in ENGINES) + " | --- | --- |",
    ]
    for item in ANALYSES:
        cells = []
        for engine in ENGINES:
            if engine not in item.engines:
                cells.append("-")
                continue
            rows = by.get((item.routine, engine), [])
            failed = sum(not row["passed"] for row in rows)
            cells.append(f"{len(rows)}" + (f" ({failed} fail)" if failed else "") if rows else "none")
        for ways in (("mcp", "http"), ("page",)):
            count = sum(row["analysis"] == item.routine and row["way"] in ways for row in flows)
            cells.append(str(count) if count else "none")
        lines.append(f"| {item.label} (`{item.routine}`) | " + " | ".join(cells) + " |")
    lines += ["", "## Checks against values from outside", "",
              "| Analysis | System | Quantity | Engine | Values | Largest gap | Allowed | Kind | Source |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for row in checks:
        allowed = " or ".join(
            text for text, on in ((f"{_number(row['abs'])} {row['unit']}".strip(), row["abs"]),
                                  (f"{_number(100 * row['rel'])} %", row["rel"])) if on
        ) or "exact"
        gap = f"{_number(row['largest_gap'])} {row['unit']}".strip()
        lines.append(
            f"| `{row['analysis']}` | {row['system']} | {row['quantity']} | {row['engine']} | {row['values']} "
            f"| {gap}{'' if row['passed'] else ' **fails**'} | {allowed} | {KINDS[row['kind']]} | {row['source']} |"
        )
    lines += ["", "## Workflows driven from end to end", "",
              "| Date | Way | System | Analysis | Engines | What was done | Result |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for row in flows:
        lines.append(
            f"| {row['date']} | {row['way']} | {row['system']} | `{row['analysis']}` | {row['engines']} "
            f"| {row['done']} | {row['result']} |"
        )
    (FOLDER / "coverage.md").write_text("\n".join(lines) + "\n", "utf-8", newline="\n")
    print(f"{len(checks)} checks, {sum(not r['passed'] for r in checks)} failing, {len(flows)} workflows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
