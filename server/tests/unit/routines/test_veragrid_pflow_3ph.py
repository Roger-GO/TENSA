"""Tests of VeraGrid's three-phase power flow."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from tensa.core.errors import ElementValidationError
from tensa.engines.routines import compare_answers, run_routine
from tensa.engines.veragrid.runtime import veragrid_runtime
from tests._engines import need
from tests._exchange import document_exchange, loaded_state, make_exchange
from tests._unbalanced import SEQUENCE, fault_document, phase_voltages

need("veragrid")

_SHARES = [{"key": "load:31-1", "a": 0.5, "b": 0.3, "c": 0.2}]


def _document() -> dict[str, Any]:
    document = fault_document()
    document["transformers"][0]["b_pu"] = 0.05
    document["loads"] = [
        {"key": "load:31-1", "bus": 31, "id": "1", "p_mw": 60.0, "q_mvar": 20.0},
        {"key": "load:31-2", "bus": 31, "id": "2", "p_mw": 70.0, "q_mvar": 9.0,
         "in_service": False},
        {"key": "load:25-1", "bus": 25, "id": "1", "p_mw": 15.0, "q_mvar": 5.0},
    ]
    return document


def _run(state: Any, engine: str = "veragrid", **options: Any) -> dict[str, Any]:
    given = {**SEQUENCE, "load_shares": _SHARES, **options}
    return run_routine(engine, state, {"routine": "pflow_3ph", "options": given})


def _flow(state: Any) -> dict[str, Any]:
    answer: dict[str, Any] = veragrid_runtime().dispatch(
        state, "run_pflow", {"tolerance": 1e-10}, None, None, None
    )
    return answer


@pytest.fixture(scope="module")
def exchange(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    return document_exchange(tmp_path_factory.mktemp("phases"), _document())


@pytest.fixture(scope="module")
def state(exchange: dict[str, Any]) -> Any:
    return loaded_state("veragrid", exchange)


@pytest.mark.parametrize("connection", ["YNyn", "Dyn", "YNd", "Yy"])
def test_voltages_are_those_of_an_independent_solution(state: Any, connection: str) -> None:
    document = _document()
    options = {**SEQUENCE, "transformer_connection": connection}
    expected = phase_voltages(document, options, {"load:31-1": (0.5, 0.3, 0.2)})
    answer = _run(state, transformer_connection=connection)
    assert answer["converged"], answer["status"]
    rows = {row["key"]: row for row in answer["tables"]["buses"]}
    a = complex(-0.5, 3**0.5 / 2)
    for number, phases in expected.items():
        row = rows[f"bus:{number}"]
        got = [row["va_pu"], row["vb_pu"], row["vc_pu"]]
        # Both stop at a mismatch near 1e-9 pu, on impedances of about 0.1 pu.
        assert got == pytest.approx(list(abs(phases)), abs=1e-7), number
        positive = phases[0] + a * phases[1] + a**2 * phases[2]
        negative = phases[0] + a**2 * phases[1] + a * phases[2]
        assert row["unbalance_pct"] == pytest.approx(100 * abs(negative / positive), abs=1e-5)
    assert answer["summary"]["max_unbalance_pct"] == max(r["unbalance_pct"] for r in rows.values())
    assert answer["summary"]["max_unbalance_pct"] > 1.0


@pytest.mark.parametrize("connection", ["YNyn", "Dyn"])
@pytest.mark.parametrize("engine", ["veragrid", "pandapower"])
def test_a_phase_shift_turns_each_sequence_its_own_way(
    tmp_path: Path, engine: str, connection: str
) -> None:
    """The negative sequence back and the zero sequence not at all, which moves the phases."""
    pytest.importorskip("pandapower")
    document = _document()
    document["transformers"][0].update(b_pu=0.0, shift_deg=25.0)
    options = {**SEQUENCE, "transformer_connection": connection}
    shares = {"load:31-1": (0.5, 0.3, 0.2)}
    expected = phase_voltages(document, options, shares)
    unturned = copy.deepcopy(document)
    unturned["transformers"][0]["shift_deg"] = 0.0
    moved = phase_voltages(unturned, options, shares)
    assert max(float(abs(abs(expected[n]) - abs(moved[n])).max()) for n in expected) > 1e-3
    answer = _run(
        loaded_state(engine, document_exchange(tmp_path, document)), engine,
        transformer_connection=connection,
    )
    assert answer["converged"], answer["status"]
    rows = {row["key"]: row for row in answer["tables"]["buses"]}
    for number, phases in expected.items():
        row = rows[f"bus:{number}"]
        got = [row["va_pu"], row["vb_pu"], row["vc_pu"]]
        assert got == pytest.approx(list(abs(phases)), abs=2e-6), number


@pytest.mark.parametrize("without", [None, 1, 2], ids=["all", "second", "far"])
@pytest.mark.parametrize("connection", ["YNyn", "Dyn"])
def test_pandapower_gives_the_same(
    tmp_path: Path, connection: str, without: int | None
) -> None:
    """With every machine a path for the unbalance, and with one that has no reactance."""
    pytest.importorskip("pandapower")
    document = _document()
    document["transformers"][0]["b_pu"] = 0.0
    if without is not None:
        document["generators"][without]["x_subtransient_pu"] = None
    exchange = document_exchange(tmp_path, document)
    options = {"transformer_connection": connection}
    mine = _run(loaded_state("veragrid", exchange), **options)
    other = _run(loaded_state("pandapower", exchange), "pandapower", **options)
    if without is not None:
        for answer in (mine, other):
            assert any(
                "No reactance" in note and document["generators"][without]["key"] in note
                for note in answer["notes"]
            )
    compared = compare_answers(mine, other)
    assert not any(compared["only"].values()), compared["only"]
    assert compared["disagreements"] == []
    largest = {item["quantity"]: abs(item["largest"]) for item in compared["quantities"]}
    # pandapower's outer loop ends at 3e-8 pu.
    assert max(largest[f"buses.v{phase}_pu"] for phase in "abc") < 2e-6
    flows = [f"branches.p{phase}_mw" for phase in "abc"]
    flows += [f"branches.q{phase}_mvar" for phase in "abc"]
    assert max(largest[name] for name in flows) < 1e-3


@pytest.mark.parametrize("case", ["kundur/kundur_full.xlsx", "ieee39/ieee39_full.xlsx"])
def test_pandapower_gives_the_same_on_a_whole_system(tmp_path: Path, case: str) -> None:
    """Machines whose reactances are far apart, and loads near what pandapower can take."""
    pytest.importorskip("pandapower")
    exchange = make_exchange(tmp_path, case)
    options = {
        "transformer_connection": "YNyn", "transformer_x0_x1": 0.9,
        "machine_x2_x1": 1.0, "machine_x0_x1": 0.3,
        "load_shares": [
            {"key": exchange["document"]["loads"][0]["key"], "a": 0.4, "b": 0.35, "c": 0.25}
        ],
    }
    answers = [
        _run(loaded_state(engine, exchange), engine, **options)
        for engine in ("veragrid", "pandapower")
    ]
    assert [answer["status"] for answer in answers] == ["solved", "solved"]
    assert answers[0]["summary"]["max_unbalance_pct"] > 1.0
    compared = compare_answers(*answers)
    largest = {item["quantity"]: abs(item["largest"]) for item in compared["quantities"]}
    assert max(largest[f"buses.v{phase}_pu"] for phase in "abc") < 1e-5


def test_ieee14_balanced_is_the_ordinary_power_flow(tmp_path: Path) -> None:
    exchange = make_exchange(tmp_path, "ieee14/ieee14.raw", "ieee14/ieee14.dyr")
    state = loaded_state("veragrid", exchange)
    flow = _flow(state)
    third = 1.0 / 3.0
    key = exchange["document"]["loads"][0]["key"]
    even = [{"key": key, "a": third, "b": third, "c": third}]
    answer = _run(state, transformer_connection="Dyn", load_shares=even)
    assert answer["converged"], answer["status"]
    for row in answer["tables"]["buses"]:
        for phase in "abc":
            assert row[f"v{phase}_pu"] == pytest.approx(flow["bus_voltages"][row["key"]], abs=1e-7)
        assert row["unbalance_pct"] == pytest.approx(0.0, abs=1e-6)
    for row in answer["tables"]["branches"]:
        line = flow["line_flows"][row["key"]]
        for phase in "abc":
            assert 3.0 * row[f"p{phase}_mw"] == pytest.approx(line["p"], abs=1e-4), row["key"]
            assert 3.0 * row[f"q{phase}_mvar"] == pytest.approx(line["q"], abs=1e-4), row["key"]
    assert answer["summary"]["loss_mw"] == pytest.approx(flow["summary"]["loss_p"], abs=1e-4)


def test_a_mixed_load_keeps_its_make_up(tmp_path: Path) -> None:
    document = _document()
    document["loads"][0]["zip"] = {"p": [0.3, 0.4, 0.3], "q": [0.5, 0.2, 0.3]}
    state = loaded_state("veragrid", document_exchange(tmp_path, document))
    flow = _flow(state)
    third = 1.0 / 3.0
    answer = _run(state, load_shares=[{"key": "load:31-1", "a": third, "b": third, "c": third}])
    for row in answer["tables"]["buses"]:
        assert row["vb_pu"] == pytest.approx(flow["bus_voltages"][row["key"]], abs=1e-7)
    assert flow["bus_voltages"]["bus:31"] != pytest.approx(
        _flow(loaded_state("veragrid", document_exchange(tmp_path / "p", _document())))
        ["bus_voltages"]["bus:31"], abs=1e-6
    )


def test_a_part_that_nothing_feeds_has_no_voltages(tmp_path: Path) -> None:
    document = _document()
    document["buses"] += [
        {"key": "bus:50", "number": 50, "vn_kv": 110.0, "type": "pq"},
        {"key": "bus:51", "number": 51, "vn_kv": 110.0, "type": "pq"},
    ]
    document["lines"].append({**document["lines"][0], "key": "branch:50-51-1", "from": 50, "to": 51})
    state = loaded_state("veragrid", document_exchange(tmp_path, document))
    rows = {row["key"]: row for row in _run(state)["tables"]["buses"]}
    assert rows["bus:50"] == {
        "key": "bus:50", "va_pu": None, "vb_pu": None, "vc_pu": None, "unbalance_pct": None
    }
    assert rows["bus:31"]["va_pu"] is not None


def test_the_session_is_untouched(state: Any) -> None:
    before = _flow(state)["bus_voltages"]
    _run(state)
    assert _flow(state)["bus_voltages"] == before


def test_no_solution_is_an_answer(tmp_path: Path) -> None:
    document = _document()
    document["loads"][0].update(p_mw=9e3, q_mvar=9e3)
    answer = _run(loaded_state("veragrid", document_exchange(tmp_path, document)))
    assert answer["converged"] is False
    assert answer["status"]
    assert answer["tables"]["buses"] == []


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([{"key": "load:99-1", "a": 1.0, "b": 0.0, "c": 0.0}], "unknown load key 'load:99-1'"),
        ([{"key": "load:31-1", "a": 0.5, "b": 0.3, "c": 0.1}], "sum to 0.9, not 1"),
        ([*_SHARES, *_SHARES], "more than once"),
    ],
)
def test_shares_that_cannot_be_used_are_refused(
    state: Any, rows: list[dict[str, Any]], message: str
) -> None:
    with pytest.raises(ElementValidationError, match=message):
        _run(state, load_shares=rows)


def test_missing_sequence_data_are_refused(state: Any, tmp_path: Path) -> None:
    with pytest.raises(ElementValidationError, match="transformer_x0_x1 must be above 0"):
        _run(state, transformer_x0_x1=0.0)
    document = _document()
    for unit in document["generators"]:
        unit["x_subtransient_pu"] = None
    with pytest.raises(ElementValidationError, match="no generator in service has a subtransient"):
        _run(loaded_state("veragrid", document_exchange(tmp_path, document)))
