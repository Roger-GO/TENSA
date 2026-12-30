"""``Wrapper.save_case`` with ``format="m"``: the atomic write, the checks of
the written file, the notes on what it leaves out, and the refusal to save
over the open case while disturbances are pending, as for the other formats.
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Any

import andes
import pytest
from andes.io.matpower import m2mpc

from tensa.core import matpower_writer
from tensa.core.disturbance import FaultSpec
from tensa.core.errors import CaseSaveError, ElementValidationError
from tensa.core.own_sheets import PREFIX
from tensa.core.wrapper import Wrapper
from tensa.engines.andes.case_doc import build_case_document


def _loaded(tmp_path: Path, case: str = "ieee14/ieee14_full.xlsx") -> Wrapper:
    source = Path(andes.get_case(case))
    copy = tmp_path / source.name
    shutil.copyfile(source, copy)
    w = Wrapper()
    w.load_case(copy)
    return w


def _hidden(tmp_path: Path) -> list[str]:
    return [p.name for p in tmp_path.iterdir() if p.name.startswith(".")]


@pytest.mark.unit
def test_save_as_m_writes_a_matpower_case(tmp_path: Path) -> None:
    w = _loaded(tmp_path)
    target = tmp_path / "out.m"
    assert w.save_case("m", str(target)) == target

    text = target.read_text(encoding="utf-8")
    first = next(line.strip() for line in text.splitlines() if line.strip())
    assert first.startswith("function")
    for section in ("mpc.baseMVA", "mpc.bus =", "mpc.gen =", "mpc.branch ="):
        assert section in text
    assert len(m2mpc(str(target))["bus"]) == 14
    assert _hidden(tmp_path) == []


@pytest.mark.unit
def test_save_as_m_logs_what_the_file_leaves_out(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    w = _loaded(tmp_path)
    with caplog.at_level(logging.WARNING, logger="tensa.notice"):
        w.save_case("m", str(tmp_path / "out.m"))
    notices = [r.getMessage() for r in caplog.records if r.name == "tensa.notice"]
    assert len(notices) == 1
    assert notices[0].startswith("out.m: ")
    assert "GENROU (5)" in notices[0]


@pytest.mark.unit
@pytest.mark.parametrize(
    ("content", "reason"),
    [("", "empty file"), ("mpc.baseMVA = 100;\n", "'function'")],
    ids=["empty", "no-function-line"],
)
def test_a_bad_m_file_is_refused_and_leaves_the_target_as_it_was(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    content: str,
    reason: str,
) -> None:
    w = _loaded(tmp_path)
    target = tmp_path / "out.m"
    w.save_case("m", str(target))
    good = target.read_bytes()

    def bad_writer(system: Any, path: str, *_: Any) -> list[str]:
        Path(path).write_text(content, encoding="utf-8")
        return ["never said"]

    monkeypatch.setattr(matpower_writer, "write_matpower", bad_writer)
    with (
        caplog.at_level(logging.WARNING, logger="tensa.notice"),
        pytest.raises(CaseSaveError, match=reason),
    ):
        w.save_case("m", str(target))
    assert target.read_bytes() == good
    assert _hidden(tmp_path) == []
    assert "never said" not in caplog.text

    fresh = tmp_path / "fresh.m"
    with pytest.raises(CaseSaveError):
        w.save_case("m", str(fresh))
    assert not fresh.exists()


@pytest.mark.unit
def test_a_writer_error_becomes_a_case_save_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    w = _loaded(tmp_path)

    def broken(system: Any, path: str, unit_of: Any) -> list[str]:
        raise KeyError("no such bus")

    monkeypatch.setattr(matpower_writer, "write_matpower", broken)
    with pytest.raises(CaseSaveError):
        w.save_case("m", str(tmp_path / "out.m"))
    assert not (tmp_path / "out.m").exists()
    assert _hidden(tmp_path) == []


@pytest.mark.unit
def test_save_as_m_over_the_open_case_is_refused_while_disturbances_are_pending(
    tmp_path: Path,
) -> None:
    w = _loaded(tmp_path)
    case_m = tmp_path / "ieee14.m"
    w.save_case("m", str(case_m))

    w2 = Wrapper()
    w2.load_case(case_m)
    before = case_m.read_bytes()
    w2.add_disturbance(FaultSpec(bus_idx=4, tf=1.0, tc=1.1, xf=0.0001, rf=0.0))
    with pytest.raises(CaseSaveError, match="disturbances"):
        w2.save_case("m", str(case_m))
    assert case_m.read_bytes() == before

    # Under another name it is written: the fault is left out, and said so.
    w2.save_case("m", str(tmp_path / "elsewhere.m"))
    assert (tmp_path / "elsewhere.m").exists()


@pytest.mark.unit
@pytest.mark.parametrize("format", ["raw", "m"])
def test_a_file_that_numbers_its_elements_afresh_is_not_written_over_the_open_case(
    tmp_path: Path, format: Any
) -> None:
    """The System keeps its numbers and the file gets others, so the next delete, which
    rebuilds from the file, would act on another element than the one asked for."""
    w = _loaded(tmp_path)
    case = tmp_path / f"open.{format}"
    w.save_case(format, str(case))
    before = case.read_bytes()
    w2 = Wrapper()
    w2.load_case(case)
    bus_of = dict(zip(w2._ss.PV.idx.v, w2._ss.PV.bus.v, strict=True))  # noqa: SLF001
    first, second, *rest = bus_of
    w2.delete_element("PV", str(first), cascade=True)
    with pytest.raises(CaseSaveError, match="under a new name"):
        w2.save_case(format, str(case))
    assert case.read_bytes() == before

    w2.save_case(format, str(tmp_path / f"copy.{format}"))
    w2.delete_element("PV", str(second), cascade=True)
    assert list(w2._ss.PV.bus.v) == [bus_of[idx] for idx in rest]  # noqa: SLF001


@pytest.mark.unit
def test_an_unknown_format_is_still_refused(tmp_path: Path) -> None:
    w = _loaded(tmp_path)
    with pytest.raises(ElementValidationError, match="xlsx, json, raw, m"):
        w.save_case("matpower", str(tmp_path / "x.m"))  # type: ignore[arg-type]
    assert not (tmp_path / "x.m").exists()


@pytest.mark.unit
@pytest.mark.parametrize("format", ["m", "xlsx", "json"])
def test_a_save_keeps_the_angle_limits_of_the_branches(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, format: str
) -> None:
    """ANDES has no place for them, so TENSA puts them in the file and reads them back, with
    an element added before the save and one that has a limit deleted."""
    source = Path(__file__).parents[1] / "published" / "cases" / "angle2.m"
    case = tmp_path / "limited.m"
    # A second circuit limited on one side only, and a third without a limit.
    row = "\t1\t2\t0\t1\t0\t900\t0\t0\t0\t0\t1\t{};\n"
    text = source.read_text(encoding="utf-8")
    first = row.format("-30\t30")
    assert first in text
    case.write_text(
        text.replace(first, first + row.format("-360\t25") + row.format("-360\t360") + row.format("-7\t7")),
        encoding="utf-8",
    )
    w = Wrapper()
    w.load_case(case)
    lines = [str(idx) for idx in w._ss.Line.idx.v]  # type: ignore[union-attr]
    w.delete_element("Line", lines[3])
    with caplog.at_level(logging.WARNING, logger="tensa.notice"):
        saved = w.save_case(format, str(tmp_path / f"out.{format}"))  # type: ignore[arg-type]
    notices = [r.getMessage() for r in caplog.records if r.name == "tensa.notice"]
    assert not any("angle" in notice for notice in notices)

    again = Wrapper()
    again.load_case(saved)
    limits = [(b.angle_min_deg, b.angle_max_deg) for b in build_case_document(again).lines]
    assert limits == [(-30.0, 30.0), (None, 25.0), (None, None)]
    assert not any(f"<{PREFIX}" in r.getMessage() for r in caplog.records)
