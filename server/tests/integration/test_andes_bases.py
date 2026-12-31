"""ANDES gets every constant on the base it uses it on.

The base a system is stated on is arithmetic: restated on another one, with the ratings and what is
per unit of them left alone, it is the same system and has to answer the same in MW, kV and Hz.
Each case here is a machine or a converter with the control in question, driven far enough for the
limits it names to act, run on 100 and on 250 MVA (``tests/_two_bases.py``).
"""

from __future__ import annotations

import contextlib
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import pytest

from tensa.engines.andes.bases import QUANTITY
from tests._two_bases import DIP, EXCITER, LOAD_DOWN, LOAD_UP, MACHINE, UNIT, Device, document, run

pytestmark = pytest.mark.integration

#: What is left between the two runs, over how far each value moved. The equations are solved to
#: 1e-9 of the system base, which is not the same power on the two.
_SAME = 2e-5

_SLIGHTLY_DOWN = {**LOAD_DOWN, "p_mw": 215.0, "q_mvar": 40.0}
#: A dip a converter without a stiff current control rides through.
_SAG = {**DIP, "x_ohm": 90.0}


@dataclass(frozen=True)
class Case:
    """``limits`` are those the run has to come to for the case to show what it is for."""

    devices: tuple[Device, ...]
    events: tuple[Mapping[str, Any], ...]
    until: float
    limits: frozenset[str] = frozenset()


def _case(devices: list[Device], events: list[Mapping[str, Any]], until: float, *limits: str) -> Case:
    return Case(tuple(devices), tuple(events), until, frozenset(limits))


def _governor(kind: str, *limits: str, **params: Any) -> Case:
    """The turbine is rated for less than the machine."""
    governor: Device = ("governor", kind, {"syn": "machine"}, {"Tn": 150.0, **params})
    return _case([MACHINE, EXCITER, governor], [_SLIGHTLY_DOWN, {**LOAD_UP, "t": 1.0}], 3.5, *limits)


def _exciter(kind: str, *limits: str, **params: Any) -> Case:
    return _case([MACHINE, ("exciter", kind, {"syn": "machine"}, params)], [DIP], 1.5, *limits)


def _stabiliser(kind: str, *limits: str, **params: Any) -> Case:
    """The governor is there for the mechanical power to move, which is what mode 4 looks at."""
    governor: Device = (
        "governor", "TGOV1", {"syn": "machine"},
        {"Tn": 150.0, "R": 0.05, "T1": 0.1, "T2": 1.0, "T3": 2.0, "VMAX": 1.2, "VMIN": 0.0, "Dt": 0.2},
    )  # fmt: skip
    stabiliser: Device = ("pss", kind, {"avr": "exciter"}, params)
    return _case([MACHINE, EXCITER, governor, stabiliser], [LOAD_UP], 2.0, *limits)


def _motor(kind: str, **params: Any) -> Case:
    torque = {"c1": 0.3, "c2": 0.2, "c3": 0.3}
    motor: Device = ("motor", kind, {"bus": "bus:3"}, {"Sn": 60.0, "Vn": 220.0, "Hm": 1.0, **torque, **params})
    return _case([MACHINE, EXCITER, motor], [DIP], 1.5)


_UNIT = {"bus": "bus:1", "gen": UNIT}


def _converter(
    events: list[Mapping[str, Any]],
    until: float,
    *limits: str,
    kind: str = "REGCA1",
    control: str = "REECA1",
    own: Mapping[str, Any] | None = None,
    electrical: Mapping[str, Any] | None = None,
    plant: Mapping[str, Any] | None = None,
    more: tuple[Device, ...] = (),
) -> Case:
    refs = {"reg": "converter"} | ({"sg": "other"} if control == "REECA1G" else {})
    # Rates that no fault here comes to, for a case that is about something else.
    fast = {"Rrpwr": 500.0, "Iqrmax": 50.0, "Iqrmin": -50.0}
    flags = {"PFFLAG": 0, "VFLAG": 1, "QFLAG": 0, "PFLAG": 0, "PQFLAG": 0, "Imax": 1.3}
    devices: list[Device] = [
        ("converter", kind, _UNIT, {"Sn": 180.0, "Tg": 0.02, **fast, **(own or {})}),
        ("control", control, refs, {**flags, **(electrical or {})}),
    ]
    if plant is not None:
        choice = {"VCFlag": 0, "RefFlag": 0, "Fflag": 0, "PLflag": 1}
        plant_refs = {"ree": "control", "line": "branch:1-2-1"}
        devices.append(("plant", "REPCA1", plant_refs, {**choice, **plant}))
    return _case([*devices, *more], events, until, *limits)


