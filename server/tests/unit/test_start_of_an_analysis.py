"""``pflow`` of a request: the settings of the power flow an analysis starts from."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from tensa.api.routes.cpf import CpfQvRunRequest, CpfRunRequest
from tensa.api.routes.eig import EigRunRequest, EigSweepRequest
from tensa.api.routes.se import SeGenerateMeasurementsRequest
from tensa.api.schemas import TdsInitRequest, TdsRunRequest
from tensa.core.errors import PflowRequestError
from tensa.engines.arguments import arguments_for
from tensa.engines.capabilities import engine_capabilities
from tensa.engines.ops import ENGINE_NAMES
from tensa.engines.registry import engine_unavailable_reason

pytestmark = pytest.mark.unit

LIMITS = {"enforce_q_limits": True}


@pytest.mark.parametrize(
    ("body", "needed"),
    [
        (EigRunRequest, {}),
        (EigSweepRequest, {"model": "GENROU", "idx": "1", "param": "M", "values": [1.0]}),
        (CpfRunRequest, {}),
        (CpfQvRunRequest, {"bus_idx": "5"}),
        (SeGenerateMeasurementsRequest, {}),
        (TdsRunRequest, {"tf": 1.0}),
        (TdsInitRequest, {}),
    ],
)
def test_every_analysis_of_a_power_flow_takes_its_settings(
    body: type[BaseModel], needed: dict[str, Any]
) -> None:
    def start(**given: Any) -> Any:
        return body(**needed, **given).start()  # type: ignore[attr-defined]

    assert start() == start(pflow={}) == {}
    assert start(pflow={**LIMITS, "tolerance": 1e-8}) == {"pflow": {**LIMITS, "tolerance": 1e-8}}
    for wrong in ({"tolerance": -1.0}, {"engine": "andes"}, {"max_iter": 5}):
        with pytest.raises(ValidationError):
            start(pflow=wrong)


@pytest.mark.parametrize("op", ["run_eig", "run_tds", "init_tds"])
def test_the_method_goes_by_the_name_the_engine_has_for_it(op: str) -> None:
    given = {"pflow": {"method": "newton"}}
    assert arguments_for("andes", op, given) == {"pflow": {"method": "NR"}}
    assert arguments_for("sienna", op, given) == given


@pytest.mark.parametrize("method", ["dc", "ptdf-dc"])
def test_nothing_starts_from_a_dc_power_flow(method: str) -> None:
    with pytest.raises(PflowRequestError, match="no solution of the AC equations"):
        arguments_for("sienna", "run_eig", {"pflow": {"method": method}})


@pytest.mark.parametrize("op", ["run_eig", "run_tds"])
def test_an_engine_that_solves_it_for_itself_says_so(op: str) -> None:
    with pytest.raises(PflowRequestError, match="VeraGrid solves the power flow"):
        arguments_for("veragrid", op, {"pflow": LIMITS, "tf": 1.0})


_BODIES: dict[str, tuple[type[BaseModel], ...]] = {
    "eig": (EigRunRequest, EigSweepRequest),
    "tds": (TdsRunRequest, TdsInitRequest),
    "cpf": (CpfRunRequest, CpfQvRunRequest),
    "se": (SeGenerateMeasurementsRequest,),
}


@pytest.mark.parametrize("engine", ENGINE_NAMES)
def test_an_engine_lists_it_for_the_analyses_that_take_it(engine: str) -> None:
    """What ``GET /engines`` says is what the engine does with it."""
    if (reason := engine_unavailable_reason(engine)) is not None:
        pytest.skip(reason)
    listed = engine_capabilities(engine)
    for routine in set(listed["routines"]) & set(_BODIES):
        says = "pflow" in listed["routine_options"][routine]["fields"]
        assert says is (engine != "veragrid"), routine
        assert all("pflow" in body.model_fields for body in _BODIES[routine])
