"""VeraGrid's reliability study against the exact chances of each state of the elements.

An element that fails with a chance of 1/mttf an hour and is back with one of 1/mttr is out
mttr / (mttf + mttr) of the time. The exact indices follow by going through every combination
of elements that work, and the tests hold the simulation to them within its own spread.
"""

from __future__ import annotations

from collections.abc import Callable
from itertools import product
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._exchange import make_exchange


def _state(folder: Path, data: dict[str, Any]) -> Any:
    document = validate_case_document(data)
    folder.mkdir(parents=True, exist_ok=True)
    write_raw_document(document, folder / "case.raw")
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange({
        "document": document.model_dump(mode="json", by_alias=True),
        "raw": str(folder / "case.raw"), "dyr": None, "matpower": None, "native": None,
        "fingerprint": "test", "notes": [],
    })
    return state


def _unit(bus: int, ident: str, most: float | None, **more: Any) -> dict[str, Any]:
    # The rating of the machine is not what it can give.
    return {
        "key": f"gen:{bus}-{ident}", "bus": bus, "id": ident, "p_mw": 10.0, "q_mvar": 0.0,
        "v_set_pu": 1.0, "mbase_mva": 500.0, "op": {"p_min_mw": 5.0, "p_max_mw": most}, **more,
    }


def _case(**changes: Any) -> dict[str, Any]:
    """10 feeds 20 over two circuits, and 30 behind it over one; 30 has a unit as well."""
    lines = []
    for first, second, circuit in ((10, 20, "1"), (10, 20, "2"), (20, 30, "1"), (10, 30, "1")):
        lines.append({
            "key": f"branch:{first}-{second}-{circuit}", "from": first, "to": second,
            "ckt": circuit, "r_pu": 0.01, "x_pu": 0.1, "b_pu": 0.0,
            "in_service": (first, second) != (10, 30),
        })
    return {
        "tensa_case": 1, "name": "outages", "base_mva": 100.0, "freq_hz": 50.0,
        "buses": [
            {"key": f"bus:{n}", "number": n, "vn_kv": 110.0, "type": kind, "v_pu": 1.0}
            for n, kind in ((10, "ref"), (20, "pq"), (30, "pv"))
        ],
        "lines": lines,
        "generators": [
            _unit(10, "1", 60.0), _unit(10, "2", 40.0), _unit(30, "1", 25.0),
            _unit(30, "2", 900.0, in_service=False),
        ],
        "loads": [
            {"key": "load:20-1", "bus": 20, "id": "1", "p_mw": 50.0, "q_mvar": 5.0},
            {"key": "load:30-1", "bus": 30, "id": "1", "p_mw": 20.0, "q_mvar": 5.0},
        ],
        **changes,
    }


_TIMES = {
    "generator_mttf_h": 300.0, "generator_mttr_h": 20.0,
    "branch_mttf_h": 500.0, "branch_mttr_h": 8.0,
}


def _run(state: Any, mode: str, **options: Any) -> dict[str, Any]:
    return run_routine("veragrid", state, {
        "routine": "reliability", "options": {**_TIMES, "samples": 3000, "mode": mode, **options},
    })


def _exact(
    times: list[tuple[float, float]], short: Callable[[tuple[bool, ...]], float]
) -> tuple[float, float, float]:
    """Hours, energy and how often load is lost in a year, over every state of the elements."""
    states = list(product((True, False), repeat=len(times)))

    def chance(state: tuple[bool, ...]) -> float:
        value = 1.0
        for works, (mttf, mttr) in zip(state, times, strict=True):
            value *= (mttf if works else mttr) / (mttf + mttr)
        return value

    def step(first: tuple[bool, ...], second: tuple[bool, ...]) -> float:
        value = 1.0
        for before, after, (mttf, mttr) in zip(first, second, times, strict=True):
            leaves = 1.0 / (mttf if before else mttr)
            value *= 1.0 - leaves if before == after else leaves
        return value

    hours = sum(chance(state) for state in states if short(state) > 0.0)
    energy = sum(chance(state) * short(state) for state in states)
    begins = sum(
        chance(first) * step(first, second)
        for first in states if short(first) == 0.0
        for second in states if short(second) > 0.0
    )
    return 8760.0 * hours, 8760.0 * energy, 8760.0 * begins


def _holds(answer: dict[str, Any], exact: tuple[float, float, float]) -> None:
    """Within 4 %, which is some four standard errors of 3000 years at these rates."""
    assert answer["converged"] is True
    for name, value in zip(("lole_h", "ens_mwh", "lolf"), exact, strict=True):
        assert answer["summary"][name] == pytest.approx(value, rel=0.04), name


