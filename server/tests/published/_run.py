"""What ``Bench.run`` leaves out of an answer: the notes, and an engine that did not run."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import tensa
from tests._engines import need
from tests.published._bench import Bench

EXAMPLES = Path(tensa.__file__).parent / "examples" / "cases"


def andes_case(name: str) -> Path:
    """A file of the cases ANDES ships."""
    spec = importlib.util.find_spec("andes")
    assert spec is not None and spec.origin is not None
    return Path(spec.origin).parent / "cases" / name


def outcomes(bench: Bench, analysis: str, engines: list[str] | None = None, **request: Any) -> dict[str, Any]:
    """One outcome for each engine: whether it ran, its tables, its notes or its problem."""
    engines = bench.engines(analysis) if engines is None else engines
    need(*engines)
    answer = bench.request("POST", "analyses", {"routine": analysis, "engines": engines, **request})
    return {row["engine"]: row for row in answer["outcomes"]}


def column(rows: list[dict[str, Any]], name: str, key: str = "key") -> dict[str, Any]:
    """One column of a table by the key of its row."""
    return {row[key]: row[name] for row in rows}
