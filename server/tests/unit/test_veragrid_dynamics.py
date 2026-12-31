"""The dynamic models of a case in VeraGrid, made from the document's devices alone."""

from __future__ import annotations

from itertools import pairwise
from typing import Any

import numpy as np
import pytest

from tensa.engines.case_doc import CaseDocument
from tensa.engines.veragrid.rotor import rotor_of
from tests._dynamic_kinds import FAULT, models_with, network, opened, simulate

pytest.importorskip("VeraGridEngine")

UNIT = "gen:2-1"


def _unit(document: CaseDocument) -> Any:
    state = opened(document)
    assert state.keys is not None
    assert not state.keys.left_out
    return state.keys.generators[UNIT]


@pytest.mark.parametrize("kind", ["GENCLS", "GENROU", "GENROE", "GENSAL", "GENSAE", "GENTRA"])
def test_the_rotor_of_every_machine_is_found_from_its_equations(kind: str) -> None:
    pair = rotor_of(_unit(network(kind)))
    assert pair is not None
    assert len({variable.uid for variable in pair}) == 2


def test_a_converter_has_no_rotor() -> None:
    assert rotor_of(_unit(network("REGCA1"))) is None


@pytest.mark.parametrize("kind", ["AC6A", "ESAC6A", "SEXS"])
def test_a_unit_has_as_many_equations_as_unknowns(kind: str) -> None:
    blocks = _unit(network(kind)).rms_model.get_all_blocks()
    unknown = {v.uid for block in blocks for v in (*block.state_vars, *block.algebraic_vars)}
    assert sum(len(b.state_eqs) + len(b.algebraic_eqs) for b in blocks) == len(unknown)


def _with_models(*models: str) -> CaseDocument:
    """The network of the trials with ``models`` on the unit at bus 2."""
    devices = {
        device.kind: device
        for kind in models
        for device in network(kind).devices
        if device.refs.get("bus") == "bus:2"
        or any(str(ref).endswith((":2", ":3", ":4", ":5")) for ref in device.refs.values())
    }
    base = network(models[0])
    keys = {kind: f"{kind}:{20 + place}" for place, kind in enumerate(models)}
    chosen = []
    for above, kind in pairwise(("", *models)):
        device = devices[kind]
        refs = {
            name: keys[above] if above and name in ("syn", "avr") else ref
            for name, ref in device.refs.items()
        }
        chosen.append(device.model_copy(update={"key": keys[kind], "refs": refs}))
    kept = [device for device in base.devices if device.key.endswith(":1")]
    return base.model_copy(update={"devices": [*kept, *chosen]})


def test_a_salient_pole_unit_with_its_controls_runs_through_a_fault() -> None:
    document = _with_models("GENSAL", "ESAC6A", "PSS2A")
    assert [d.kind for d in document.devices] == ["GENROU", "GENSAL", "ESAC6A", "PSS2A"]
    _t, series = simulate(opened(document), FAULT, until=1.0)
    speed, angle = series[f"rotor_speed|{UNIT}"], series[f"rotor_angle|{UNIT}"]
    assert speed[0] == pytest.approx(1.0, abs=1e-9)
    assert 1e-3 < np.ptp(speed) < 0.05
    # The angle is the integral of the speed, so the two are a pair whatever they are called.
    slope = np.gradient(angle, 1.0 / 120.0)[40:]
    assert slope == pytest.approx(2.0 * np.pi * 60.0 * (speed[40:] - 1.0), abs=0.05)


@pytest.mark.parametrize("kind", ["GENTRA", "CSVGN1"])
def test_a_unit_starts_from_the_solved_power_flow(kind: str) -> None:
    """VeraGrid's templates of these give their terminals 1 pu and an example of power."""
    _t, series = simulate(opened(network(kind)), until=0.5)
    assert max(float(np.ptp(values)) for values in series.values()) < 1e-3


def test_a_fast_exciter_gets_through_a_fault() -> None:
    """Its signal moves by a hundred when the bus sags, more than bounded corrections reach."""
    assert "ESAC1A" in models_with("ESAC1A")
    _t, series = simulate(opened(network("ESAC1A")), FAULT, until=0.5)
    assert float(series["voltage|bus:2"].min()) < 0.8
    assert float(series["voltage|bus:2"][-1]) > 0.9
