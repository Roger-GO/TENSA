"""pandapower's studies in PowerModels, against the real Julia runtime.

Each study has a network of two or three buses whose answer is worked out in the test,
and a real case held to something this code did not compute: MATPOWER's published
optimum, or pandapower's own power flow at the dispatch found.
"""

from __future__ import annotations

import copy
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from tensa.engines.registry import routine_unavailable_reason
from tests._exchange import make_exchange
from tests._powermodels_cases import (
    braess,
    bus,
    case,
    line,
    load,
    open_case,
    study,
    table,
    two_units,
    unit,
)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.sienna,
    pytest.mark.skipif(
        routine_unavailable_reason("pandapower", "opf_aims") is not None,
        reason="the Julia environment TENSA ships is not available",
    ),
]

_AC = ("ac_polar", "ac_rectangular")
_LIMITS = {"v_min_pu": 0.94, "v_max_pu": 1.06}


@pytest.fixture(scope="module")
def ieee14(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    document: dict[str, Any] = make_exchange(
        tmp_path_factory.mktemp("case14"), "matpower/case14.m"
    )["document"]
    for record in document["buses"]:
        # The file has no base voltages. Its impedances are per unit, so one will do: the
        # 110 kV the document gives the windings of the transformers then.
        record["vn_kv"] = record["vn_kv"] or 110.0
    return document


def test_andes_solves_in_a_process_that_ran_a_study(tmp_path: Path) -> None:
    """The test process does both, in the order the files come in. In a process of its own here,
    since what was wrong ended the process (``tests/conftest.py``)."""
    code = (
        "import sys; from pathlib import Path; import tests.conftest;"
        "from tests._load_laws import modes, system;"
        "from tests._powermodels_cases import open_case, study, two_units;"
        "assert study(open_case(two_units()), 'opf_aims', aim='cost', formulation='dc')['converged'];"
        "print(len(modes('andes', system(), Path(sys.argv[1]), None)[0]))"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)],
        capture_output=True, text=True, check=False, cwd=Path(__file__).parents[2],
    )  # fmt: skip
    assert done.returncode == 0, done.stderr[-2000:]
    assert int(done.stdout.split()[-1]) > 0


# -- opf_aims -------------------------------------------------------------------------


def test_least_losses_with_the_dc_loss_equations() -> None:
    # Unit 2 is beside the load, so it gives its 60 MW and 40 MW must arrive over the
    # line: p - 0.01 p^2 = 0.4 pu at the sending end.
    state = open_case(two_units(second_max=60.0, r_pu=0.01))
    answer = study(state, "opf_aims", aim="losses", formulation="dc_losses")
    sent = 100.0 * (1.0 - math.sqrt(1.0 - 4 * 0.01 * 0.4)) / 0.02
    assert answer["converged"], answer
    assert table(answer, "generators")["gen:1-1"]["p_mw"] == pytest.approx(sent, abs=1e-3)
    assert table(answer, "generators")["gen:2-1"]["p_mw"] == pytest.approx(60.0, abs=1e-3)
    assert answer["summary"]["objective"] == pytest.approx(sent - 40.0, abs=1e-4)
    assert answer["summary"]["loss_mw"] == pytest.approx(sent - 40.0, abs=1e-4)


