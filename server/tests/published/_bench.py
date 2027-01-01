"""Runs an analysis on several engines through the HTTP API and holds each to a value.

The value comes from outside TENSA and its engines: a book, a paper, the results a benchmark
library publishes (``published``), a formula worked out in the test (``closed-form``), or a
program that shares no code with the engine under test (``independent``). ``source`` says
which one, well enough for a reader to find it.

One server and one session run all the checks of a pytest run, so that each engine starts
once. With ``TENSA_COVERAGE_OUT`` set to a folder every check is also written there, one JSON
object a line, which ``scripts/coverage_report.py`` turns into the tracker.
"""

from __future__ import annotations

import json
import math
import os
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal

import pytest
from fastapi.testclient import TestClient

from tensa.api.app import make_app
from tests._engines import need

CASES = Path(__file__).parent / "cases"
Kind = Literal["published", "closed-form", "independent"]


class Bench:
    """A session with a case open, and the checks made on it."""

    def __init__(self, client: TestClient, workspace: Path) -> None:
        self.client = client
        self.workspace = workspace
        self.system = ""
        self.session = ""
        self._new_session()

    @classmethod
    @contextmanager
    def started(cls, workspace: Path) -> Iterator[Bench]:
        workspace.mkdir(mode=0o700, parents=True)
        app = make_app(
            workspace=workspace,
            bind_host="127.0.0.1",
            bind_port=8000,
            extra_allowed_hosts=frozenset({"testserver"}),
            extra_allowed_origins=frozenset({"http://testserver"}),
            # A test can work for minutes on its own, or in a session of one engine.
            idle_timeout_seconds=6 * 3600.0,
        )
        with TestClient(app) as client:
            bench = cls(client, workspace)
            try:
                yield bench
            finally:
                client.delete(f"/api/sessions/{bench.session}")

    def _new_session(self) -> None:
        self.session = str(self.request("POST", "/sessions")["session_id"])

    def request(self, method: str, path: str, body: Any = None, *, status: int | None = None) -> Any:
        """One call of the API; ``path`` starts at ``/sessions`` or is relative to the session."""
        url = path if path.startswith("/") else f"/sessions/{self.session}/{path}"
        answer = self.client.request(method, f"/api{url}", json=body)
        if status is None:
            assert answer.status_code < 400, f"{method} {url}: {answer.status_code} {answer.text[:2000]}"
        else:
            assert answer.status_code == status, f"{method} {url}: {answer.text[:2000]}"
        return answer.json() if answer.content else None

    def open(self, system: str, *files: Path | str) -> None:
        """Open a case: its file and the files that go with it, by path or by name in ``cases``."""
        names = []
        for file in files:
            path = Path(file) if Path(file).is_absolute() else CASES / file
            (self.workspace / path.name).write_bytes(path.read_bytes())
            names.append(path.name)
        self.request("POST", "case", {"primary_path": names[0], "addfiles": names[1:] or None})
        self.system = system

    def blank(self, system: str) -> None:
        """Start a system with nothing in it, to be built through ``request``."""
        self.request("POST", "blank", {"replace": True})
        self.system = system

    def engines(self, analysis: str) -> list[str]:
        """The engines that have the analysis and can start here. The case has to be ready for it.

        With none of them installed there is nothing to hold to a value, and the test skips."""
        rows = self.request("GET", "analyses")["analyses"]
        entry = next(row for row in rows if row["routine"] == analysis)
        assert entry["ready"], f"{self.system} is not ready for {analysis}: {entry['missing']}"
        found = [row["engine"] for row in entry["engines"] if row["available"]]
        if not found:
            reasons = "; ".join(str(row["reason"]) for row in entry["engines"])
            pytest.skip(f"no engine that has {analysis} can start here: {reasons}")
        return found

    def run(
        self, analysis: str, engines: Sequence[str] | None = None, **request: Any
    ) -> dict[str, dict[str, Any]]:
        """Run on the engines together (left out, on every one that has the analysis and can
        start): each one's tables. One that did not answer fails, and one that is named and not
        installed skips the test."""
        engines = self.engines(analysis) if engines is None else engines
        need(*engines)
        answer = self.request("POST", "analyses", {"routine": analysis, "engines": list(engines), **request})
        problems = {
            row["engine"]: (row["problem"], row["notes"]) for row in answer["outcomes"] if not row["ran"]
        }
        assert not problems, f"{analysis} on {self.system}: {problems}"
        return {row["engine"]: row["document"]["tables"] for row in answer["outcomes"]}

    def check(
        self,
        analysis: str,
        engine: str,
        quantity: str,
        got: float | Mapping[Any, float] | Sequence[float],
        expected: float | Mapping[Any, float] | Sequence[float],
        *,
        source: str,
        kind: Kind = "published",
        unit: str = "",
        abs: float = 0.0,  # noqa: A002 - the word pytest.approx uses
        rel: float = 0.0,
    ) -> None:
        """Hold what an engine found to a value from outside, within ``abs`` or ``rel``.

        A tolerance is what the source leaves open (its rounding, a model that differs in a way
        it names), and is not widened until the engine passes.
        """
        pairs = _pairs(got, expected)
        gap = max((_gap(value, want) for _, value, want in pairs), default=math.inf)
        bad = [
            f"{key}: {value!r}, expected {want!r}" if key is not None else f"{value!r}, expected {want!r}"
            for key, value, want in pairs
            if not _gap(value, want) <= max(abs, rel * math.fabs(want))
        ]
        _record(
            {
                "analysis": analysis, "engine": engine, "system": self.system, "quantity": quantity,
                "unit": unit, "values": len(pairs), "largest_gap": gap, "abs": abs, "rel": rel,
                "kind": kind, "source": source, "passed": not bad,
            }
        )
        assert pairs, f"{analysis} on {engine}: no value of {quantity} to compare"
        assert not bad, f"{analysis} on {engine}, {self.system}, {quantity}: " + "; ".join(bad[:8])


def _gap(value: float | None, want: float) -> float:
    return math.inf if value is None else math.fabs(value - want)


def _pairs(got: Any, expected: Any) -> list[tuple[Any, float, float]]:
    if isinstance(expected, Mapping):
        return [(key, got.get(key), want) for key, want in expected.items()]
    if isinstance(expected, Sequence):
        assert len(got) == len(expected), f"{len(got)} values where {len(expected)} are expected"
        return [(i, value, want) for i, (value, want) in enumerate(zip(got, expected, strict=True))]
    return [(None, got, expected)]


def _record(row: dict[str, Any]) -> None:
    folder = os.environ.get("TENSA_COVERAGE_OUT")
    if not folder:
        return
    test = os.environ.get("PYTEST_CURRENT_TEST", "").split(" ")[0]
    name = Path(test.split("::")[0]).stem or "checks"
    Path(folder).mkdir(parents=True, exist_ok=True)
    with (Path(folder) / f"{name}.jsonl").open("a", encoding="utf-8") as out:
        out.write(json.dumps({**row, "test": test}) + "\n")
