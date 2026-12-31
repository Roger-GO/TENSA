"""What VeraGrid needs beside a dynamic model and the values it takes, held to VeraGrid itself."""

from __future__ import annotations

from itertools import product
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from tensa.core.errors import AndesAppError
from tensa.engines.case_doc import CaseDocument, DeviceRecord
from tensa.engines.language import kinds
from tensa.engines.veragrid import dynamics
from tensa.engines.veragrid.beside import (
    VALUES,
    Takes,
    constants_of,
    incomplete_units,
    lacking,
    needed_beside,
    roles,
)
from tests._dynamic_constants import KINDS
from tests._dynamic_kinds import FAULT, network, opened, simulate

pytest.importorskip("VeraGridEngine")

UNIT = "gen:2-1"


def _on_unit(document: CaseDocument) -> list[DeviceRecord]:
    """The devices of the unit under test: those the unit at bus 1 has not."""
    return [device for device in document.devices if not device.key.endswith(":1")]


def _without(document: CaseDocument, *left_out: str) -> CaseDocument:
    kept = [device for device in document.devices if device.key not in left_out]
    return document.model_copy(update={"devices": kept})


def _set(document: CaseDocument, kind: str, **values: float) -> CaseDocument:
    """``document`` with other values for the device of ``kind``, by TENSA's names of them."""
    devices = []
    for device in document.devices:
        if device.kind != kind:
            devices.append(device)
        elif device.values is None:
            devices.append(device.model_copy(update={"params": device.params | values}))
        else:
            row = list(device.values)
            for name, value in values.items():
                row[constants_of(kind).index(name)] = value
            devices.append(device.model_copy(update={"values": row}))
    return document.model_copy(update={"devices": devices})


@pytest.fixture
def reader_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    """VeraGrid's own reader, asked without the table."""
    monkeypatch.setattr(dynamics, "incomplete_units", lambda _document: {})


def _refused(document: CaseDocument) -> bool:
    keys = opened(document).keys
    assert keys is not None
    return UNIT in keys.left_out


def test_every_kind_on_a_unit_has_a_role() -> None:
    listed = {k for k in KINDS if "veragrid" in kinds()[k]["engines"] and kinds()[k]["group"] != "Motor"}
    assert roles().keys() == listed


@pytest.mark.parametrize("kind", ["REPCA1", "REPCAU1", "REECB1", "REECC1", "WTPTA1", "WTPTAU1", "WT3E1"])
def test_a_unit_without_one_of_its_models_is_refused_by_both_or_neither(
    kind: str, reader_alone: None
) -> None:
    document = network(kind)
    assert not incomplete_units(document)
    for device in _on_unit(document):
        less = _without(document, device.key)
        assert (UNIT in incomplete_units(less)) == _refused(less), device.kind


@pytest.mark.parametrize("kind", ["AC1C", "TGOV1", "IEEEST", "COMP", "MAXEX2", "UEL1"])
def test_a_control_without_its_machine_is_refused_by_both(kind: str, reader_alone: None) -> None:
    document = network(kind)
    devices = [
        device.model_copy(update={"refs": {"bus": "bus:2"}, "params": device.params | {"id": "1"}})
        if device.refs.get("syn")
        else device
        for device in document.devices
        if device.kind != "GENROU" or device.key.endswith(":1")
    ]
    less = document.model_copy(update={"devices": devices})
    assert "no synchronous machine" in incomplete_units(less)[UNIT].detail
    assert _refused(less)


def _cases() -> list[Any]:
    """Each row of the table for the first kind it is of, in a unit that has what asks for it."""
    found = []
    for at, row in enumerate(VALUES):
        kind = row.kinds[0]
        found.append(pytest.param(row, kind, id=f"{at}-{kind}-{row.names[0]}"))
    return found


def _unit_for(row: Takes, kind: str) -> tuple[CaseDocument, set[str]]:
    """A unit VeraGrid takes, with ``kind`` and what the row asks to be beside it."""
    if "plant control" in row.beside or "REECB1" in row.beside:
        if "REECB1" in (kind, *row.beside):
            return _solar_plant(), {"REECB1", "REPCA1"}
        return network("REPCA1"), {kind}
    return network("REPCA1" if kind == "REGCA1" else kind), {kind}


def _solar_plant() -> CaseDocument:
    """REGCA1, REECB1 and REPCA1 with values VeraGrid takes of them together."""
    small, plant = network("REECB1"), network("REPCA1")
    control = next(device for device in small.devices if device.kind == "REECB1")
    above = next(device for device in plant.devices if device.kind == "REPCA1")
    above = above.model_copy(update={"refs": {"ree": control.key}})
    whole = small.model_copy(update={"devices": [*small.devices, above]})
    whole = _set(whole, "REECB1", VFLAG=0, QFLAG=0, Kqp=0.0, Kqi=0.0, Kvp=0.0, Kvi=0.0)
    return _set(whole, "REPCA1", Ki=0.0, Kpg=0.0, Kig=0.0)


@pytest.mark.parametrize(("row", "kind"), _cases())
def test_a_value_the_table_does_not_take_veragrid_does_not_take_either(
    row: Takes, kind: str, reader_alone: None
) -> None:
    document, _here = _unit_for(row, kind)
    assert not incomplete_units(document)
    names = [name for name in row.names if name not in ("busr", "line")]
    if names != list(row.names):
        # A bus or a branch of another place is a reference and not a value.
        refs = {"busr": "bus:3"} if "busr" in row.names else {"line": "branch:1-2-1"}
        devices = [
            device.model_copy(update={"refs": device.refs | refs}) if device.kind == kind else device
            for device in document.devices
        ]
        other = document.model_copy(update={"devices": devices})
    else:
        tried = product((-1.0, 0.0, 1.0, 2.0, 5.0), repeat=len(names))
        bad = next(values for values in tried if not row.holds(*values) and set(values[1:]) <= {0.0, 1.0})
        other = _set(document, kind, **dict(zip(names, bad, strict=True)))
    said = incomplete_units(other)[UNIT]
    assert (kind, row.names[0]) in {(value.kind, value.name) for value in said.values}
    assert _refused(other)