@pytest.mark.parametrize("formulation", ["dc", "dc_losses", *_AC, "lpac", "soc", "qc"])
@pytest.mark.parametrize("missing", ["q_min_mvar", "q_max_mvar"])
def test_a_reactive_limit_the_case_does_not_give_is_none(formulation: str, missing: str) -> None:
    # The load takes 60 MVAr and unit 2 may give or take 10, so unit 1 has to do the rest.
    def answer(**limits: Any) -> dict[str, Any]:
        given = two_units(None, r_pu=0.01)
        given["loads"][0]["q_mvar"] = 60.0 if missing == "q_max_mvar" else -60.0
        first, second = given["generators"]
        first.update(limits)
        second.update({"q_min_mvar": -10.0, "q_max_mvar": 10.0})
        return study(open_case(given), "opf_aims", aim="cost", formulation=formulation, **_LIMITS)

    free, wide = answer(**{missing: None}), answer(**{missing: -9000.0 if missing == "q_min_mvar" else 9000.0})
    assert free["converged"] and wide["converged"], free
    assert free["summary"]["objective"] == pytest.approx(wide["summary"]["objective"], abs=1e-4)
    if formulation in _AC:
        # The line, of 0.01 + j0.1, takes ten times its losses in MVAr.
        rest = 50.0 if missing == "q_max_mvar" else -50.0
        taken = 10.0 * free["summary"]["loss_mw"]
        given = table(free, "generators")["gen:1-1"]["q_mvar"]
        assert given == pytest.approx(rest + taken, abs=1e-3)


@pytest.mark.parametrize("formulation", ["dc", "dc_losses", *_AC, "lpac", "soc", "qc"])
def test_least_loading_is_the_flow_nothing_else_can_carry(formulation: str) -> None:
    # A lossless line rated 50 MVA. Unit 2 can give 20 of the 100 MW, so 80 MW come over the
    # line however it is dispatched: 160 %, past the rating, which is the aim and no limit.
    # With voltages the line also takes reactive power, least with both ends at 1.06 pu and
    # each giving half: V^2 (1 - cos d) / X at each end, where sin d = P X / V^2.
    v2, x = 1.06**2, 0.1
    reactive = v2 * (1.0 - math.cos(math.asin(0.8 * x / v2))) / x
    expected = 160.0 if formulation.startswith("dc") else 200.0 * math.hypot(0.8, reactive)
    state = open_case(two_units(second_max=20.0))
    limits = {} if formulation.startswith("dc") else _LIMITS
    answer = study(state, "opf_aims", aim="loading", formulation=formulation, **limits)
    assert answer["converged"], answer
    # The linear approximation of the cosine is off by a hundredth of a percent here.
    close = 0.01 if formulation == "lpac" else 1e-3
    assert answer["summary"]["objective"] == pytest.approx(expected, abs=close)
    assert answer["summary"]["max_loading_pct"] == pytest.approx(expected, abs=close)
    assert table(answer, "branches")["branch:1-2-1"]["p_mw"] == pytest.approx(80.0, abs=1e-3)


@pytest.mark.parametrize(
    ("rating", "first", "second", "aim"),
    # 30 + 50 MW are scheduled for a load of 100. Two equal changes are the least sum of
    # squares, 10^2 + 10^2; a rating of 35 MVA leaves 5 for the first and 15 for the second.
    [(50.0, 40.0, 60.0, 200.0), (35.0, 35.0, 65.0, 250.0)],
)
def test_least_change_of_the_schedule(rating: float, first: float, second: float, aim: float) -> None:
    document = two_units(rating)
    document["generators"][0]["p_mw"], document["generators"][1]["p_mw"] = 30.0, 50.0
    answer = study(open_case(document), "opf_aims", aim="redispatch", formulation="dc")
    units = table(answer, "generators")
    assert units["gen:1-1"]["p_mw"] == pytest.approx(first, abs=1e-3)
    assert units["gen:2-1"]["p_mw"] == pytest.approx(second, abs=1e-3)
    assert units["gen:2-1"]["change_mw"] == pytest.approx(second - 50.0, abs=1e-3)
    assert answer["summary"]["objective"] == pytest.approx(aim, abs=0.02)