def _forming(kind: str, events: list[Mapping[str, Any]], until: float, *limits: str, **params: Any) -> Case:
    more: list[Device] = []
    refs = dict(_UNIT)
    if kind == "REGF2":
        more = [("pll", "PLL2", {"bus": "bus:1"}, {"Kp": 10.0, "Ki": 50.0})]
        refs["pll"] = "pll"
    return _case([("converter", kind, refs, {"Sn": 180.0, **params}), *more], events, until, *limits)


def _wind(*limits: str, drive: str = "WTDTA1", tflag: int | None = None, pitch: bool = True) -> Case:
    shaft = {"WTDTA1": {"H": 4.6, "Htfrac": 0.85, "Freq1": 1.5, "Dshaft": 1.5}, "WTDS": {"H": 4.0, "D": 1.5}}
    more: list[Device] = [("drive", drive, {"ree": "control"}, shaft[drive])]
    if pitch:
        more += [
            ("blades", "WTARA1", {"rego": "drive"}, {"Ka": 0.02, "theta0": 0.0}),
            ("pitch", "WTPTA1", {"rea": "blades"},
             {"Kiw": 20.0, "Kpw": 60.0, "Kic": 60.0, "Kpc": 40.0, "Kcc": 3.0, "Tp": 0.1,
              "thmax": 30.0, "thmin": -5.0, "dthmax": 20.0, "dthmin": -20.0}),
        ]  # fmt: skip
    if tflag is not None:
        more.append(
            ("torque", "WTTQA1", {"rep": "pitch"},
             {"Tflag": tflag, "Kip": 1.0, "Kpp": 2.0, "Tp": 0.05, "Twref": 5.0, "Temax": 1.2, "Temin": 0.0,
              "Tn": 180.0})
        )  # fmt: skip
    return _converter([DIP], 1.5, *limits, electrical={"PFLAG": 1}, more=tuple(more))