def test_a_plant_control_beside_a_solar_control_is_run() -> None:
    """VeraGrid's reader knows it there by the name of another release only."""
    state = opened(_solar_plant())
    assert state.keys is not None and not state.keys.left_out
    _t, series = simulate(state, FAULT, until=1.0)
    voltage = series["voltage|bus:2"]
    assert voltage.min() < 0.95 and voltage[-1] == pytest.approx(voltage[0], abs=0.02)


def test_the_refusal_names_the_parameter_and_leaves_the_case_as_it_is() -> None:
    document = _set(_solar_plant(), "REECB1", VFLAG=1)
    control = next(device for device in document.devices if device.kind == "REECB1")
    del control.params["Kvp"]
    state = opened(document)
    with pytest.raises(AndesAppError) as refused:
        state.run_eig(load_model="impedance")
    text = str(refused.value)
    assert "REECB1 VFLAG = 1 (it takes 0 beside a plant control)" in text
    assert "REECB1 Kvp = 1 by default (it takes 0 where QFLAG is 0)" in text
    assert "ambiguous" not in text
    assert control.params["VFLAG"] == 1 and "Kvp" not in control.params


def _converter_alone() -> CaseDocument:
    document = network("REECB1")
    return _without(document, *(d.key for d in document.devices if d.kind == "REECB1"))


def test_a_converter_alone_runs_as_in_andes(tmp_path: Any) -> None:
    """Its current orders stay what they are in the power flow, in both."""
    pytest.importorskip("andes")
    from tensa.core.disturbance import FaultSpec
    from tensa.core.wrapper import Wrapper

    document, step = _converter_alone(), 1.0 / 240.0
    assert not incomplete_units(document)
    fault = {**FAULT, "x_pu": 5.0}
    state = opened(document)
    times, series = simulate(state, fault, until=1.0, step=step)
    assert state.run_eig(load_model="impedance")["mode_count"] > 0

    andes = Wrapper(workspace=tmp_path)
    andes.load_document(document)
    andes.add_disturbance(FaultSpec(bus_idx=3, tf=fault["t_on"], tc=fault["t_clear"], xf=5.0, rf=0.0))
    andes.run_pflow()
    andes.run_tds(tf=1.0, h=step)
    system = andes._ss
    assert system is not None
    apart = (times < 0.19) | (times > 0.35)
    for place, bus in enumerate(system.Bus.idx.v):
        theirs = np.interp(times[apart], system.dae.ts.t, system.dae.ts.y[:, system.Bus.v.a[place]])
        assert np.max(np.abs(theirs - series[f"voltage|bus:{bus}"][apart])) < 5e-5


def test_a_constant_no_equation_has_is_not_asked_of_the_case() -> None:
    document = _converter_alone()
    converter = next(device for device in document.devices if device.kind == "REGCA1")
    del converter.params["Accel"]
    state = opened(document)
    assert state.keys is not None and not state.keys.left_out
    assert any("no Accel" in note for note in state.keys.dynamics_notes)
    # One the case has is not touched, whatever it is.
    converter.params["Accel"] = 0.0
    assert "REGCA1 Accel = 0 (it takes" in incomplete_units(document)[UNIT].detail


def test_what_is_lacking_by_role() -> None:
    def unit(*names: str, **params: float) -> list[Any]:
        return [SimpleNamespace(kind=name, params=params) for name in names]

    (lack,) = lacking(unit("REGCA1", "REPCA1"))
    assert (lack.role, lack.asking) == ("electrical control", ("REPCA1",))
    assert {"REECA1", "REECB1", "REECC1"} <= set(lack.takes)
    assert [lack.role for lack in lacking(unit("REGCA1", "REECA1", PFLAG=1))] == ["turbine shaft"]
    # Of the electrical controls a turbine takes only the one that reads its speed.
    (lack,) = lacking(unit("REGCA1", "REECB1", "WTDTA1", "WTTQA1"))
    assert (lack.role, lack.takes) == ("electrical control", ("REECA1", "REECAU1"))
    assert not lacking(unit("REGCA1"))
    assert not lacking(unit("DERA1"))
    assert needed_beside("REPCA1").keys() == {"converter", "electrical control"}
    assert needed_beside("GENROU") == {} == needed_beside("REGCA1")
    assert needed_beside("WT3G1").keys() == {
        "type 3 electrical control", "type 3 turbine", "type 3 pitch control"
    }


def test_two_models_of_one_role_are_said() -> None:
    document = network("SEXS")
    first = next(device for device in document.devices if device.kind == "SEXS")
    second = first.model_copy(update={"key": "second"})
    document = document.model_copy(update={"devices": [*document.devices, second]})
    said = incomplete_units(document)[UNIT]
    assert "2 models of one role, exciter (SEXS, SEXS)" in said.detail
    assert not said.lacks and not said.values
    # A unit out of service is nothing to complete.
    off = [
        unit.model_copy(update={"in_service": False}) if unit.key == UNIT else unit
        for unit in document.generators
    ]
    assert not incomplete_units(document.model_copy(update={"generators": off}))
