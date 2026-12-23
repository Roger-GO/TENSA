"""VeraGrid's network equivalents, each rebuilt as a case of its own and solved elsewhere."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import validate_case_document
from tensa.engines.doc_raw import write_raw_document
from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._exchange import make_exchange

IEEE14_KEEP = [f"bus:{number}" for number in range(1, 6)]


def _exchange(folder: Path, document: dict[str, Any]) -> dict[str, Any]:
    checked = validate_case_document(document)
    raw = folder / "case.raw"
    write_raw_document(checked, raw)
    return {
        "document": checked.model_dump(mode="json", by_alias=True),
        "raw": str(raw), "dyr": None, "matpower": None, "native": None,
        "fingerprint": "test", "notes": [],
    }


def _line(first: int, second: int, r: float, x: float, ckt: str = "1", **more: Any) -> dict[str, Any]:
    return {"key": f"branch:{first}-{second}-{ckt}", "from": first, "to": second, "ckt": ckt,
            "r_pu": r, "x_pu": x, "b_pu": 0.0, **more}


def _unit(bus: int, ident: str, p: float, v: float) -> dict[str, Any]:
    return {"key": f"gen:{bus}-{ident}", "bus": bus, "id": ident, "p_mw": p, "q_mvar": 5.0,
            "v_set_pu": v, "q_min_mvar": -300.0, "q_max_mvar": 300.0}


def _star() -> dict[str, Any]:
    """Buses 10, 20 and 30 round bus 40, which feeds bus 50 with two units.

    Bus 30 hangs on bus 40 alone, a parallel branch is out of service, a load is negative,
    and buses 60 and 70 are an island of their own with no reference.
    """
    kinds = {10: "ref", 20: "pq", 30: "pq", 40: "pq", 50: "pv", 60: "pq", 70: "pq"}
    return {
        "name": "star",
        "base_mva": 100.0,
        "buses": [
            {"key": f"bus:{number}", "number": number, "vn_kv": 110.0, "type": kind,
             "v_pu": 1.02 if number == 10 else 1.0, "angle_deg": 0.0}
            for number, kind in kinds.items()
        ],
        "lines": [
            _line(10, 40, 0.01, 0.1), _line(20, 40, 0.02, 0.2), _line(30, 40, 0.03, 0.15),
            _line(40, 50, 0.0, 0.1), _line(40, 50, 0.0, 0.1, "2", in_service=False),
            _line(10, 20, 0.01, 0.1), _line(60, 70, 0.01, 0.1),
        ],
        "generators": [_unit(10, "1", 30.0, 1.02), _unit(50, "1", 25.0, 0.99),
                       _unit(50, "2", 15.0, 0.99)],
        "loads": [
            {"key": f"load:{bus}-1", "bus": bus, "id": "1", "p_mw": p, "q_mvar": q}
            for bus, p, q in ((20, 40.0, 10.0), (30, 30.0, 12.0), (40, 20.0, 5.0),
                              (50, -6.0, -2.0), (60, 5.0, 1.0))
        ],
    }


def _state(exchange: dict[str, Any]) -> Any:
    state = veragrid_runtime().make_state(None, "test", None)
    state.load_exchange(exchange)
    return state


@pytest.fixture(scope="module")
def star(tmp_path_factory: pytest.TempPathFactory) -> Any:
    return _state(_exchange(tmp_path_factory.mktemp("star"), _star()))


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> Any:
    folder = tmp_path_factory.mktemp("equivalent-ieee14")
    return _state(make_exchange(folder, "ieee14/ieee14.raw", "ieee14/ieee14.dyr"))


def _run(state: Any, keep: list[str], **options: Any) -> dict[str, Any]:
    return run_routine(
        "veragrid", state, {"routine": "equivalent", "options": {"keep": keep, **options}}
    )


def _rebuilt(document: dict[str, Any], answer: dict[str, Any]) -> dict[str, Any]:
    """The kept part of ``document`` with only what the answer says is added to it."""
    small = copy.deepcopy(document)
    rows = {row["key"]: row for row in answer["tables"]["buses"]}
    number = {bus["key"]: bus["number"] for bus in document["buses"]}
    kept = {number[key] for key in rows}
    moved = {row["key"]: number[row["bus"]] for row in answer["tables"]["generators"]}
    small["buses"] = [bus for bus in small["buses"] if bus["number"] in kept]
    for kind in ("lines", "transformers"):
        small[kind] = [b for b in small.get(kind, []) if {b["from"], b["to"]} <= kept]
    for kind in ("loads", "shunts"):
        small[kind] = [item for item in small.get(kind, []) if item["bus"] in kept]
    units = []
    for unit in small["generators"]:
        if unit["key"] in moved:
            at = next(bus for bus in small["buses"] if bus["number"] == moved[unit["key"]])
            unit = {**unit, "bus": at["number"], "id": f"M{len(units)}",
                    "key": f"gen:{at['number']}-M{len(units)}", "v_set_pu": rows[at["key"]]["v_pu"]}
            if at["type"] == "pq":
                at["type"] = "pv"
        if unit["bus"] in kept:
            units.append(unit)
    small["generators"] = units
    small["loads"] += [
        {"key": f"load:{number[key]}-EQ", "bus": number[key], "id": "EQ",
         "p_mw": row["p_mw"], "q_mvar": row["q_mvar"] or 0.0}
        for key, row in rows.items()
    ]
    # Buses of two nominal voltages are joined by a transformer, whose tap is the ratio 1.
    small["transformers"] += [
        {**_line(number[row["from_key"]], number[row["to_key"]], row["r_pu"], row["x_pu"], "EQ"),
         "tap": 1.0, "shift_deg": 0.0}
        for row in answer["tables"]["branches"]
    ]
    for kind in ("dynamics", "events", "notes"):
        small[kind] = []
    return small


def _solved_elsewhere(document: dict[str, Any], op: str) -> dict[str, Any]:
    """The power flow of ``document`` by pandapower, which had no part in the equivalent."""
    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    exchange = {"document": document}
    runtime.dispatch(state, "load_exchange", exchange, None, None, None)
    result = runtime.dispatch(state, op, {}, None, None, None)
    assert result["converged"]
    return result


def test_ward_of_a_star_is_its_delta(star: Any) -> None:
    answer = _run(star, ["bus:10", "bus:20", "bus:30"])
    assert answer["converged"], answer["status"]
    assert answer["summary"] == {"buses_before": 7, "buses_after": 3}
    # Bus 50 hangs on bus 40 alone and there is no charging, so what is left is the star of
    # three impedances, whose delta has z_ij = z_i z_j (1/z_1 + 1/z_2 + 1/z_3).
    z = {"bus:10": 0.01 + 0.1j, "bus:20": 0.02 + 0.2j, "bus:30": 0.03 + 0.15j}
    total = sum(1.0 / value for value in z.values())
    rows = answer["tables"]["branches"]
    assert len(rows) == 3
    for row in rows:
        expected = z[row["from_key"]] * z[row["to_key"]] * total
        assert row["r_pu"] == pytest.approx(expected.real, abs=1e-9)
        assert row["x_pu"] == pytest.approx(expected.imag, abs=1e-9)
    assert answer["tables"]["generators"] == []


def test_the_added_load_of_a_radial_part_is_what_flows_into_it(tmp_path: Path) -> None:
    document = _star()
    document["lines"] = [_line(10, 20, 0.0, 0.1), _line(20, 30, 0.0, 0.2)]
    document["buses"] = document["buses"][:3]
    document["generators"] = document["generators"][:1]
    document["loads"] = [{"key": "load:30-1", "bus": 30, "id": "1", "p_mw": 40.0, "q_mvar": 20.0}]
    answer = _run(_state(_exchange(tmp_path, document)), ["bus:10", "bus:20"])
    assert answer["tables"]["branches"] == []
    row = next(row for row in answer["tables"]["buses"] if row["key"] == "bus:20")
    # Two buses with x = 0.1 + 0.2 between them and S = 0.4 + j0.2 at the far end:
    # u^2 + u (2 q x - V^2) + x^2 |S|^2 = 0 for u = V3^2, and the line 20-30 takes
    # x |S|^2 / u of reactive power on top of the load.
    p, q, x, v = 0.4, 0.2, 0.3, 1.02
    half = (v**2 - 2 * q * x) / 2
    u = half + (half**2 - x**2 * (p**2 + q**2)) ** 0.5
    assert row["p_mw"] == pytest.approx(40.0, abs=1e-5)
    assert row["q_mvar"] == pytest.approx(20.0 + 100 * 0.2 * (p**2 + q**2) / u, abs=1e-5)


@pytest.mark.parametrize("reduction", ["ward", "di_shi"])
def test_the_equivalent_of_the_star_gives_the_same_voltages(
    star: Any, reduction: str
) -> None:
    keep = ["bus:10", "bus:20", "bus:30"]
    answer = _run(star, keep, reduction=reduction)
    moved = {row["key"]: row for row in answer["tables"]["generators"]}
    # Both units of bus 50 go, with their outputs, to one bus. Bus 10 and bus 20 are equally
    # near; bus 30 has no branch to a kept bus and is not one VeraGrid looks at.
    if reduction == "di_shi":
        assert {key: row["p_mw"] for key, row in moved.items()} == {"gen:50-1": 25.0, "gen:50-2": 15.0}
        assert len({row["bus"] for row in moved.values()}) == 1
        assert moved["gen:50-1"]["bus"] in ("bus:10", "bus:20")
    else:
        assert moved == {}
    whole = _solved_elsewhere(star.exchange["document"], "run_pflow")
    small = _solved_elsewhere(_rebuilt(star.exchange["document"], answer), "run_pflow")
    for row in answer["tables"]["buses"]:
        # Both solutions are closed to 1e-8 pu of power.
        assert small["bus_voltages"][row["key"]] == pytest.approx(whole["bus_voltages"][row["key"]], abs=1e-6)
        assert small["bus_angles"][row["key"]] == pytest.approx(whole["bus_angles"][row["key"]], abs=1e-6)
        assert row["v_pu"] == pytest.approx(whole["bus_voltages"][row["key"]], abs=1e-6)
        assert row["v_before_pu"] == pytest.approx(row["v_pu"], abs=1e-6)


@pytest.mark.parametrize("reduction", ["ward", "di_shi"])
@pytest.mark.parametrize("keep", [IEEE14_KEEP, ["bus:1", "bus:9", "bus:14"]])
def test_ieee14_rebuilt_in_pandapower(ieee14: Any, reduction: str, keep: list[str]) -> None:
    # The second choice keeps buses of two nominal voltages, all of them at the border.
    answer = _run(ieee14, keep, reduction=reduction)
    assert answer["converged"], answer["status"]
    document = ieee14.exchange["document"]
    whole = _solved_elsewhere(document, "run_pflow")
    small = _solved_elsewhere(_rebuilt(document, answer), "run_pflow")
    for key in keep:
        assert small["bus_voltages"][key] == pytest.approx(whole["bus_voltages"][key], abs=1e-6)
        assert small["bus_angles"][key] == pytest.approx(whole["bus_angles"][key], abs=1e-6)
    assert bool(answer["tables"]["generators"]) == (reduction == "di_shi")


def test_a_phase_shift_in_the_part_taken_away(tmp_path: Path) -> None:
    document = _star()
    first = document["lines"].pop(0)
    document["transformers"] = [{**first, "tap": 1.0, "shift_deg": 10.0}]
    state = _state(_exchange(tmp_path, document))
    answer = _run(state, ["bus:10", "bus:20", "bus:30"])
    assert any("phase shift" in note for note in answer["notes"])
    whole = _solved_elsewhere(document, "run_pflow")
    small = _solved_elsewhere(_rebuilt(document, answer), "run_pflow")
    for key in ("bus:20", "bus:30"):
        assert small["bus_angles"][key] == pytest.approx(whole["bus_angles"][key], abs=1e-6)
    # The PTDF reductions leave the shift out of their own flows and are set right.
    linear = _run(state, ["bus:10", "bus:20"], reduction="ptdf")
    whole = _solved_elsewhere(document, "run_dcpf")
    small = _solved_elsewhere(_rebuilt(document, linear), "run_dcpf")
    key = "branch:10-20-1"
    assert small["line_flows"][key]["p"] == pytest.approx(whole["line_flows"][key]["p"], abs=1e-5)


@pytest.mark.parametrize("reduction", ["ptdf", "ptdf_projected"])
def test_the_ptdf_reductions_keep_the_dc_flows(ieee14: Any, reduction: str) -> None:
    answer = _run(ieee14, IEEE14_KEEP, reduction=reduction)
    assert answer["tables"]["branches"] == []
    document = ieee14.exchange["document"]
    whole = _solved_elsewhere(document, "run_dcpf")
    small = _solved_elsewhere(_rebuilt(document, answer), "run_dcpf")
    kept = list(small["line_flows"])
    assert len(kept) == 7
    for key in kept:
        assert small["line_flows"][key]["p"] == pytest.approx(whole["line_flows"][key]["p"], abs=1e-5)
    # Nothing is added where nothing went out, the reference bus first of all.
    added = {row["key"]: row["p_mw"] for row in answer["tables"]["buses"]}
    assert added["bus:1"] == pytest.approx(0.0, abs=1e-9)
    assert all(row["v_pu"] is None and row["q_mvar"] is None for row in answer["tables"]["buses"])
    moved = {row["key"]: row["bus"] for row in answer["tables"]["generators"]}
    assert moved == ({"gen:6-1": "bus:5", "gen:8-1": "bus:4"} if reduction == "ptdf" else {})


def test_the_shared_imbalance_moves_the_added_loads(ieee14: Any) -> None:
    alone = _run(ieee14, IEEE14_KEEP, reduction="ptdf_projected")
    shared = _run(ieee14, IEEE14_KEEP, reduction="ptdf_projected", share_slack=True)
    assert shared["converged"], shared["status"]
    p = [{row["key"]: row["p_mw"] for row in answer["tables"]["buses"]} for answer in (alone, shared)]
    # What is added stands for the same generation and load in both, at other buses.
    assert sum(p[1].values()) == pytest.approx(sum(p[0].values()), abs=1e-6)
    assert max(abs(p[1][key] - p[0][key]) for key in p[0]) > 0.1


def test_a_kept_bus_without_a_kept_neighbour_goes_with_a_ptdf_reduction(star: Any) -> None:
    answer = _run(star, ["bus:10", "bus:20", "bus:30"], reduction="ptdf")
    assert answer["summary"]["buses_after"] == 2
    assert any("bus:30" in note for note in answer["notes"])


@pytest.mark.parametrize(
    ("keep", "options", "message"),
    [
        (["bus:10", "bus:99"], {}, "bus:99"),
        (["bus:20"], {}, "reference bus.*bus:10"),
        (["bus:10", "bus:60"], {}, "bus:60"),
        (["bus:10"], {"share_slack": True}, "share_slack"),
        (["bus:10"], {"reduction": "ptdf"}, "no two of these"),
        (["bus:10", "bus:40"], {"reduction": "ptdf"}, None),
    ],
)
def test_refusals(star: Any, keep: list[str], options: dict[str, Any], message: str | None) -> None:
    if message is None:
        assert _run(star, keep, **options)["converged"]
        return
    with pytest.raises(ElementValidationError, match=message):
        _run(star, keep, **options)


def test_the_session_keeps_its_case(star: Any) -> None:
    before = (len(star.grid.buses), len(star.grid.get_branches()), len(star.grid.get_loads()))
    _run(star, ["bus:10", "bus:20"], reduction="di_shi")
    assert (len(star.grid.buses), len(star.grid.get_branches()), len(star.grid.get_loads())) == before
