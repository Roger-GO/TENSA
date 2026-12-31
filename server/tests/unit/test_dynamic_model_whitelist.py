"""Unit 15 — the R15 dynamic-model whitelist expansion.

Nine controller classes were added to ``_PARAMS_BY_MODEL`` /
``_CONTROLLER_MODEL_NAMES``, and eight more later for the example cases that use them (EXDC2,
ESST3A, TGOV1N, TG2 and the four models of a type-3 wind turbine). Their param metadata is
introspected from the real ANDES 2.0 model classes, so these tests assert the
static whitelist matches live andes (catching drift or transcription errors).

PSS/E names ST6BU / PSS2A have no ANDES class; they map to ANDES-native
siblings ESST1A / ST2CUT.
"""

from __future__ import annotations

import andes
import pytest
from andes.core.param import ExtParam

from tensa.core.wrapper import (
    _CONTROLLER_MODEL_NAMES,
    _PARAMS_BY_MODEL,
)
from tensa.engines.andes.references import reference_params

# The R15 set, using the ANDES-native names (ST6BU->ESST1A, PSS2A->ST2CUT).
NEW_MODELS = [
    "EXST1",
    "ESST1A",
    "GAST",
    "HYGOV",
    "IEESGO",
    "ST2CUT",
    "REGCP1",
    "REECA1",
    "REPCA1",
    # Held by the example cases: Kundur (EXDC2), IEEE 14 and WECC 179 (ESST3A), IEEE 39 (TGOV1N),
    # PJM 5-bus (TG2), IEEE 14 with a type-3 wind turbine (WTDTA1, WTARA1, WTPTA1, WTTQA1).
    "EXDC2",
    "ESST3A",
    "TGOV1N",
    "TG2",
    "WTDTA1",
    "WTARA1",
    "WTPTA1",
    "WTTQA1",
]


@pytest.fixture(scope="module")
def system() -> andes.System:
    return andes.System()


def _expected_param_names(model: str, system: andes.System) -> list[str]:
    """idx + name + every non-Ext input param except the ``u`` flag — the same
    selection the whitelist uses."""
    m = system.models[model]
    names = ["idx", "name"]
    for name, param in m.params.items():
        if name in ("idx", "name", "u") or isinstance(param, ExtParam):
            continue
        names.append(name)
    return names


@pytest.mark.parametrize("model", NEW_MODELS)
def test_model_registered_everywhere(model: str, system: andes.System) -> None:
    assert model in _PARAMS_BY_MODEL, f"{model} missing from _PARAMS_BY_MODEL"
    assert model in _CONTROLLER_MODEL_NAMES
    # Dependents-coverage invariant: a delete follows every reference the
    # model declares, so none of its devices is left naming one that is gone.
    followed = {p: t for (m, p), t in reference_params(system).items() if m == model}
    assert followed and all(target is not None for target in followed.values()), followed


@pytest.mark.parametrize("model", NEW_MODELS)
def test_idx_and_name_lead(model: str) -> None:
    metas = _PARAMS_BY_MODEL[model]
    assert len(metas) >= 3
    assert metas[0].name == "idx" and metas[0].kind == "string" and metas[0].required
    assert metas[1].name == "name" and metas[1].kind == "string" and metas[1].required


@pytest.mark.parametrize("model", NEW_MODELS)
def test_param_names_match_real_andes(model: str, system: andes.System) -> None:
    """The hand table's, in ANDES's order, then the ones the data file adds."""
    got = [p.name for p in _PARAMS_BY_MODEL[model]]
    expected = _expected_param_names(model, system)
    assert got[: len(expected)] == expected
    assert got[len(expected) :] == ["u"]


@pytest.mark.parametrize("model", NEW_MODELS)
def test_kinds_well_formed(model: str, system: andes.System) -> None:
    for p in _PARAMS_BY_MODEL[model]:
        assert p.kind in ("string", "number", "bus_idx", "syn_idx")
        # bus references render with the bus picker
        if p.name in ("bus", "bus1", "bus2"):
            assert p.kind == "bus_idx"
        # an exciter/governor's machine link renders with the machine picker
        if p.name == "syn":
            assert p.kind == "syn_idx"


def test_regcp1_bus_is_a_dependent_reference(system: andes.System) -> None:
    # REGCP1 attaches to a Bus directly, so deleting a Bus must surface it.
    assert reference_params(system)[("REGCP1", "bus")] == "ACNode"