def test_the_units_against_the_exact_chances(tmp_path: Path) -> None:
    # 125 MW for 70 MW of load. The unit that is out of service gives nothing, and the network
    # and its failure rates are not looked at.
    state = _state(tmp_path, _case())
    most = (60.0, 40.0, 25.0)
    exact = _exact([(300.0, 20.0)] * 3, lambda works: max(
        70.0 - sum(p for p, on in zip(most, works, strict=True) if on), 0.0
    ))
    answer = _run(state, "generation_adequacy")
    _holds(answer, exact)
    curve = answer["curves"]["convergence"]
    assert len(curve["x"]) == 3000
    assert curve["lines"]["ens_mwh"][-1] == pytest.approx(answer["summary"]["ens_mwh"])
    # The same seed gives the same years, another one others.
    again = _run(state, "generation_adequacy", samples=100)
    assert again["summary"] == _run(state, "generation_adequacy", samples=100)["summary"]
    assert again["summary"] != _run(state, "generation_adequacy", samples=100, seed=2)["summary"]


def test_the_network_against_the_exact_chances(tmp_path: Path) -> None:
    def short(works: tuple[bool, ...]) -> float:
        first, second, own, circuit_1, circuit_2, behind = works
        source = first or second
        at_20 = (source and (circuit_1 or circuit_2)) or (own and behind)
        at_30 = own or (behind and source and (circuit_1 or circuit_2))
        return 50.0 * (not at_20) + 20.0 * (not at_30)

    answer = _run(_state(tmp_path, _case()), "grid")
    exact = _exact([(300.0, 20.0)] * 3 + [(500.0, 8.0)] * 3, short)
    # Load is lost some eleven hours a year, so the spread is wider than for the units.
    assert 5.0 < exact[0] < 50.0
    for name, value in zip(("lole_h", "ens_mwh", "lolf"), exact, strict=True):
        assert answer["summary"][name] == pytest.approx(value, rel=0.1), name


def test_load_that_is_never_served_counts_all_year(tmp_path: Path) -> None:
    # Nothing fails within the years drawn. The units give 125 MW for 200, and the load of a
    # bus with no way to a unit is not served whatever works.
    rare = {"generator_mttf_h": 1e12, "branch_mttf_h": 1e12, "samples": 100}
    case = _case()
    case["loads"][0]["p_mw"] = 180.0
    answer = _run(_state(tmp_path / "units", case), "generation_adequacy", **rare)
    assert answer["summary"] == {
        "lole_h": 8760.0, "ens_mwh": pytest.approx(75.0 * 8760.0), "lolf": 0.0,
    }
    assert any("75 MW are still not served" in note for note in answer["notes"])
    case = _case()
    case["lines"][2]["in_service"] = False
    case["generators"][2]["in_service"] = False
    answer = _run(_state(tmp_path / "grid", case), "grid", **rare)
    assert answer["summary"] == {
        "lole_h": 8760.0, "ens_mwh": pytest.approx(20.0 * 8760.0), "lolf": 0.0,
    }


def test_ieee14_over_long_outages(tmp_path: Path) -> None:
    # Repairs of half a year: elements are out from the first hour on and past the last.
    data = make_exchange(tmp_path / "in", "ieee14/ieee14.raw", "ieee14/ieee14.dyr")["document"]
    state = _state(tmp_path / "case", data)
    most = [unit["op"]["p_max_mw"] for unit in data["generators"]]
    load = sum(row["p_mw"] for row in data["loads"])
    exact = _exact([(9000.0, 4000.0)] * len(most), lambda works: max(
        load - sum(p for p, on in zip(most, works, strict=True) if on), 0.0
    ))
    answer = _run(
        state, "generation_adequacy", generator_mttf_h=9000.0, generator_mttr_h=4000.0
    )
    _holds(answer, exact)
    answer = _run(state, "grid", samples=100)
    # All of the load is lost only with all five units out, or the branches to them.
    assert 0.0 <= answer["summary"]["ens_mwh"] < 0.01 * load * 8760.0


def test_refusals(tmp_path: Path) -> None:
    case = _case()
    case["generators"][1]["op"] = None
    state = _state(tmp_path, case)
    with pytest.raises(ElementValidationError, match="gen:10-2 has no highest active power"):
        _run(state, "generation_adequacy")
    with pytest.raises(ElementValidationError, match="branch_mttf_h and branch_mttr_h are too short"):
        _run(state, "grid", branch_mttr_h=1.0)
    with pytest.raises(ElementValidationError, match="needs generator_mttf_h"):
        _run(state, "grid", generator_mttf_h=None)
