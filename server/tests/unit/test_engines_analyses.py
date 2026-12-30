"""The analysis table and its case-document readiness rules."""

from __future__ import annotations

import pytest

from tensa.engines import registry
from tensa.engines.analyses import ANALYSES, ENGINE_OPTIONS, analysis, readiness
from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    DynamicRecord,
    GeneratorRecord,
    LineRecord,
)
from tensa.engines.ops import ENGINE_OPS
from tensa.engines.registry import routine_unavailable_reason

_ROUTINE_OPS = {
    "pflow": "run_pflow",
    "dcpf": "run_dcpf",
    "eig": "run_eig",
    "tds": "run_tds",
    "opf": "run_opf",
    "short_circuit": "run_short_circuit",
    "matrices": "network_matrix",
}


def _case(*, machine: bool = False, costs: bool = False) -> CaseDocument:
    operation = (
        {
            "p_min_mw": 0.0,
            "p_max_mw": 100.0,
            "cost": {"kind": "polynomial", "coefficients": [0.0, 20.0, 0.01]},
        }
        if costs
        else None
    )
    generator = GeneratorRecord.model_validate(
        {
            "key": "gen:1-1",
            "bus": 1,
            "id": "1",
            "p_mw": 50.0,
            "op": operation,
        }
    )
    dynamics = (
        [
            DynamicRecord(
                key="gen:1-1/machine",
                unit="gen:1-1",
                role="machine",
                model="GENCLS",
            )
        ]
        if machine
        else []
    )
    return CaseDocument(
        name="static",
        base_mva=100.0,
        buses=[BusRecord(key="bus:1", number=1, type="ref")],
        generators=[generator],
        dynamics=dynamics,
    )


def test_every_engine_of_every_row_has_the_worker_op() -> None:
    for row in ANALYSES:
        for engine in row.engines:
            # Sienna runs DC power flow through run_pflow with its dc method,
            # and optimal power flow through run_dispatch. The analysis engines
            # expose run_dcpf and run_opf as separate worker ops.
            op = "run_routine" if row.study else _ROUTINE_OPS[row.routine]
            if row.routine == "dcpf" and engine == "sienna":
                op = "run_pflow"
            elif row.routine == "opf" and engine == "sienna":
                op = "run_dispatch"
            assert op in ENGINE_OPS[engine], (row.routine, engine, op)


def test_a_bare_bus_is_ready_for_nothing_and_says_why() -> None:
    document = CaseDocument(
        name="bare",
        base_mva=100.0,
        buses=[BusRecord(key="bus:1", number=1, type="pq")],
    )
    rows = readiness(document)
    assert len(rows) == len(ANALYSES)
    # The diagnosis of a case is what a case that lacks something is for.
    assert [row.routine for row in rows if row.ready] == ["diagnostic"]
    # It is made on the engine's own network, which has to have a base for its per-unit values.
    unbased = {row.routine: row for row in readiness(document.model_copy(update={"base_mva": None}))}
    assert [item.id for item in unbased["diagnostic"].missing] == ["system-base"]
    for row in rows:
        if row.ready:
            continue
        assert row.missing
        assert row.missing[0].need == "network"
        assert "bare bus" in row.missing[0].detail


def test_a_static_case_has_power_flow_but_not_eigenvalues() -> None:
    rows = {row.routine: row for row in readiness(_case())}
    assert rows["pflow"].ready
    assert rows["pflow"].missing == ()
    assert not rows["eig"].ready
    assert [item.need for item in rows["eig"].missing] == ["dynamics"]


def test_a_reference_bus_whose_unit_is_off_holds_nothing() -> None:
    document = _case()
    second = document.generators[0].model_copy(update={"key": "gen:2-1", "bus": 2})
    document.buses = [
        BusRecord(key="bus:1", number=1, type="ref"),
        BusRecord(key="bus:2", number=2, type="pv"),
    ]
    document.generators = [document.generators[0].model_copy(update={"in_service": False}), second]
    rows = {row.routine: row for row in readiness(document)}
    assert not rows["pflow"].ready
    assert "bus:1" in rows["pflow"].missing[0].detail
    assert "in service" in rows["pflow"].missing[0].detail
    # What only reads the case has no use for a reference.
    assert rows["topology"].ready and rows["matrices"].ready
    document.buses[0] = BusRecord(key="bus:1", number=1, type="pv")
    detail = {row.routine: row for row in readiness(document)}["pflow"].missing[0].detail
    assert "no reference bus" in detail