@pytest.mark.parametrize("formulation", _AC)
def test_least_voltage_error_of_two_buses(formulation: str) -> None:
    # One unit, one line of X = 0.1 pu and a load of 100 MW + 50 MVAr. The voltage v1 the
    # unit holds fixes v2: with u = v2^2, u^2 + (2 Q X - v1^2) u + X^2 (P^2 + Q^2) = 0. The
    # best v1 is looked for on a grid of 1e-5 pu, which is what the tolerance is.
    def second(v1: float) -> float:
        b = 2 * 0.5 * 0.1 - v1 * v1
        return math.sqrt((-b + math.sqrt(b * b - 4 * 0.01 * 1.25)) / 2)

    grid = [0.9 + 1e-5 * step for step in range(20001)]
    best = min(grid, key=lambda v1: (v1 - 1.0) ** 2 + (second(v1) - 1.0) ** 2)
    document = case(
        [bus(1, "ref"), bus(2)], [line(1, 2)], [unit(1, 200.0)], [load(2, 100.0, 50.0)]
    )
    answer = study(open_case(document), "opf_aims", aim="voltage_error", formulation=formulation,
                   v_target_pu=1.0, v_min_pu=0.9, v_max_pu=1.1)
    voltages = table(answer, "buses")
    assert voltages["bus:1"]["v_pu"] == pytest.approx(best, abs=2e-5)
    assert voltages["bus:2"]["v_pu"] == pytest.approx(second(best), abs=2e-5)
    # With no voltage asked for, the unit's own set point is held, which it can do exactly.
    own = study(open_case(document), "opf_aims", aim="voltage_error", formulation=formulation,
                v_min_pu=0.9, v_max_pu=1.1)
    assert table(own, "buses")["bus:1"]["v_pu"] == pytest.approx(1.0, abs=1e-5)
    assert table(own, "buses")["bus:2"]["v_pu"] == pytest.approx(second(1.0), abs=1e-5)


@pytest.mark.parametrize("curve", ["polynomial", "piecewise"])
def test_least_cost_with_a_line_at_its_limit(curve: str) -> None:
    # 50 MW is what the line carries of the cheap unit: 50 x 10 + 50 x 20 = 1500 $/h.
    document = two_units(50.0)
    if curve == "piecewise":
        for generator, price in zip(document["generators"], (10.0, 20.0), strict=True):
            generator["op"]["cost"] = {"kind": "piecewise", "points": [[0.0, 0.0], [200.0, 200.0 * price]]}
    answer = study(open_case(document), "opf_aims", aim="cost", formulation="dc")
    assert answer["summary"]["objective"] == pytest.approx(1500.0, abs=1e-3)
    assert table(answer, "branches")["branch:1-2-1"] == {
        "key": "branch:1-2-1", "p_mw": pytest.approx(50.0), "loading_pct": pytest.approx(100.0),
        # The run on the engine fills it in, for every engine alike.
        "at_limit": None,
    }


@pytest.mark.parametrize(
    ("formulation", "cost"),
    # The optimum MATPOWER prints for its case14: 8081.53 $/h with the AC equations and
    # 7642.59 $/h with the DC ones.
    [("ac_polar", 8081.53), ("ac_rectangular", 8081.53), ("dc", 7642.59)],
)
def test_the_cost_of_ieee14_is_matpowers(ieee14: dict[str, Any], formulation: str, cost: float) -> None:
    limits = {} if formulation == "dc" else _LIMITS
    answer = study(open_case(ieee14), "opf_aims", aim="cost", formulation=formulation, **limits)
    assert answer["summary"]["objective"] == pytest.approx(cost, abs=0.02)


def _with_a_shift(document: dict[str, Any]) -> dict[str, Any]:
    """The case with charging and a phase shift on a transformer, which it has none of."""
    changed = copy.deepcopy(document)
    changed["transformers"][0]["shift_deg"] = 5.0
    changed["transformers"][0]["b_pu"] = 0.04
    return changed


