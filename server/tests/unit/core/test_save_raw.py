"""Saving a case as PSS/E ``.raw``: the text of the file, and that the case comes back.

ANDES is the reader here. What it reads of the file is compared with the System that was
saved, element by element and by its power flow.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

andes = pytest.importorskip("andes")

from tensa.core.wrapper import Wrapper  # noqa: E402
from tests._awkward import AWKWARD, opened, read_system  # noqa: E402

# A name with a cp1252 letter (n with tilde) and one cp1252 cannot hold (omega).
_NON_ASCII_NAME = "Peña Ω"
_ZIP = "ieee14/ieee14_zip.json"


def _saved(wrapper: Wrapper, folder: Path, name: str = "out.raw") -> Path:
    wrapper.save_case("raw", str(folder / name))
    return folder / name


def _named(name: str) -> Callable[[Any], None]:
    def change(system: Any) -> None:
        system.Bus.name.v[0] = name

    return change


def _records(path: Path, section: str) -> list[list[str]]:
    """The records of one section of a ``.raw`` file, each split into its fields."""
    lines = path.read_text(encoding="utf-8").splitlines()
    # The bus section comes first, straight after the three lines of the header.
    start = 2 if section == "BUS" else next(
        i for i, line in enumerate(lines) if f"BEGIN {section} DATA" in line
    )
    end = next(i for i, line in enumerate(lines) if f"END OF {section} DATA" in line)
    return [[field.strip() for field in line.split(",")] for line in lines[start + 1 : end]]


def _drawn(path: Path) -> list[float]:
    """The active power of each load at the voltage the file gives its bus, in MW."""
    voltage = {record[0]: float(record[7]) for record in _records(path, "BUS")}
    return [
        float(r[5]) + float(r[7]) * voltage[r[0]] + float(r[9]) * voltage[r[0]] ** 2
        for r in _records(path, "LOAD")
    ]


def _megawatts(records: list[list[str]], column: int) -> float:
    return sum(float(record[column]) for record in records)


def test_the_file_is_utf8_with_lf_line_endings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CRLF translation only happens on Windows, so the call itself is held as well."""
    wrapper = opened(tmp_path, change=_named(_NON_ASCII_NAME))
    seen: dict[str, object] = {}
    real_write_text = Path.write_text

    def spy(self: Path, data: str, *args: Any, **kwargs: Any) -> int:
        if "END OF BUS DATA" in data:
            seen.update(kwargs)
        return real_write_text(self, data, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", spy)
    data = _saved(wrapper, tmp_path).read_bytes()
    assert _NON_ASCII_NAME in data.decode("utf-8")
    assert b"\r" not in data
    assert data.endswith(b"\n")
    assert seen == {"encoding": "utf-8", "newline": "\n"}


def test_the_platform_default_encoding_does_not_matter(tmp_path: Path) -> None:
    """In a process whose default text encoding is ASCII, the stand-in for cp1252."""
    opened(tmp_path, change=_named(_NON_ASCII_NAME))
    script = textwrap.dedent(
        f"""
        from pathlib import Path
        from tensa.core.wrapper import Wrapper

        folder = Path({ascii(str(tmp_path))})
        wrapper = Wrapper(workspace=folder)
        wrapper.load_case(folder / "case.xlsx")
        wrapper.save_case("raw", str(folder / "out.raw"))
        """
    )
    plain = {"PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0", "LC_ALL": "C", "LANG": "C"}
    proc = subprocess.run(
        [sys.executable, "-c", script],
        env={**os.environ, **plain, "PYTHONIOENCODING": "ascii:backslashreplace"},
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, check=False,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert _NON_ASCII_NAME in (tmp_path / "out.raw").read_bytes().decode("utf-8")


# One non-ASCII character is the hard case for chardet: before version 6 it took a UTF-8 file
# with a single accented letter for Latin-1 or MacRoman.
@pytest.mark.parametrize("name", ["Peña", "Müller", "São Paulo", "Ω", "東京", _NON_ASCII_NAME])
def test_a_bus_name_round_trips_through_andes(tmp_path: Path, name: str) -> None:
    target = _saved(opened(tmp_path, change=_named(name)), tmp_path)
    assert read_system(target).Bus.name.v[0].strip() == name


def test_a_dynamic_model_is_not_written_as_a_device_of_its_own(tmp_path: Path) -> None:
    wrapper = opened(tmp_path, _ZIP)
    wrapper.run_pflow()
    ss = wrapper._ss
    assert ss.ZIP.n == 1 and ss.GENROU.n == ss.PV.n + ss.Slack.n == 5
    target = _saved(wrapper, tmp_path)

    loads, generators = _records(target, "LOAD"), _records(target, "GENERATOR")
    assert len(loads) == ss.PQ.n
    assert len(generators) == ss.PV.n + ss.Slack.n
    assert {record[1] for record in (*loads, *generators)} == {"'1'"}
    mva = float(ss.config.mva)
    assert _drawn(target) == pytest.approx([mva * float(p) for p in ss.PQ.p0.v])
    types = [record[3] for record in _records(target, "BUS")]
    assert (types.count("3"), types.count("2")) == (ss.Slack.n, ss.PV.n)


def test_a_time_domain_run_does_not_change_the_loads_or_the_dispatch(tmp_path: Path) -> None:
    wrapper = opened(tmp_path, _ZIP)
    wrapper.run_pflow()
    before = _saved(wrapper, tmp_path, "before.raw")
    wrapper.run_tds(tf=0.1)
    ss = wrapper._ss
    # The run switches a generator off that a machine has taken over, its output with it.
    assert float(ss.Slack.u.v[0]) == 0.0
    after = _saved(wrapper, tmp_path, "after.raw")

    assert [r[5:11] for r in _records(after, "LOAD")] == [r[5:11] for r in _records(before, "LOAD")]
    generators = _records(after, "GENERATOR")
    assert [r[:2] + r[14:15] for r in generators] == [
        r[:2] + r[14:15] for r in _records(before, "GENERATOR")
    ]
    dispatch = float(ss.config.mva) * float(sum(ss.PV.p0.v) + sum(ss.Slack.p0.v))
    assert _megawatts(generators, 2) == pytest.approx(dispatch)


def test_the_solution_is_written_once_there_is_one(tmp_path: Path) -> None:
    wrapper = opened(tmp_path, _ZIP)
    ss = wrapper._ss
    unsolved = _saved(wrapper, tmp_path, "unsolved.raw")
    held = float(ss.config.mva) * float(sum(ss.PV.p0.v) + sum(ss.Slack.p0.v))
    assert _megawatts(_records(unsolved, "GENERATOR"), 2) == pytest.approx(held)
    stored = [float(value) for value in ss.Bus.v0.v]
    assert [float(r[7]) for r in _records(unsolved, "BUS")] == pytest.approx(stored)

    wrapper.run_pflow()
    ss = wrapper._ss
    solved = _saved(wrapper, tmp_path, "solved.raw")
    (slack,) = [r for r in _records(solved, "GENERATOR") if r[0] == str(ss.Slack.bus.v[0])]
    found = [float(slack[2]), float(slack[3])]
    assert found == pytest.approx([100 * float(ss.Slack.p.v[0]), 100 * float(ss.Slack.q.v[0])])
    assert [float(r[7]) for r in _records(solved, "BUS")] == pytest.approx(list(ss.Bus.v.v))


@pytest.mark.parametrize("state", ["opened", "solved", "simulated"])
@pytest.mark.parametrize("name", sorted(AWKWARD))
def test_the_case_comes_back(
    tmp_path: Path, name: str, state: str
) -> None:
    wrapper = opened(tmp_path, *AWKWARD[name])
    if state != "opened":
        wrapper.run_pflow()
    if state == "simulated":
        if not wrapper._ss.GENROU.n:
            pytest.skip("the case has no dynamics to simulate")
        wrapper.run_tds(tf=0.1)
    target = _saved(wrapper, tmp_path)

    first = read_system(tmp_path / "case.xlsx", setup=True)
    # A load that takes a constant current is said at 1 pu. ANDES's own reader works its power
    # out at the voltage the file has for the bus, which is of no solution before a power flow.
    again = Wrapper(workspace=tmp_path)
    again.load_case(target)
    again.run_pflow()
    second = again._ss
    for model in ("Bus", "Line", "PQ", "PV", "Slack"):
        assert getattr(first, model).n == getattr(second, model).n, model
        assert sorted(getattr(first, model).u.v) == sorted(getattr(second, model).u.v), model
    first.PFlow.run()
    assert first.PFlow.converged and second.PFlow.converged
    # Both list the buses in the order of the case.
    assert list(second.Bus.v.v) == pytest.approx(list(first.Bus.v.v), abs=1e-6)
    assert list(second.Bus.a.v) == pytest.approx(list(first.Bus.a.v), abs=1e-6)
