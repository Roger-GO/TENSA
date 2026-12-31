"""The constants TENSA converts for ANDES, against VeraGrid's own model of the same kind.

VeraGrid reads the PSS/E record, whose values are on the machine's base, and scales each block
itself. A system stated on the rating of the unit needs no factor in either program, so what the two
differ by there is the models. On another base they have to differ by the same: anything more is a
constant on the wrong base.

The machine is one both programs have the same equations for (no saturation, no armature resistance,
rated at the voltage of its bus). VeraGrid has no model of the forming converters and the motors, and
does not take a plant control or a wind turbine from a file of version 33.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from tensa.engines.andes.bases import QUANTITY
from tensa.engines.case_doc import CaseDocument
from tensa.engines.language.psse import write_records
from tests import _two_bases
from tests._two_bases import EXCITER, LOAD_DOWN, LOAD_UP, UNIT, Device, document, run
from tests.integration.test_andes_bases import _BRIDGE, _LEAD, _LEAD_2, _SIGNAL

pytest.importorskip("VeraGridEngine")
pytestmark = pytest.mark.integration

_RATING = 180.0
_UNTIL = 1.6
_STEPS = [
    {**LOAD_UP, "p_mw": 270.0, "q_mvar": 40.0},
    {**LOAD_DOWN, "t": 1.0, "p_mw": 215.0, "q_mvar": 40.0},
]  # fmt: skip
_SAME_MACHINE = {"S10": 0.0, "S12": 0.0, "ra": 0.0}
_MACHINE: Device = ("machine", "GENROU", _two_bases.MACHINE[2], {**_two_bases.MACHINE[3], "Vn": 20.0})


def _governor(kind: str, **params: Any) -> list[Device]:
    return [_MACHINE, EXCITER, ("governor", kind, {"syn": "machine"}, {"Tn": _RATING, **params})]


def _exciter(kind: str, **params: Any) -> list[Device]:
    return [_MACHINE, ("exciter", kind, {"syn": "machine"}, params)]


def _stabiliser(kind: str, **params: Any) -> list[Device]:
    governor = {"R": 0.05, "T1": 0.1, "T2": 1.0, "T3": 2.0, "VMAX": 1.2, "VMIN": 0.0, "Dt": 0.2}
    return [*_governor("TGOV1", **governor), ("pss", kind, {"avr": "exciter"}, {**params, **_SIGNAL})]


def _converter(**own: Any) -> list[Device]:
    """Only the injection of current with the voltage is on; the reference of the voltage is its start."""
    flags = {"PFFLAG": 0, "VFLAG": 0, "QFLAG": 0, "PFLAG": 0, "PQFLAG": 0, "Imax": 1.3, "Vref0": 0.0}
    loops = {"Kqp": 0.0, "Kqi": 0.0, "Kvp": 0.0, "Kvi": 0.0}
    injection = {"Kqv": 3.0, "Iqh1": 0.3, "Iql1": -0.3, "dbd1": -0.002, "dbd2": 0.002}
    base = {"Sn": _RATING, "Tg": 0.02, "Rrpwr": 10.0, "Accel": 1.0, "Khv": 0.0, "Lvplsw": 0}
    return [
        ("converter", "REGCA1", {"bus": "bus:1", "gen": UNIT}, {**base, **own}),
        ("control", "REECB1", {"reg": "converter"}, {**flags, **loops, **injection}),
    ]


#: The devices, and what the models of the two programs differ by, over how far each value moved.
_CASES: dict[str, tuple[list[Device], float]] = {
    "IEEEG1": (
        _governor("IEEEG1", K=20.0, T1=0.0, T2=0.0, T3=0.2, UO=0.03, UC=-0.04, PMAX=0.685, PMIN=0.65, T4=0.3, K1=0.3,
                  K2=0.0, T5=2.0, K3=0.7, K4=0.0, T6=0.4, K5=0.0, K6=0.0, T7=0.4, K7=0.0, K8=0.0), 5e-4,
    ),
    "IEESGO": (_governor("IEESGO", K1=12.0, T1=0.2, T2=0.05, T3=0.3, PMAX=0.685, PMIN=0.65), 5e-4),
    # The gate of ANDES closes on 1 / (r Tr), which it leaves out, so the two are taken to be 1.
    "HYGOV": (
        _governor("HYGOV", R=0.05, r=0.2, Tr=5.0, Tf=0.05, Tg=0.3, VELM=0.1, GMAX=0.9, GMIN=0.3, Tw=1.0, At=1.2,
                  Dt=0.5, qNL=0.08), 5e-2,
    ),
    "ESST3A": (
        _exciter("ESST3A", **_BRIDGE, KM=8.0, VMMAX=1.2, VMMIN=0.0, KA=20.0, TA=0.0, TB=10.0, TC=1.0, VRMAX=8.0,
                 VGMAX=6.0), 2e-3,
    ),
    "ESST4B": (
        _exciter("ESST4B", **_BRIDGE, KPR=4.0, KIR=2.0, VRMAX=1.5, VRMIN=-1.0, KPM=1.0, KIM=0.0, VMMAX=1.4,
                 VMMIN=-1.0, KG=0.0, TA=0.02), 5e-4,
    ),
    "IEEET3": (
        _exciter("IEEET3", KA=20.0, TA=0.05, VRMAX=9.0, VRMIN=-9.0, TE=0.5, KF=0.05, TF=1.0, KP=4.0, KI=1.0,
                 VBMAX=5.0, KE=1.0), 5e-4,
    ),
    "IEEEST": (_stabiliser("IEEEST", MODE=3, KS=0.4, **_LEAD), 5e-4),
    "ST2CUT": (_stabiliser("ST2CUT", MODE=3, MODE2=1, K1=0.3, K2=3.0, **_LEAD_2), 5e-4),
    "REECB1": (_converter(), 2e-2),
    "REGCA1": (_converter(Khv=0.7, Volim=1.0), 2e-2),
}  # fmt: skip


def _document(base: float, devices: list[Device]) -> CaseDocument:
    case = document(base, devices, _STEPS)
    for device in case.devices:
        if device.kind == "GENROU":
            device.params.update(_SAME_MACHINE)
    return case


def _of_veragrid(case: CaseDocument, folder: Path, rotors: bool) -> dict[str, Any]:
    import numpy as np

    from tensa.engines.veragrid.grid import build_grid
    from tensa.engines.veragrid.rms import run_tds

    records = folder / "records.dyr"
    records.write_text(write_records(case).text, encoding="utf-8")
    grid, keys, _ = build_grid({"document": case.model_dump(mode="json", by_alias=True), "dyr": str(records)})
    assert not keys.left_out
    steps = [{name: value for name, value in event.items() if name != "key"} for event in case.events]
    answer = run_tds(
        grid, keys, document=case, t_end=_UNTIL, step=_two_bases.STEP, disturbances=steps, load_model="power"
    )
    traces = answer["traces"]
    series = {one["name"]: np.array(one["values"]) for one in traces["variables"]}
    found = {"t": np.array(traces["t"]), "GENROU 0 Hz": series["rotor_speed|gen:4-1"] * 60.0}
    if rotors:
        found["GENROU 1 Hz"] = series["rotor_speed|gen:1-1"] * 60.0
    for bus, kv in ((1, 20.0), (2, 230.0), (3, 230.0)):
        found[f"V{bus} kV"] = series[f"voltage|bus:{bus}"] * kv
        found[f"angle {bus} deg"] = np.degrees(series[f"angle|bus:{bus}"] - series["angle|bus:4"])
    return found


def _apart(base: float, devices: list[Device], folder: Path) -> Mapping[str, float]:
    """How far the two programs are from each other, over how far each value moved in ANDES."""
    import numpy as np

    case = _document(base, devices)
    theirs = _of_veragrid(case, folder, rotors=devices[0][1] == "GENROU")
    ours = run(case, _UNTIL)
    t = theirs.pop("t")
    assert t[-1] == pytest.approx(_UNTIL, abs=2 * _two_bases.STEP)
    # The two write the instant of a step on different rows.
    away = np.min([np.abs(t - float(step["t"])) for step in _STEPS], axis=0) > 0.02
    return {
        name: float(np.max(np.abs(np.interp(t, ours.times, ours.values[name]) - values)[away]))
        / float(np.ptp(ours.values[name]))
        for name, values in theirs.items()
    }


@pytest.fixture(autouse=True)
def _a_finer_step(monkeypatch: pytest.MonkeyPatch) -> None:
    """The two integrate differently, which shows less at a smaller step."""
    monkeypatch.setattr(_two_bases, "STEP", 1 / 480)


@pytest.fixture
def _without_a_rotor(monkeypatch: pytest.MonkeyPatch) -> None:
    """TENSA's reader of VeraGrid's results asks every unit for a rotor; a converter has none."""
    from tensa.core.errors import AndesAppError
    from tensa.engines.veragrid import rms

    asked = rms._required_column

    def column(*args: Any) -> int:
        try:
            return asked(*args)
        except AndesAppError:
            return 0

    monkeypatch.setattr(rms, "_required_column", column)


@pytest.mark.usefixtures("_without_a_rotor")
@pytest.mark.parametrize("name", _CASES)
def test_the_base_adds_nothing_to_the_difference(name: str, tmp_path: Path) -> None:
    devices, models = _CASES[name]
    without_a_factor = _apart(_RATING, devices, tmp_path)
    assert max(without_a_factor.values()) < models, without_a_factor
    for quantity, difference in _apart(250.0, devices, tmp_path).items():
        assert difference == pytest.approx(without_a_factor[quantity], abs=2e-5), quantity


def test_a_constant_on_another_base_is_seen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    others = {key: quantity for key, quantity in QUANTITY.items() if key != ("ESST4B", "KI")}
    monkeypatch.setattr("tensa.engines.andes.bases.QUANTITY", others)
    devices, models = _CASES["ESST4B"]
    assert max(_apart(250.0, devices, tmp_path).values()) > 5 * models