@pytest.mark.parametrize("formulation", _AC)
def test_an_ac_answer_is_what_a_power_flow_of_its_dispatch_gives(
    ieee14: dict[str, Any], formulation: str
) -> None:
    import pandapower as pp

    state = open_case(_with_a_shift(ieee14))
    answer = study(state, "opf_aims", aim="losses", formulation=formulation, **_LIMITS)
    assert answer["converged"], answer
    found, units = table(answer, "buses"), table(answer, "generators")
    net = copy.deepcopy(state.built.net)
    for row in state.built.generators:
        at = f"bus:{row.bus}"
        element = getattr(net, row.table)
        if row.table == "ext_grid":
            element.at[row.index, "vm_pu"] = found[at]["v_pu"]
            element.at[row.index, "va_degree"] = found[at]["angle_deg"]
        else:
            element.at[row.index, "p_mw"] = units[row.key]["p_mw"]
            element.at[row.index, "vm_pu"] = found[at]["v_pu"]
    pp.runpp(net, calculate_voltage_angles=True, trafo_model="pi", numba=False, tolerance_mva=1e-8)
    for key, row in found.items():
        number = int(key.removeprefix("bus:"))
        assert row["v_pu"] == pytest.approx(net.res_bus.at[number, "vm_pu"], abs=1e-5), key
        assert row["angle_deg"] == pytest.approx(net.res_bus.at[number, "va_degree"], abs=1e-3), key
    assert answer["summary"]["loss_mw"] == pytest.approx(
        net.res_line.pl_mw.sum() + net.res_trafo.pl_mw.sum(), abs=1e-3
    )


def test_the_formulations_stand_in_their_order(ieee14: dict[str, Any]) -> None:
    state = open_case(ieee14)
    losses = {
        name: study(state, "opf_aims", aim="losses", formulation=name, **_LIMITS)["summary"]["objective"]
        for name in (*_AC, "soc", "qc")
    }
    assert losses["ac_rectangular"] == pytest.approx(losses["ac_polar"], abs=1e-3)
    # A relaxation of the AC equations can only do better, and qc is the tighter one.
    assert 0.0 < losses["soc"] <= losses["ac_polar"] + 1e-4
    assert losses["qc"] <= losses["ac_polar"] + 1e-4


def test_what_is_out_of_service_or_without_a_generator_is_left_out() -> None:
    document = two_units(50.0)
    document["buses"] += [bus(7), bus(9)]
    document["lines"] += [line(7, 9), line(1, 2, 50.0, "2", in_service=False)]
    document["loads"] += [load(2, 40.0, name="2", in_service=False), load(9, 5.0)]
    document["generators"].append(unit(2, 500.0, 1.0, "2", in_service=False))
    answer = study(open_case(document), "opf_aims", aim="cost", formulation="dc")
    assert answer["summary"]["objective"] == pytest.approx(1500.0, abs=1e-3)
    assert any("bus:7, bus:9" in note for note in answer["notes"])
    assert table(answer, "generators")["gen:2-2"]["p_mw"] == 0.0
    assert table(answer, "buses")["bus:9"] == {"key": "bus:9", "v_pu": None, "angle_deg": None}
    assert table(answer, "branches")["branch:1-2-2"]["loading_pct"] is None


@pytest.mark.parametrize("formulation", ["dc", "ac_polar"])
def test_a_dispatch_that_cannot_be_says_so(formulation: str) -> None:
    document = two_units(50.0, second_max=20.0)
    limits = {} if formulation == "dc" else _LIMITS
    answer = study(open_case(document), "opf_aims", aim="cost", formulation=formulation, **limits)
    assert answer["converged"] is False
    assert answer["status"] == "no dispatch keeps every limit of the case"
    assert answer["tables"]["generators"] == []


# -- switching ------------------------------------------------------------------------