_LEAD = {
    "A1": 0.0, "A2": 0.0, "A3": 0.0, "A4": 0.0, "A5": 0.0, "A6": 0.0,
    "T1": 0.2, "T2": 0.05, "T3": 0.2, "T4": 0.05, "T5": 3.0, "T6": 3.0,
}  # fmt: skip
_LEAD_2 = {
    "T1": 0.02, "T2": 0.02, "T3": 2.0, "T4": 2.0, "T5": 0.2, "T6": 0.05, "T7": 0.1, "T8": 0.05, "T9": 0.1, "T10": 0.1,
}  # fmt: skip
_SIGNAL = {"LSMAX": 0.05, "LSMIN": -0.05}
_BRIDGE = {"KP": 4.0, "KI": 0.8, "XL": 0.09, "KC": 0.1, "VBMAX": 5.0, "THETAP": 10.0}
_HYDRO = {"Tr": 5.0, "Tf": 0.05, "Tg": 0.3, "VELM": 0.03, "Tw": 1.0, "At": 1.2, "Dt": 0.5, "qNL": 0.08}
_GATE = {"R": 0.05, "r": 0.4, "GMAX": 0.749, "GMIN": 0.735}
#: ANDES's first loop starts at zero whatever the voltage, so its limits are those of a deviation.
_LOOPS = {
    "QFLAG": 1, "VFLAG": 1, "PFFLAG": 1, "Kqp": 0.4, "Kqi": 3.0, "Kvp": 2.0, "Kvi": 20.0, "VMAX": 0.1, "VMIN": -0.1,
}  # fmt: skip
_LOW_VOLTAGE = {
    "Lvpl1": 1.1, "Brkpt": 0.9, "Zerox": 0.4, "Volim": 1.0, "Khv": 0.3, "Rrpwr": 2.0, "Iqrmax": 5.0, "Iqrmin": -5.0,
}  # fmt: skip
_VOLTAGE_CONTROL = {"QFLAG": 1, "VFLAG": 0, "PFFLAG": 0, "Kvp": 2.0, "Kvi": 10.0}
_ERROR = {"emax": 0.01, "emin": -0.003, "dbd1": -0.001, "dbd2": 0.001}
_DROOP = {
    "Fflag": 1, "Kp": 0.3, "Ki": 2.0, "Kpg": 0.5, "Kig": 1.0, "Ddn": 20.0, "Dup": 20.0, "fdbd1": -0.0002,
    "fdbd2": 0.0002, "femax": 0.04, "femin": -0.04,
}  # fmt: skip
_SWING = {
    "M": 6.0, "D": 1.0, "kw": 20.0, "kv": 0.2, "xs": 0.2, "Kpvd": 2.0, "Kivd": 1.0, "Kpvq": 2.0, "Kivq": 1.0,
}  # fmt: skip
_FORMING = {"wdrp": 0.03, "Qdrp": 0.05, "KPi": 0.5, "KIi": 20.0, "KPv": 3.0, "KIv": 10.0}
_DER = {"Sn": 180.0, "ialim": 0.8, "qmx": 0.4, "qmn": -0.4}
_SHAFT = {
    "MHP": 0.092, "MIP": 0.156, "MLP": 0.858, "MEX": 0.068, "KHP": 19.3, "KIP": 34.9, "KLP": 52.0, "KEX": 1.55,
    "DHP": 0.1, "DIP": 0.1, "DLP": 0.1, "DEX": 0.1, "D12": 0.2, "D23": 0.2, "D34": 0.2, "D45": 0.2,
}  # fmt: skip
_BOTH = [LOAD_UP, {**LOAD_DOWN, "t": 1.0}]