def test_a_case_with_a_machine_is_ready_for_eigenvalues() -> None:
    rows = {row.routine: row for row in readiness(_case(machine=True))}
    assert rows["eig"].ready
    assert rows["tds"].ready


def test_costs_missing_on_one_generator_names_that_generator() -> None:
    row = analysis("opf")
    assert row.needs == ("network", "costs")
    result = {item.routine: item for item in readiness(_case(costs=False))}["opf"]
    assert not result.ready
    costs = [item for item in result.missing if item.need == "costs"]
    assert len(costs) == 1
    assert "gen:1-1" in costs[0].detail
    # The limits are told apart: an expansion or a loss minimum waits for them and for no cost.
    assert [item.need for item in result.missing] == ["costs", "limits"]
    assert "gen:1-1" in result.missing[1].detail
    complete = {item.routine: item for item in readiness(_case(costs=True))}["opf"]
    assert complete.ready


def test_many_generators_without_costs_are_counted_and_not_all_named() -> None:
    document = _case()
    first = document.generators[0]
    document.generators = [
        first.model_copy(update={"key": f"gen:1-{n}", "id": str(n)}) for n in range(1, 9)
    ]
    row = {item.routine: item for item in readiness(document)}["opf"]
    assert "gen:1-5 and 3 more" in row.missing[0].detail


def test_a_limit_study_needs_a_rating_and_a_transfer_needs_two_areas() -> None:
    def case(rate: float | None, areas: tuple[int | None, int | None]) -> dict[str, list[str]]:
        document = _case()
        document.buses = [
            BusRecord(key=f"bus:{n}", number=n, type="ref" if n == 1 else "pq", area=area)
            for n, area in enumerate(areas, start=1)
        ]
        # What is moved is the output of generators, so the second area has one as well.
        document.generators = [
            document.generators[0],
            document.generators[0].model_copy(update={"key": "gen:2-1", "bus": 2}),
        ]
        document.lines = [
            LineRecord.model_validate(
                {"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "x_pu": 0.1, "rate_a_mva": rate}
            )
        ]
        return {row.routine: [m.need for m in row.missing] for row in readiness(document)}

    assert case(100.0, (1, 2))["transfer_capacity"] == []
    assert case(0.0, (1, 2))["transfer_capacity"] == ["ratings"]
    assert case(None, (1, 1))["transfer_capacity"] == ["ratings", "areas"]
    assert case(100.0, (1, None))["transfer_capacity"] == ["areas"]
    assert case(100.0, (1, 1))["contingency"] == []


def test_the_options_of_one_engine_belong_to_a_routine_it_has() -> None:
    for (engine, routine), options in ENGINE_OPTIONS.items():
        row = analysis(routine)
        assert engine in row.engines
        shared = {option.name for option in row.options}
        assert not shared & {option.name for option in options}
        for option in options:
            assert option.kind != "choice" or option.default in option.choices


def test_what_a_study_needs_beside_its_engine_is_data_with_an_install_hint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tensa.engines.sienna import environment

    in_julia = {item.routine for item in ANALYSES if item.requires}
    assert in_julia == {"opf_aims", "switching", "expansion", "storage_dispatch"}
    for item in ANALYSES:
        assert set(item.requires) <= set(item.engines)
        assert set(item.requires.values()) <= {"julia"}
    monkeypatch.setattr(registry, "engine_unavailable_reason", lambda name: None)
    monkeypatch.setattr(environment, "sienna_unavailable_reason", lambda: "run: tensa warm-cache")
    reason = routine_unavailable_reason("pandapower", "switching")
    assert reason is not None
    assert reason.startswith("Optimal transmission switching with pandapower runs on Julia")
    assert "not available" not in reason
    assert reason.endswith("run: tensa warm-cache")
    # The same engine's other studies need no Julia, and with Julia there these go too.
    assert routine_unavailable_reason("pandapower", "topology") is None
    monkeypatch.setattr(environment, "sienna_unavailable_reason", lambda: None)
    assert routine_unavailable_reason("pandapower", "switching") is None


def test_an_engine_that_cannot_start_says_so_for_every_analysis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(registry, "engine_unavailable_reason", lambda name: f"no {name}")
    assert routine_unavailable_reason("pandapower", "switching") == "no pandapower"
    with pytest.raises(ValueError, match="is not an analysis of andes"):
        routine_unavailable_reason("andes", "switching")