def test_opening_a_line_frees_the_cheap_unit() -> None:
    # Equal reactances: 2/3 of what unit 1 sends goes over 1-3 and 1/3 of what unit 2 sends.
    # With 50 MVA on 1-3 and 100 MW to serve, 2/3 a + 1/3 (100 - a) = 50 gives a = 50, for
    # 50 x 10 + 50 x 50 = 3000 $/h. Open 1-3 and all 100 MW come from unit 1: 1000 $/h.
    state = open_case(braess())
    answer = study(state, "switching")
    assert answer["summary"] == {
        "cost_usd_h": pytest.approx(1000.0, abs=1e-2),
        "cost_all_closed_usd_h": pytest.approx(3000.0, abs=1e-2),
        "opened": 1,
        "proven": True,
    }
    rows = table(answer, "branches")
    assert [key for key, row in rows.items() if not row["closed"]] == ["branch:1-3-1"]
    assert rows["branch:1-2-1"]["p_mw"] == pytest.approx(100.0, abs=1e-3)
    assert rows["branch:1-3-1"]["p_mw"] == 0.0
    # Only the other two may open: that helps nobody, and the closed network stays.
    other = study(state, "switching", switchable=["branch:1-2-1", "branch:2-3-1"])
    assert other["summary"]["cost_usd_h"] == pytest.approx(3000.0, abs=1e-2)


def test_switching_where_the_closed_network_has_no_dispatch() -> None:
    # Without unit 2 the closed triangle puts 67 MW on the line rated 50.
    document = braess()
    document["generators"][1]["in_service"] = False
    answer = study(open_case(document), "switching")
    assert answer["summary"]["cost_all_closed_usd_h"] is None
    assert answer["summary"]["cost_usd_h"] == pytest.approx(1000.0, abs=1e-2)
    assert any("no cost with every branch closed" in note for note in answer["notes"])


def test_quadratic_costs_of_ieee14_reach_matpowers_optimum(ieee14: dict[str, Any]) -> None:
    # Nothing in the case is rated, so opening a branch gains nothing: 7642.59 $/h, the
    # optimum of the quadratic costs, which the solver sees through straight lines only.
    key = ieee14["lines"][0]["key"]
    answer = study(open_case(ieee14), "switching", switchable=[key])
    assert answer["summary"]["cost_all_closed_usd_h"] == pytest.approx(7642.59, abs=0.02)
    assert answer["summary"]["cost_usd_h"] == pytest.approx(7642.59, abs=0.02)
    assert answer["summary"]["proven"] is True


# -- expansion ------------------------------------------------------------------------


def _candidate(name: str, rate: float, capex: float, one: int = 1, other: int = 2) -> dict[str, Any]:
    return {"name": name, "from_key": f"bus:{one}", "to_key": f"bus:{other}", "r_pu": 0.0,
            "x_pu": 0.1, "b_pu": 0.0, "rate_mva": rate, "capex": capex}


def test_the_cheapest_candidate_that_can_carry_its_share() -> None:
    # 150 MW over a line rated 100. A second line of the same reactance takes half, 75 MW, which
    # "thin" (3 M$, 40 MVA) cannot carry, nor can it with "third" added (50 each).
    document = case([bus(1, "ref"), bus(2)], [line(1, 2, 100.0)], [unit(1, 300.0)], [load(2, 150.0)])
    state = open_case(document)
    offers = [_candidate("thin", 40.0, 3.0), _candidate("good", 100.0, 5.0), _candidate("dear", 200.0, 8.0)]
    answer = study(state, "expansion", candidates=offers)
    assert answer["summary"] == {"capex": pytest.approx(5.0), "built": 1, "proven": True}
    rows = table(answer, "candidates", "name")
    assert [name for name, row in rows.items() if row["built"]] == ["good"]
    assert rows["good"]["p_mw"] == pytest.approx(75.0, abs=1e-3)
    assert rows["good"]["loading_pct"] == pytest.approx(75.0, abs=1e-3)
    thin = {"name": "thin", "built": False, "p_mw": 0.0, "loading_pct": None, "at_limit": None}
    assert rows["thin"] == thin
    assert table(answer, "branches")["branch:1-2-1"]["p_mw"] == pytest.approx(75.0, abs=1e-3)
    none = study(state, "expansion", candidates=offers[:1])
    assert none["converged"] is False
    assert "whichever of the candidates" in none["status"]