CASES: dict[str, Case] = {
    "TGOV1": _governor("TGOV1", "TGOV1.LAG_lim.u", R=0.05, T1=0.1, T2=1.0, T3=2.0, VMAX=0.83, VMIN=0.3, Dt=0.2),
    "IEEEG1": _governor(
        "IEEEG1", "IEEEG1.HL.l", "IEEEG1.HL.u", "IEEEG1.IAW_lim.u", "IEEEG1.IAW_lim.l",
        K=20.0, T1=0.0, T2=0.0, T3=0.2, UO=0.03, UC=-0.04, PMAX=0.82, PMIN=0.78, T4=0.3, K1=0.3, K2=0.0,
        T5=2.0, K3=0.7, K4=0.0, T6=0.4, K5=0.0, K6=0.0, T7=0.4, K7=0.0, K8=0.0,
    ),
    "IEESGO": _governor(
        "IEESGO", "IEESGO.HL_lim.u", K1=12.0, T1=0.2, T2=0.05, T3=0.3, PMAX=0.83, PMIN=0.78,
    ),
    "HYGOV": _governor("HYGOV", "HYGOV.dg_lim.l", "HYGOV.dg_lim.u", "HYGOV.dg_lim.ur", **_HYDRO, **_GATE),
    "HYGOVDB": _governor(
        "HYGOVDB", "HYGOVDB.dg_lim.l", "HYGOVDB.dg_lim.u", **_HYDRO, **_GATE, dbL=-0.0003, dbU=0.0003,
    ),
    "HYGOV4": _governor(
        "HYGOV4", "HYGOV4.GATE_lim.l", "HYGOV4.GATE_lim.u", "HYGOV4.SV_lim.l", "HYGOV4.SV_lim.u",
        Rperm=0.05, Rtemp=0.4, Tr=5.0, Tp=0.05, Tg=0.3, UO=0.03, UC=-0.003, PMAX=0.71, PMIN=0.698, Tw=1.0,
        At=1.2, Dturb=0.5, Hdam=1.05, qNL=0.08,
    ),
    "ESST3A": _exciter(
        "ESST3A", **_BRIDGE, KM=8.0, VMMAX=1.2, VMMIN=0.0, KA=20.0, TB=10.0, TC=1.0, VRMAX=8.0, VGMAX=6.0,
    ),
    "ESST4B": _exciter(
        "ESST4B", "ESST4B.PI2_lim.u", **_BRIDGE, KPR=4.0, KIR=2.0, VRMAX=1.5, VRMIN=-1.0, KPM=1.0, KIM=0.0,
        VMMAX=1.4, VMMIN=-1.0, KG=0.0, TA=0.02,
    ),
    "IEEET3": _exciter(
        "IEEET3", "IEEET3.LA3_lim.u", KA=20.0, TA=0.05, VRMAX=2.0, VRMIN=-2.0, TE=0.5, KF=0.05, TF=1.0, KP=4.0,
        KI=1.0, VBMAX=5.0, KE=1.0,
    ),
    "IEEEVC": _case(
        [MACHINE, EXCITER, ("compensator", "IEEEVC", {"avr": "exciter"}, {"rc": 0.02, "xc": 0.08})], [DIP], 1.5,
    ),
    "IEEEST": _stabiliser("IEEEST", MODE=4, KS=0.4, **_LEAD, **_SIGNAL),
    "IEEEST-electrical": _stabiliser("IEEEST", MODE=3, KS=0.4, **_LEAD, **_SIGNAL),
    "ST2CUT": _stabiliser("ST2CUT", MODE=4, MODE2=1, K1=0.3, K2=3.0, **_LEAD_2, **_SIGNAL),
    "ST2CUT-second": _stabiliser("ST2CUT", MODE=1, MODE2=4, K1=3.0, K2=0.3, **_LEAD_2, **_SIGNAL),
    "Motor3": _motor("Motor3"),
    "Motor5": _motor("Motor5", rr2=0.05, xr2=0.1),
    "REGCA1": _converter([DIP], 1.5, "REGCA1.S0_lim.u", "REGCA1.S0_lim.ur", own=_LOW_VOLTAGE),
    "REGCP1": _converter(
        [DIP], 1.5, "REGCP1.S0_lim.u", "REGCP1.S0_lim.ur", kind="REGCP1", own=_LOW_VOLTAGE,
        more=(("pll", "PLL2", {"bus": "bus:1"}, {"Kp": 60.0, "Ki": 1400.0}),),
    ),
    **{
        f"{control}-dip": _converter(
            [DIP], 1.0, f"{control}.Vcmp.l", control=control,
            electrical={"Kqv": 1.0, "Iqfrz": 0.2, "Thld": 0.3, "dbd1": -0.03, "dbd2": 0.03,
                        "dPmax": 0.5, "dPmin": -0.5},
        )
        for control in ("REECA1", "REECA1E", "REECA1G")
    },
    "REECB1-dip": _converter(
        [DIP], 1.2, "REECB1.Iqinj_lim.u", "REECB1.Iqinj_lim.l", control="REECB1",
        electrical={"Kqv": 3.0, "Iqh1": 0.3, "Iql1": -0.02, "dbd1": -0.01, "dbd2": 0.01,
                    "dPmax": 0.5, "dPmin": -0.5},
    ),
    **{
        f"{control}-loops": _converter([LOAD_DOWN], 1.5, control=control, electrical=_LOOPS)
        for control in ("REECA1", "REECA1E", "REECA1G", "REECB1")
    },
    "REECA1E-frequency": _converter(
        [LOAD_UP], 1.2, control="REECA1E", electrical={"Kf": 20.0, "Kdf": 1.0},
    ),
    "REECA1G-frequency": _converter([LOAD_UP], 1.2, control="REECA1G", electrical={"Kf": 20.0}),
    "REPCA1-voltage": _converter(
        _BOTH, 2.0, "REPCA1.eHL.u", "REPCA1.eHL.l",
        plant={"RefFlag": 1, "Kc": 0.05, "Kp": 2.0, "Ki": 3.0, "Qmax": 0.4, "Qmin": -0.4, **_ERROR},
    ),
    "REPCA1-compensated": _converter(
        [LOAD_UP], 1.5,
        plant={"RefFlag": 1, "VCFlag": 1, "Rc": 0.01, "Xc": 0.05, "Kp": 2.0, "Ki": 3.0, **_ERROR},
    ),
    "REPCA1-reactive": _converter(
        _BOTH, 2.0, "REPCA1.eHL.u", "REPCA1.eHL.l", plant={"RefFlag": 0, "Kp": 0.3, "Ki": 2.0, "Qmax": 0.02, "Qmin": -0.01, **_ERROR, "emax": 0.001},
        electrical={"Kqv": 3.0, "Vdip": 1.01, "dbd1": -0.001, "dbd2": 0.001},
    ),
    "REPCA1-limited": _converter(
        _BOTH, 2.0, "REPCA1.s2_lim.u", "REPCA1.s2_lim.l",
        plant={"RefFlag": 0, "Kp": 1.0, "Ki": 8.0, "Qmax": 0.0005, "Qmin": -0.003, **_ERROR, "emax": 0.1, "emin": -0.1},
    ),
    "REPCA1-voltage-to-voltage": _converter(
        _BOTH, 2.0, electrical=_VOLTAGE_CONTROL,
        plant={"RefFlag": 1, "Kc": 0.05, "Kp": 1.0, "Ki": 2.0, "Qmax": 0.2, "Qmin": -0.2, **_ERROR},
    ),
    "REPCA1-reactive-to-voltage": _converter(
        _BOTH, 2.0, electrical=_VOLTAGE_CONTROL,
        plant={"RefFlag": 0, "Kp": 0.1, "Ki": 0.5, "Qmax": 0.2, "Qmin": -0.2, **_ERROR},
    ),
    "REPCA1-low-frequency": _converter(
        [LOAD_UP], 1.5, "REPCA1.feHL.u", "REPCA1.s5_lim.u", plant={**_DROOP, "Pmax": 0.03, "Pmin": -0.03},
    ),
    "REPCA1-high-frequency": _converter(
        [LOAD_DOWN], 1.5, "REPCA1.feHL.l", "REPCA1.s5_lim.l", plant={**_DROOP, "Pmax": 0.03, "Pmin": -0.03},
    ),
    "WTDTA1": _wind(pitch=False),
    "WTDS": _wind(drive="WTDS", pitch=False),
    "WTPTA1": _wind(),
    "WTTQA1-speed": _wind(tflag=0),
    "WTTQA1-power": _wind(tflag=1),
    "REGCV1": _forming("REGCV1", [_SAG], 1.5, **_SWING, KpId=0.2, KiId=0.05, KpIq=0.2, KiIq=0.05),
    "REGCV2": _forming("REGCV2", [_SAG], 1.5, **_SWING),
    "REGF1": _forming("REGF1", [LOAD_UP], 2.0, **_FORMING),
    "REGF2": _forming("REGF2", [LOAD_UP], 2.0, **_FORMING, mf=0.15, dd=0.11),
    "REGF3": _forming("REGF3", [LOAD_UP], 2.0, **_FORMING),
    "PVD1": _case([("source", "PVD1", _UNIT, {**_DER, "pqflag": 0})], [_SAG], 1.0, "PVD1.Ipcmd_lim.u"),
    "ESD1": _case([("source", "ESD1", _UNIT, {**_DER, "pqflag": 1, "En": 100.0, "pmx": 1.0})], [_SAG], 1.0,
                  "ESD1.Iqcmd_lim.u"),
    # The kinds whose constants ANDES has on the right base by itself.
    "GAST": _governor("GAST", R=0.05, T1=0.3, T2=0.1, T3=0.5, AT=1.0, KT=2.0, VMAX=1.2, VMIN=0.0, Dt=0.2),
    "TG2": _governor("TG2", R=0.05, pmax=0.83, pmin=0.3),
    **{
        kind: _governor(kind, f"{kind}.LAG_lim.u", R=0.05, T1=0.1, T2=1.0, T3=2.0, VMAX=0.83, VMIN=0.3, Dt=0.2)
        for kind in ("TGOV1DB", "TGOV1N", "TGOV1NDB")
    },
    "SHAFT5": _case(
        [MACHINE, EXCITER, ("governor", "IEEEG1", {"syn": "machine"}, {"Tn": 150.0, "K": 20.0}),
         ("shaft", "SHAFT5", {"syn": "machine"}, _SHAFT)],
        [DIP], 1.0,
    ),
    "GENCLS": _case(
        [("machine", "GENCLS", _UNIT, {"Sn": 180.0, "Vn": 21.0, "M": 8.0, "D": 2.0, "ra": 0.003, "xd1": 0.3})],
        [DIP], 1.0,
    ),
    **{
        kind: _case(
            [("source", kind, _UNIT, {**_DER, "pqflag": 1, "pmx": 1.0, "En": 100.0, "ddn": 20.0, "fdbd": -0.0003, **own})],
            [_SAG, {**LOAD_UP, "t": 0.6}], 1.2, f"{kind}.Ipcmd_lim.u",
        )
        for kind, own in (("EV1", {}), ("EV2", {"pcap": 0.9}))
    },
    "PVD1-frequency": _case(
        [("source", "PVD1", _UNIT, {**_DER, "pqflag": 1, "pmx": 1.0, "ddn": 20.0, "fdbd": -0.0003})], [LOAD_UP], 1.2,
    ),
    **{kind: _exciter(kind) for kind in ("AC8B", "ESAC1A", "ESDC2A", "ESST1A", "EXAC1", "EXAC2", "EXAC4", "EXDC2",
                                         "EXST1", "IEEET1", "IEEEX1")},
    # Its anti-windup limit lets go a step apart in the two runs unless it is kept from acting.
    "ESAC5A": _exciter("ESAC5A", VRMAX=500.0, VRMIN=-500.0, E1=4.0, SE1=0.1, E2=5.0, SE2=0.3),
}  # fmt: skip


