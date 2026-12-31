"""One reference bus for each connected part, in the studies where it is only a reference."""

from __future__ import annotations

from importlib import import_module
from typing import Any

import pytest

from tensa.core.session.calculate import _analysis_of
from tensa.engines.case_doc import CaseDocument
from tensa.engines.language.fill import fill
from tensa.engines.language.held import open_case
from tensa.engines.needs import refused_by, view_of
from tensa.engines.one_reference import with_one_reference
from tests.integration.test_units_that_take_power import _document


def _with_a_second_reference(size: float) -> CaseDocument:
    """The works between two grid connections. The one at bus 3 buys at the price of the first."""
    data: dict[str, Any] = _document()
    data["buses"].append({**data["buses"][0], "key": "bus:3", "number": 3, "name": "Second grid"})
    data["lines"].append(
        {**data["lines"][0], "key": "branch:2-3-1", "from": 2, "to": 3, "x_pu": 0.2}
    )
    second = {**data["generators"][0], "key": "gen:3-1", "bus": 3, "name": "Second"}
    second["op"] = {
        **second["op"],
        "p_min_mw": 0.0,
        "p_max_mw": size,
        "cost": {"kind": "polynomial", "coefficients": [40.0, 0.0]},
    }
    data["generators"].append(second)
    return CaseDocument.model_validate(data)


def test_the_reference_kept_has_the_largest_units() -> None:
    document, kept = with_one_reference(_with_a_second_reference(20.0))
    assert [bus.type for bus in document.buses] == ["ref", "pv", "pv"]
    assert kept == ["Grid (bus:1)"]
    document, kept = with_one_reference(_with_a_second_reference(60.0))
    assert [bus.type for bus in document.buses] == ["pv", "pv", "ref"]
    assert kept == ["Second grid (bus:3)"]


def test_a_case_with_one_reference_in_each_part_is_left_as_it_is() -> None:
    """Parts that are apart each need theirs, and a reference with no unit running holds nothing."""
    document = _with_a_second_reference(20.0)
    apart = document.model_copy(deep=True)
    apart.lines[1].in_service = False
    assert with_one_reference(apart) == (apart, [])
    idle = document.model_copy(deep=True)
    idle.generators[2].in_service = False
    assert with_one_reference(idle) == (idle, [])


@pytest.mark.parametrize("network_model", ["dc", "ac"])
@pytest.mark.parametrize("engine", ["pandapower", "veragrid"])
def test_a_dispatch_is_not_held_by_the_second_angle(engine: str, network_model: str) -> None:
    """Every unit at the limit its price sends it to, whatever angle that puts bus 3 at."""
    pytest.importorskip({"pandapower": "pandapower", "veragrid": "VeraGridEngine"}[engine])
    module = import_module(f"tensa.engines.{engine}.runtime")
    runtime = getattr(module, f"{engine}_runtime")()
    state = runtime.make_state(None, "test", None)
    document = _with_a_second_reference(20.0)
    exchange = {"document": document.model_dump(mode="json", by_alias=True)}
    runtime.dispatch(state, "load_exchange", exchange, None, None, None)
    asked = {"network_model": network_model}
    answer = runtime.dispatch(state, "run_opf", asked, None, None, None)
    given = {row["key"]: row["p_mw"] for row in answer["generators"]}
    # 25 + 20 MW made, 10 MW drawn and the rest sold; the lines have no resistance.
    assert given == pytest.approx({"gen:1-1": -35.0, "gen:2-1": 25.0, "gen:3-1": 20.0}, abs=1e-2)


@pytest.mark.parametrize("routine", ["pflow", "dcpf", "eig", "tds", "pflow_series", "contingency"])
def test_the_power_flow_of_sienna_asks_for_one_before_it_starts(routine: str) -> None:
    view = view_of(_with_a_second_reference(20.0))
    found = [one for one in refused_by(view, routine, "sienna") if one.id == "several-references"]
    (need,) = found
    assert "Keep Grid (bus:1)" in need.detail and "bus:3" in need.detail
    (place,) = need.places
    assert (place.key, place.field, place.now) == ("bus:3", "type", "ref")
    assert place.suggestion is not None and place.suggestion.value == "pv"
    # What is suggested can be sent, and it is all that is asked for.
    done = fill(open_case(view.document), {"bus:3": {"type": "pv"}}).document
    assert "several-references" not in [one.id for one in refused_by(view_of(done), routine, "sienna")]
    for engine in ("andes", "pandapower", "veragrid"):
        assert "several-references" not in [one.id for one in refused_by(view, routine, engine)]


@pytest.mark.parametrize("routine", ["opf", "uc", "matrices", "transfer_capacity", "short_circuit"])
def test_a_study_that_keeps_one_by_itself_asks_for_nothing(routine: str) -> None:
    view = view_of(_with_a_second_reference(20.0))
    assert "several-references" not in [one.id for one in refused_by(view, routine, "sienna")]


@pytest.mark.parametrize(
    ("op", "args", "routine"),
    [
        ("run_eig", {}, "eig"), ("run_pflow", {}, "pflow"), ("run_pflow", {"method": "dc"}, "dcpf"),
        ("run_routine", {"routine": "contingency"}, "contingency"), ("run_dispatch", {}, "opf"),
        ("list_keys", {}, None),
    ],
)  # fmt: skip
def test_every_run_is_known_by_its_analysis(op: str, args: dict[str, Any], routine: str | None) -> None:
    assert _analysis_of(op, args) == routine