def test_a_bus_only_a_candidate_reaches_is_supplied_by_it() -> None:
    document = case(
        [bus(1, "ref"), bus(2), bus(30)], [line(1, 2, 100.0)], [unit(1, 300.0)],
        [load(2, 50.0), load(30, 20.0)],
    )
    offers = [_candidate("a", 60.0, 4.0, 2, 30), _candidate("b", 60.0, 6.0, 1, 30)]
    answer = study(open_case(document), "expansion", candidates=offers)
    assert answer["summary"]["capex"] == pytest.approx(4.0)
    assert table(answer, "candidates", "name")["a"]["p_mw"] == pytest.approx(20.0, abs=1e-3)
    assert table(answer, "branches")["branch:1-2-1"]["p_mw"] == pytest.approx(70.0, abs=1e-3)


# -- storage_dispatch -----------------------------------------------------------------


@pytest.mark.parametrize(("step_min", "hours"), [(60.0, 1.0), (30.0, 0.5)])
def test_storage_moves_cheap_energy_to_the_peak(step_min: float, hours: float) -> None:
    # 50 MW, then 150 MW, from 100 MW at 10 $/MWh and 100 MW at 50 $/MWh. Without storage
    # 500 + (1000 + 2500) = 4000 $ an hour each. With 20 MW at 90 % each way it draws 20 MW
    # first (200 $), holds 18 for each hour, and gives 16.2 MW, which saves 16.2 x 50 = 810 $.
    document = case(
        [bus(1, "ref"), bus(2, "pv")], [line(1, 2, 500.0)],
        [unit(1, 100.0, 10.0), unit(2, 100.0, 50.0)], [load(2, 100.0)],
    )
    battery = {"name": "battery", "bus": "bus:2", "p_max_mw": 20.0, "energy_mwh": 40.0,
               "start_pct": 0.0, "efficiency_pct": 90.0}
    answer = study(open_case(document), "storage_dispatch", load_profile=[0.5, 1.5],
                   step_min=step_min, storage=[battery])
    assert answer["summary"]["cost_without_usd"] == pytest.approx(4000.0 * hours, abs=1e-2)
    assert answer["summary"]["cost_usd"] == pytest.approx(3390.0 * hours, abs=1e-2)
    first, second = answer["tables"]["storage"]
    assert (first["p_mw"], second["p_mw"]) == (pytest.approx(-20.0, abs=1e-3), pytest.approx(16.2, abs=1e-3))
    assert first["energy_mwh"] == pytest.approx(18.0 * hours, abs=1e-3)
    assert second["energy_mwh"] == pytest.approx(0.0, abs=1e-3)
    curves = answer["curves"]["dispatch"]
    assert curves["x"] == [0.0, hours]
    assert curves["lines"]["gen:1-1"] == [pytest.approx(70.0, abs=1e-3), pytest.approx(100.0, abs=1e-3)]
    assert curves["lines"]["battery"][1] == pytest.approx(16.2, abs=1e-3)


def test_storage_gives_back_what_it_started_with() -> None:
    # A flat profile gives it nothing to move, and its first charge is not for sale.
    document = case([bus(1, "ref"), bus(2)], [line(1, 2)], [unit(1, 100.0, 10.0)], [load(2, 50.0)])
    battery = {"name": "battery", "bus": "bus:2", "p_max_mw": 20.0, "energy_mwh": 40.0,
               "start_pct": 50.0, "efficiency_pct": 100.0}
    answer = study(open_case(document), "storage_dispatch", load_profile=[1.0, 1.0], storage=[battery])
    assert answer["summary"]["cost_usd"] == pytest.approx(1000.0, abs=1e-2)
    assert answer["tables"]["storage"][-1]["energy_mwh"] == pytest.approx(20.0, abs=1e-3)