@pytest.mark.parametrize("name", CASES)
def test_the_base_of_the_system_changes_nothing(name: str) -> None:
    case = CASES[name]
    kinds = [kind for _, kind, _, _ in case.devices]
    at_100, at_250 = (
        run(document(base, case.devices, case.events), case.until, kinds) for base in (100.0, 250.0)
    )
    assert case.limits <= at_100.hit
    assert at_100.hit == at_250.hit
    apart, where = at_100.furthest(at_250)
    assert apart < _SAME, where


@pytest.mark.parametrize(
    ("name", "constant"),
    [("IEEEG1", "UO"), ("REGCA1", "Lvpl1"), ("REPCA1-limited", "Qmax"), ("REGCV1", "kw"), ("Motor3", "c1")],
)
def test_a_constant_on_another_base_is_seen(name: str, constant: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without the factor of one constant the two runs part, or one of them does not get through."""
    case = CASES[name]
    kind = next(kind for _, kind, _, params in case.devices if constant in params and (kind, constant) in QUANTITY)
    others = {key: quantity for key, quantity in QUANTITY.items() if key != (kind, constant)}
    monkeypatch.setattr("tensa.engines.andes.bases.QUANTITY", others)
    runs = []
    for base in (100.0, 250.0):
        with contextlib.suppress(AssertionError):
            runs.append(run(document(base, case.devices, case.events), case.until))
    assert len(runs) < 2 or runs[0].furthest(runs[1])[0] > 50 * _SAME


#: What ANDES reads and has no use for: only its REECB1 limits the current injected in a dip.
_NOT_USED = {(kind, name) for kind in ("REECA1", "REECA1E", "REECA1G") for name in ("Iqh1", "Iql1")}


def test_every_constant_is_given_in_a_case() -> None:
    given = {(kind, name) for case in CASES.values() for _, kind, _, params in case.devices for name in params}
    assert set(QUANTITY) - given == _NOT_USED
