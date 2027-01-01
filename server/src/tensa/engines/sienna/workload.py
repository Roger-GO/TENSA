"""What Julia does while it compiles the image of the Sienna engine's modules.

Julia compiles a function the first time it is called with a kind of argument, and keeps the
code only of what ran while a package was precompiled. ``tensa warm-cache --engine sienna``
therefore has Julia go once through the kinds of work a session does, on small systems made here:
the steps are the calls of :class:`~tensa.engines.sienna.bridge.JuliaBridge` itself, written down
by a :class:`_Recorder` in the place of Julia, so they reach the Julia functions with the
arguments a session gives them. ``julia/compiled/replay.jl`` makes the calls.

The systems belong to no case. What decides how much is compiled is the kinds of element in them:
the static ones have one of every kind the builder makes, and the dynamic models come from the
catalogue (:func:`networks_of_units`), so a model that is added there is compiled as well.

:func:`parts` is the work in parts, each with the package of ``julia/compiled/`` it belongs to.
A part that fails is left out of the image by itself, and the setup says which.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from tensa.engines.case_doc import CaseDocument, GeneratorRecord, validate_case_document
from tensa.engines.costs import curve_in_pieces, output_before
from tensa.engines.language import kinds
from tensa.engines.sienna.bridge import JuliaBridge
from tensa.engines.sienna.case_builder import document_json, rules_json
from tensa.engines.sienna.dyr_models import DYR_MODELS
from tensa.engines.sienna.ext import INVERTER_PARAMETER_SETS
from tensa.engines.sienna.state import AC_PFLOW_METHODS, NETWORK_MATRIX_KINDS

#: The packages of ``julia/compiled/``, in the order each needs the ones before it.
CASE: Final = "TensaCompiledCase"
DYNAMICS: Final = "TensaCompiledDyn"
OPERATIONS: Final = "TensaCompiledOps"
POWER_MODELS: Final = "TensaCompiledPowerModels"


@dataclass
class Part:
    """One kind of work: its name for a person, its package and the calls it makes."""

    name: str
    package: str
    calls: list[dict[str, Any]] = field(default_factory=list)
    #: Whether a model is left out of the System on purpose. It is a failure in any other part,
    #: since what is left out is not compiled.
    leaves_out: bool = False


class _Module:
    """A Julia module by its name, each function of which is written down when it is called."""

    def __init__(self, bridge: _Recorder, name: str) -> None:
        self._bridge, self._name = bridge, name

    def __str__(self) -> str:
        return self._name

    def __getattr__(self, function: str) -> Any:
        return lambda *args: self._bridge._call(function, *args, _module=self)


class _Recorder(JuliaBridge):
    """A bridge that writes down each call for Julia and makes none."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[dict[str, Any]] = []
        self._ts = self.module

    def start(self) -> None:
        """Nothing: there is no Julia here."""

    def _start_module(self, module: str, path: Path, what: str) -> Any:
        return _Module(self, module)

    def _call(self, name: str, *args: Any, _module: Any = None, **kwargs: Any) -> Any:
        if "on_step" in kwargs:
            kwargs["on_step"] = {"hook": True}
        self.calls.append(
            {"module": str(_module or self._ts), "function": name, "args": list(args), "kwargs": kwargs}
        )
        # A build answers the session, which the calls after it name, beside what it says.
        return ({"session": len(self.calls)}, "{}") if name == "build_case" else "{}"


# --- the systems ------------------------------------------------------------------------------


def _bus(number: int, kind: str) -> dict[str, Any]:
    return {
        "key": f"bus:{number}", "number": number, "type": kind, "vn_kv": 230.0, "v_pu": 1.0,
        "angle_deg": 0.0, "v_min_pu": 0.9, "v_max_pu": 1.1, "name": f"Bus {number}",
        "area": 1 + number % 2, "zone": 1,
    }  # fmt: skip


def _branch(one: int, other: int, ckt: str = "1", **more: Any) -> dict[str, Any]:
    return {
        "key": f"branch:{one}-{other}-{ckt}", "from": one, "to": other, "ckt": ckt,
        "r_pu": 0.005, "x_pu": 0.05, "b_pu": 0.02, "rate_a_mva": 400.0, **more,
    }  # fmt: skip


def _unit(bus: int, p_mw: float, ident: str = "1", **more: Any) -> dict[str, Any]:
    return {
        "key": f"gen:{bus}-{ident}", "bus": bus, "id": ident, "p_mw": p_mw, "q_mvar": 5.0,
        "v_set_pu": 1.0, "q_min_mvar": -200.0, "q_max_mvar": 200.0, "mbase_mva": 200.0, **more,
    }  # fmt: skip


def _load(bus: int, p_mw: float, **more: Any) -> dict[str, Any]:
    return {
        "key": f"load:{bus}-1", "bus": bus, "id": "1", "p_mw": p_mw, "q_mvar": 0.2 * p_mw, **more,
    }  # fmt: skip


def _op(cost: Mapping[str, Any], **more: Any) -> dict[str, Any]:
    return {
        "op": {
            "p_min_mw": 10.0, "p_max_mw": 200.0, "ramp_up_mw_per_min": 5.0,
            "ramp_down_mw_per_min": 5.0, "min_up_h": 2.0, "min_down_h": 1.0, "cost": cost, **more,
        }
    }  # fmt: skip


_STRAIGHT: Final = {
    "kind": "polynomial", "coefficients": [20.0, 100.0], "startup_usd": 50.0, "shutdown_usd": 0.0,
}  # fmt: skip
_QUADRATIC: Final = {"kind": "polynomial", "coefficients": [0.02, 25.0, 80.0]}
_IN_PIECES: Final = {"kind": "piecewise", "points": [[10.0, 300.0], [100.0, 2400.0], [200.0, 5200.0]]}


def network(*, shifter: bool = True, **parts: Any) -> CaseDocument:
    """Seven buses in a mesh with one of every kind of static element the builder makes.

    ``shifter`` puts a phase shift on one transformer, which the study with transfer factors
    does not take.
    """
    rating: dict[str, Any] = {"rate_mva": 100.0, "vn_from_kv": 230.0, "vn_to_kv": 230.0}
    return validate_case_document(
        {
            "tensa_case": 1, "name": "workload", "base_mva": 100.0, "freq_hz": 60.0,
            "buses": [_bus(i, k) for i, k in enumerate(["ref", "pv", "pv", "pq", "pq", "pq", "pq"], start=1)],
            "lines": [
                _branch(1, 4), _branch(4, 5), _branch(4, 5, "2"), _branch(5, 6), _branch(6, 7),
                _branch(1, 7), _branch(2, 6),
            ],
            "transformers": [
                _branch(2, 5, tap=1.0, shift_deg=0.0, **rating),
                _branch(3, 6, tap=1.02, shift_deg=0.0, **rating),
                _branch(4, 7, tap=1.0, shift_deg=2.0 if shifter else 0.0, **rating),
            ],
            "generators": [
                _unit(1, 90.0, **_op(_STRAIGHT)), _unit(2, 60.0, **_op(_QUADRATIC)),
                _unit(3, 60.0, **_op(_IN_PIECES)), _unit(3, 40.0, "2", **_op(_QUADRATIC)),
            ],
            "loads": [
                _load(4, 90.0), _load(5, 70.0),
                _load(7, 80.0, zip={"p": [0.3, 0.3, 0.4], "q": [0.5, 0.2, 0.3]}),
            ],
            "shunts": [
                {"key": "shunt:5-1", "bus": 5, "id": "1", "g_mw": 1.0, "b_mvar": 10.0},
            ],
            **parts,
        }
    )  # fmt: skip


# --- the dynamic models -----------------------------------------------------------------------

#: The values a record has to have and the catalogue gives no default of, or one no unit starts
#: from: those of a round-rotor and of a salient-pole machine of usual size.
_MACHINE: Final[dict[str, float]] = {
    "H": 4.0, "M": 8.0, "D": 0.5, "Td10": 6.0, "Td20": 0.04, "Tq10": 0.8, "Tq20": 0.05,
    "Tdo1": 6.0, "Tdo2": 0.04, "Tqo1": 0.8, "Tqo2": 0.05,
    "xd": 1.6, "xq": 1.5, "xd1": 0.3, "xq1": 0.5, "xd2": 0.22, "xq2": 0.22, "xl": 0.15,
    "Xd": 1.6, "Xq": 1.5, "Xd1": 0.3, "Xq1": 0.5, "Xd2": 0.22, "Xl": 0.15,
    "S10": 0.1, "S12": 0.4, "ra": 0.0,
}  # fmt: skip
#: The same for the other models, by kind.
_VALUES: Final[dict[str, dict[str, float]]] = {
    # The input code of the speed of the rotor, the one signal Sienna's stabiliser takes.
    "IEEEST": {"MODE": 1, "A1": 0, "A2": 0, "A3": 0, "A4": 0, "A5": 0, "A6": 0, "T1": 0.2,
               "T2": 0.05, "T3": 0.2, "T4": 0.05, "T5": 10.0, "T6": 10.0, "KS": 5.0,
               "LSMAX": 0.1, "LSMIN": -0.1, "VCU": 0, "VCL": 0},
    "STAB1": {"KoverT": 2.0, "T": 5.0, "T1overT3": 3.0, "T3": 0.05, "T2overT4": 3.0,
              "T4": 0.05, "HLIM": 0.1},
    "SCRX": {"TATB": 0.4, "TB": 5.0, "K": 20.0, "TE": 0.1, "EMIN": -50.0, "EMAX": 50.0,
             "CSWITCH": 1, "RC_RFD": 0.0},
    "ST6B": {"OEL_Flag": 0, "Tr": 0.01, "K_pa": 50.0, "K_ia": 45.0, "K_da": 0.0, "T_da": 0.0,
             "Va_lim_2": 5.0, "Va_lim_1": -4.0, "K_ff": 1.0, "K_m": 1.0, "K_ci": 1.0,
             "K_lr": 17.0, "I_lr": 1.0, "Vr_lim_2": 5.0, "Vr_lim_1": -4.0, "Kg": 1.0,
             "Tg": 0.02},
    "ST8C": {"OEL_Flag": 0, "UEL_Flag": 0, "SCL_Flag": 0, "SW1_Flag": 0, "Tr": 0.01,
             "K_pr": 5.0, "K_ir": 5.0, "Vpi_lim_2": 99.0, "Vpi_lim_1": 0.0, "K_pa": 4.0,
             "K_ia": 0.1, "Va_lim_2": 99.0, "Va_lim_1": -99.0, "K_a": 1.4, "T_a": 0.003,
             "Vr_lim_2": 99.0, "Vr_lim_1": -99.0, "K_f": 0.5, "T_f": 0.005, "K_c1": 0.1,
             "K_p": 4.0, "K_i1": 0.0, "X_l": 0.0, "θ_p": 0.0, "VB1_max": 99.0, "K_c2": 0.0,
             "K_i2": 0.0, "VB2_max": 99.0},
    "DEGOV1": {"DROOP_CONTROL": 0, "T1": 0.2, "T2": 0.05, "T3": 0.02, "K": 1.0, "T4": 5.0,
               "T5": 0.3, "T6": 0.0, "TD": 0.0, "TMAX": 99.0, "TMIN": -99.0, "DROOP": 0.07,
               "TE": 0.05},
    "PIDGOV": {"FEEDBACK": 1, "RPERM": 0.05, "TREG": 0.01, "KP": 5.0, "KI": 1.0, "KD": 0.1,
               "TA": 0.5, "TB": 1.0, "DTURB": 0.0, "G0": 0.1, "G1": 0.7, "P1": 0.3, "G2": 0.9,
               "P2": 0.5, "P3": 0.9, "GMAX": 1.0, "GMIN": 0.05, "ATW": 1.0, "TW": 0.6,
               "VELMAX": 0.04, "VELMIN": -0.04},
    "TGOV1DU": {"R": 0.05, "T1": 0.5, "VMAX": 1.2, "VMIN": 0.0, "T2": 2.0, "T3": 7.0,
                "Dt": 0.0, "DBH": 0.0006, "DBL": -0.0006, "TRATE": 200.0},
    "WPIDHY": {"T_reg": 0.01, "reg": 0.05, "Kp": 3.0, "Ki": 0.5, "Kd": 3.0, "Ta": 0.02,
               "Tb": 0.01, "V_lim_2": 0.03, "V_lim_1": -0.03, "G_lim_2": 1.0, "G_lim_1": 0.0,
               "Tw": 3.0, "P_lim_2": 1.2, "P_lim_1": 0.0, "D": 0.0, "gate_openings_1": 0.1,
               "gate_openings_2": 0.5, "power_gate_openings_1": 0.4, "gate_openings_3": 0.8,
               "power_gate_openings_2": 0.8, "power_gate_openings_3": 1.0},
    "DERA1": {
        "Pf_Flag": 0, "Freq_Flag": 0, "PQ_Flag": 0, "Gen_Flag": 1, "Vtrip_Flag": 0,
        "Ftrip_Flag": 0, "T_rv": 0.02, "Trf": 0.02, "dbd_pnts_1": -0.05, "dbd_pnts_2": 0.05,
        "K_qv": 2.0, "c12": 0.0, "Tp": 0.02, "T_iq": 0.02, "D_dn": 20.0, "D_up": 0.0,
        "fdbd_pnts_1": -0.0006, "fdbd_pnts_2": 0.0006, "fe_lim_2": 99.0, "fe_lim_1": -99.0,
        "P_lim_2": 1.0, "P_lim_1": 0.0, "dP_lim_2": 99.0, "dP_lim_1": -99.0, "Tpord": 0.02,
        "Kpg": 0.1, "Kig": 10.0, "I_max": 1.2, "vl_pnts_1": 0.44, "vl_pnts_2": 0.49,
        "vh_pnts_1": 1.2, "vh_pnts_2": 1.15, "c33": 0.16, "c34": 0.16, "c35": 0.16, "c36": 0.16,
        "Vrfrac": 0.0, "fl": 56.5, "fh": 62.0, "tfl": 0.16, "tfh": 0.16, "Tg": 0.02,
        "rrpwr": 2.0, "Tv": 0.02, "Vpr": 0.8, "Iq_lim_2": 1.0, "Iq_lim_1": -1.0,
    },
}  # fmt: skip


def _no_hook(_t: float, _values: Any) -> bool:
    """What is called after every step, which goes to Julia as ``{"hook": true}``."""
    return True


def _of_part(part: str) -> list[str]:
    """The kinds of the catalogue Sienna simulates that fill ``part`` of a unit."""
    return [
        kind
        for kind, row in kinds().items()
        if part in (row.get("sienna") or {}) and kind in DYR_MODELS
    ]


def _params(kind: str) -> dict[str, Any]:
    """Every parameter of a model at the catalogue's default, or at a usual value."""
    found = {}
    for name, spec in kinds()[kind]["params"].items():
        if spec["type"] in ("reference", "text") or name in ("u", "Sn", "Vn", "fn", "Tn"):
            continue
        usual = _MACHINE if kind.startswith("GEN") else _VALUES.get(kind, {})
        value = usual.get(name)
        value = spec.get("default") if value is None else value
        if value is not None:
            # The catalogue has a default or two as text, as ANDES declares them.
            found[name] = float(value) if isinstance(value, str) else value
        elif spec.get("required"):
            found[name] = 0
    return found


@dataclass(frozen=True)
class UnitModels:
    """The models of one generating unit, by kind; an empty name is none."""

    machine: str
    exciter: str = ""
    governor: str = ""
    stabiliser: str = ""


def networks_of_units() -> list[tuple[str, list[UnitModels]]]:
    """The combinations that are compiled, in networks, each with a name.

    PowerSimulationsDynamics has its equations compiled anew for each combination of machine,
    exciter, governor and stabiliser, so not every one of them can be. These are the usual ones:
    a round-rotor machine with a steam turbine and a salient-pole one with a hydraulic turbine,
    each with every exciter, with every governor beside a simple exciter, and with one of the
    two alone, which is also what is left of a unit whose other controller Sienna has no model
    of. A unit of another combination takes a second or two at its first run, since what the
    units share is compiled.
    """
    exciters, governors = _of_part("avr"), _of_part("prime_mover")
    classical = UnitModels("GENCLS")

    def usual(machine: str, turbine: str) -> list[UnitModels]:
        others = [name for name in governors if name != turbine]
        return [
            classical,
            UnitModels(machine),
            *(UnitModels(machine, exciter, turbine) for exciter in exciters),
            *(UnitModels(machine, "SEXS", governor) for governor in others),
            *(UnitModels(machine, exciter) for exciter in exciters),
            *(UnitModels(machine, "", governor) for governor in governors),
        ]

    return [
        ("round-rotor machines", usual("GENROU", "TGOV1")),
        ("salient-pole machines", usual("GENSAL", "HYGOV")),
        (
            "stabilisers",
            [
                classical,
                *(UnitModels("GENROU", exciter, "TGOV1", "IEEEST") for exciter in exciters),
                *(
                    UnitModels("GENROU", "SEXS", "TGOV1", name)
                    for name in _of_part("pss")
                    if name != "IEEEST"
                ),
            ],
        ),
        (
            "other machines",
            [
                classical,
                UnitModels("GENCLS", "", "TGOV1"),
                *(
                    UnitModels(machine, "SEXS", "TGOV1")
                    for machine in _of_part("machine")
                    if machine not in ("GENCLS", "GENROU")
                ),
            ],
        ),
    ]


def devices_of(unit: str, models: UnitModels) -> Iterator[dict[str, Any]]:
    """The records of the dynamic models of ``unit``."""
    ident = unit.partition(":")[2]
    machine = f"gen:{ident}/machine"
    yield {
        "key": machine, "kind": models.machine, "refs": {"gen": unit},
        "params": _params(models.machine),
    }  # fmt: skip
    exciter = f"gen:{ident}/exciter"
    if models.exciter:
        yield {
            "key": exciter, "kind": models.exciter, "refs": {"syn": machine},
            "params": _params(models.exciter),
        }  # fmt: skip
    if models.governor:
        yield {
            "key": f"gen:{ident}/governor", "kind": models.governor, "refs": {"syn": machine},
            "params": _params(models.governor),
        }  # fmt: skip
    if models.stabiliser:
        yield {
            "key": f"gen:{ident}/stabiliser", "kind": models.stabiliser, "refs": {"avr": exciter},
            "params": _params(models.stabiliser),
        }  # fmt: skip


def _converter(unit: str) -> list[dict[str, Any]]:
    """The records of a converter with its controls and those of its plant, without which
    PowerSystems has no such unit."""
    ident = unit.partition(":")[2]
    names = [f"gen:{ident}/{part}" for part in ("converter", "control", "plant")]
    flags = {"PFFLAG": 0, "VFLAG": 1, "QFLAG": 0, "PQFLAG": 1}
    plant_flags = {"VCFlag": 0, "RefFlag": 0, "Fflag": 0, "Rc": 0.0, "Xc": 0.0}
    return [
        {"key": names[0], "kind": "REGCA1", "refs": {"gen": unit}, "params": _params("REGCA1")},
        {"key": names[1], "kind": "REECB1", "refs": {"reg": names[0]},
         "params": {**_params("REECB1"), **flags}},
        {"key": names[2], "kind": "REPCA1", "refs": {"ree": names[1]},
         "params": {**_params("REPCA1"), **plant_flags}},
    ]  # fmt: skip


def dynamic_network(
    units: Sequence[UnitModels], more: Sequence[Sequence[dict[str, Any]]] = ()
) -> CaseDocument:
    """A ring with a bus and a load for every unit of ``units``, and for one with each list of
    records of ``more`` after them."""
    size = len(units) + len(more)
    numbers = range(1, size + 1)
    return validate_case_document(
        {
            "tensa_case": 1, "name": "workload", "base_mva": 100.0, "freq_hz": 60.0,
            "buses": [_bus(i, "ref" if i == 1 else "pv") for i in numbers] + [_bus(size + 1, "pq")],
            "lines": [
                *(_branch(i, i + 1) for i in numbers),
                _branch(1, size + 1), _branch(1, size + 1, "2"),
            ],
            "transformers": [],
            "generators": [_unit(i, 80.0) for i in numbers],
            "loads": [
                *(_load(i, 75.0) for i in numbers),
                _load(size + 1, 20.0, zip={"p": [0.3, 0.3, 0.4], "q": [0.5, 0.2, 0.3]}),
            ],
            "shunts": [],
            "devices": [
                *(
                    device
                    for i, models in enumerate(units, start=1)
                    for device in devices_of(f"gen:{i}-1", models)
                ),
                *(device for records in more for device in records),
            ],
        }
    )  # fmt: skip


# --- the work ---------------------------------------------------------------------------------


def _built(document: CaseDocument, scratch: Path) -> tuple[_Recorder, Any]:
    """A session of ``document``, as a session of TENSA makes one, and what it is called by."""
    bridge = _Recorder()
    session, _ = bridge.build_case(
        document_json(document), rules_json(document), scratch, "leave_out"
    )
    bridge.report(session)
    bridge.topology(session)
    return bridge, session


def _commitment(document: CaseDocument) -> dict[str, Any]:
    """What a unit commitment is given of the units beside the case, as ``SiennaState`` has it:
    the costs that are not straight in pieces, and what runs before the first period."""

    def name(unit: GeneratorRecord) -> str:
        return f"generator-{unit.bus}-{unit.id}"

    curves = [
        {"name": name(unit), "points": points, "piecewise": unit.op.cost.kind == "piecewise"}
        for unit in document.generators
        if unit.op is not None
        and unit.op.cost is not None
        and (points := curve_in_pieces(unit, 3)) is not None
    ]
    before = [{"name": name(unit), "p_mw": output_before(unit)} for unit in document.generators]
    return {"curves": curves, "before": before}


def _day(steps: int) -> list[float]:
    """A load that rises and falls once."""
    return [round(0.8 + 0.2 * math.sin(2 * math.pi * k / steps), 4) for k in range(steps)]


def parts(scratch: Path) -> list[Part]:
    """The work, in the order it is done. ``scratch`` is the folder Julia writes in."""
    return [*_static(scratch), *_dynamic(scratch), *_operations(scratch), *_power_models()]


def _static(scratch: Path) -> Iterator[Part]:
    bridge, case = _built(network(), scratch)
    bridge.pflow(case)
    bridge.pflow(case, tolerance=1e-8, max_iterations=50, enforce_q_limits=True)
    bridge.pflow(case, start=dict.fromkeys(range(1, 8), (1.0, 0.0)))
    bridge.versions()
    yield Part("the power flow", CASE, bridge.calls)
    bridge, case = _built(network(), scratch)
    for method in AC_PFLOW_METHODS[1:]:
        bridge.pflow(case, method=method)
    yield Part("the other solvers of the power flow", CASE, bridge.calls)
    bridge, case = _built(network(), scratch)
    for method in ("dc", "ptdf-dc"):
        bridge.dc_pflow(case, method)
    for kind in NETWORK_MATRIX_KINDS:
        bridge.network_matrix(case, kind, scratch / f"{kind}.bin")
    yield Part("the DC power flow and the matrices", CASE, bridge.calls)
    # An outage and a step of a load profile are changes of a copy, solved again.
    bridge, case = _built(network(), scratch)
    names = {"branch:4-5-1": "4-5-i_1", "gen:2-1": "generator-2-1", "load:4-1": "load41"}
    changes: list[tuple[str, str, Any]] = [
        ("branch:4-5-1", "in_service", False), ("branch:4-5-1", "in_service", True),
        ("gen:2-1", "p_mw", 50.0), ("load:4-1", "p_mw", 80.0), ("load:4-1", "q_mvar", 10.0),
        ("gen:2-1", "in_service", False),
    ]  # fmt: skip
    for key, name, value in changes:
        row = {"key": key, "name": names[key], "field": name, "value": value}
        bridge.set_fields(case, json.dumps([row]))
    bridge.pflow(case)
    yield Part("a change of the case and its power flow", CASE, bridge.calls)
    bridge = _Recorder()
    document = network()
    bridge.export_case(
        document_json(document), rules_json(document), scratch / "workload.json", scratch
    )
    yield Part("the file of a System", CASE, bridge.calls)


def _dynamic(scratch: Path) -> Iterator[Part]:
    """The modes and a short run of each network, the kinds of disturbance, and the converters."""

    def part(name: str, document: CaseDocument, *runs: dict[str, Any]) -> Part:
        bridge, case = _built(document, scratch)
        bridge.pflow(case)
        # A run gives a unit its inverter, so without one such a unit has no model.
        if not any("ext" in run for run in runs):
            bridge.dyn_plan(case)
            bridge.tds_init(case)
            bridge.eig(case, matrix_file=scratch / "state.bin")
        for run in runs:
            bridge.tds_run(case, **{"tf": 0.1, "step": 1 / 60, "on_step": _no_hook, **run})
        return Part(name, DYNAMICS, bridge.calls)

    fault = {"kind": "bus_fault", "bus": 1, "t_on": 0.02, "t_clear": 0.05, "x_pu": 0.05}
    few = dynamic_network([UnitModels("GENCLS"), UnitModels("GENROU", "SEXS", "TGOV1")])
    trip = {"from": 1, "to": 3, "ckt": "2"}
    yield part(
        "a run of each kind of disturbance",
        few,
        {"disturbances": [fault]},
        {"disturbances": None},
        *(
            {"disturbances": [event]}
            for event in (
                {"kind": "branch_trip", "t": 0.02, **trip},
                {"kind": "branch_change", "t": 0.02, **trip, "x_pu": 0.06},
                {"kind": "gen_trip", "bus": 2, "id": "1", "t": 0.02},
                {"kind": "load_step", "bus": 2, "id": "1", "t": 0.02, "p_mw": 5.0, "q_mvar": 1.0,
                 "method": "+"},
                {"kind": "setpoint", "bus": 2, "id": "1", "signal": "p_ref", "t": 0.02,
                 "value": 0.01, "method": "+"},
                {"kind": "setpoint", "bus": 2, "id": "1", "signal": "v_ref", "t": 0.02,
                 "value": 0.01, "method": "+"},
            )
        ),
        {"disturbances": [{"kind": "branch_trip", "t": 0.02, **trip},
                          {"kind": "branch_close", "t": 0.05, **trip}]},
        *({"disturbances": [fault], "load_model": load} for load in ("impedance", "power")),
    )  # fmt: skip
    for name, units in networks_of_units():
        yield part(name, dynamic_network(units), {"disturbances": [fault]})
    machines = [UnitModels("GENCLS"), UnitModels("GENROU", "SEXS", "TGOV1")]
    converters = {
        "converters with their controls": _converter("gen:3-1"),
        "distributed generation": [
            {"key": "gen:3-1/der", "kind": "DERA1", "refs": {"bus": "bus:3"},
             "params": _params("DERA1")},
        ],
    }  # fmt: skip
    for name, records in converters.items():
        yield part(name, dynamic_network(machines, [records]), {"disturbances": [fault]})
    # Sienna has no equations for a GENTRA, so its unit runs as a source of power.
    without = part(
        "a unit left without its model",
        dynamic_network([*machines, UnitModels("GENTRA")]),
        {"disturbances": [fault]},
        {"disturbances": [{"kind": "gen_trip", "bus": 3, "id": "1", "t": 0.02}]},
    )
    without.leaves_out = True
    yield without
    for name in sorted(INVERTER_PARAMETER_SETS):
        ext = {
            "dynamic_branches": [{"from": 1, "to": 2, "ckt": "1"}],
            "inverters": [{"bus": 3, "id": "1", "parameter_set": name}],
        }
        yield part(
            f"the inverter {name} and a dynamic line",
            dynamic_network(machines, [[]]),
            {"disturbances": [fault], "ext": ext},
        )


def _operations(scratch: Path) -> Iterator[Part]:
    for document, model in (
        (network(), "copper_plate"), (network(), "dc"), (network(shifter=False), "ptdf"),
    ):  # fmt: skip
        bridge, case = _built(document, scratch)
        bridge.dispatch(case, model, duals=True)
        units = _commitment(document)
        bridge.uc(case, model, 4, 60, _day(4), {}, curves=units["curves"])
        bridge.uc(case, model, 4, 60, _day(4), {}, **units)
        bridge.sim(case, _day(96), model, **units)
        yield Part(f"the operations, network model {model}", OPERATIONS, bridge.calls)
    bridge, case = _built(network(), scratch)
    limits = dict.fromkeys(range(1, 8), (0.9, 1.1))
    bridge.dispatch(case, "ac", duals=True, voltage_limits=limits)
    yield Part("the optimal power flow of an AC network", OPERATIONS, bridge.calls)


#: What an optimal power flow of the pandapower engine makes least, and the equations it takes.
AIMS: Final = ("losses", "loading", "voltage_error", "redispatch", "cost")
FORMULATIONS: Final = (
    "ac_polar", "ac_rectangular", "dc", "dc_losses", "lpac", "soc", "qc",
)  # fmt: skip


def _power_models_data(**more: Any) -> dict[str, Any]:
    """A triangle of buses as PowerModels has it, with a transformer and a shunt."""

    def rows(name: str, *items: dict[str, Any]) -> dict[str, Any]:
        return {name: {str(i): {"index": i, **item} for i, item in enumerate(items, start=1)}}

    branch = {
        "br_status": 1, "br_r": 0.005, "br_x": 0.05, "g_fr": 0.0, "g_to": 0.0, "b_fr": 0.01,
        "b_to": 0.01, "tap": 1.0, "shift": 0.0, "transformer": False, "angmin": -1.0,
        "angmax": 1.0, "rate_a": 2.0,
    }  # fmt: skip
    unit = {
        "gen_status": 1, "pg": 0.5, "qg": 0.05, "vg": 1.0, "pmin": 0.0, "pmax": 2.0,
        "qmin": -2.0, "qmax": None, "startup": 0.0, "shutdown": 0.0,
    }  # fmt: skip
    return {
        "name": "workload", "baseMVA": 100.0, "per_unit": True, "source_type": "matpower",
        "source_version": "2",
        **rows("bus", *(
            {"bus_i": i, "bus_type": kind, "base_kv": 230.0, "zone": 1, "area": 1, "vm": 1.0,
             "va": 0.0, "vmin": 0.9, "vmax": 1.1}
            for i, kind in ((1, 3), (2, 2), (3, 1))
        )),
        **rows(
            "gen",
            {**unit, "gen_bus": 1, "model": 2, "ncost": 3, "cost": [100.0, 2000.0, 100.0]},
            {**unit, "gen_bus": 2, "model": 1, "ncost": 3,
             "cost": [0.0, 0.0, 1.0, 2500.0, 2.0, 6000.0]},
        ),
        **rows(
            "branch",
            {**branch, "f_bus": 1, "t_bus": 2}, {**branch, "f_bus": 2, "t_bus": 3},
            {**branch, "f_bus": 1, "t_bus": 3, "tap": 1.02, "transformer": True},
        ),
        **rows("load", {"load_bus": 3, "status": 1, "pd": 0.9, "qd": 0.18}),
        **rows("shunt", {"shunt_bus": 3, "status": 1, "gs": 0.01, "bs": 0.1}),
        "storage": {}, "switch": {}, "dcline": {},
        **(rows("ne_branch", {**branch, "f_bus": 1, "t_bus": 3, "construction_cost": 1000.0})
           if more.get("candidate") else {}),
        **(rows("storage", {
            "storage_bus": 3, "status": 1, "ps": 0.0, "qs": 0.0, "energy": 0.5,
            "energy_rating": 1.0, "charge_rating": 0.5, "discharge_rating": 0.5,
            "thermal_rating": 0.5, "charge_efficiency": 0.9, "discharge_efficiency": 0.9,
            "qmin": 0.0, "qmax": 0.0, "r": 0.0, "x": 0.0, "p_loss": 0.0, "q_loss": 0.0,
        }) if more.get("storage") else {}),
    }  # fmt: skip


def _power_models() -> Iterator[Part]:
    """The studies of the pandapower engine that PowerModels solves (``powermodels.py``)."""

    def part(name: str, *requests: dict[str, Any]) -> Part:
        return Part(
            name, POWER_MODELS,
            [{"module": "TensaPowerModels", "function": "solve_json",
              "args": [json.dumps(request)], "kwargs": {}} for request in requests],
        )  # fmt: skip

    for formulation in FORMULATIONS:
        # The DC equations have no losses and no voltages to aim at.
        aims = {"dc": ("loading", "redispatch", "cost"), "dc_losses": ("losses", "cost")}
        yield part(
            f"the optimal power flow of PowerModels, {formulation}",
            *(
                {
                    "study": "aim", "aim": aim, "formulation": formulation,
                    "data": _power_models_data(), "linear_cost": False,
                    "ratings": {"1": 2.0, "2": 2.0, "3": 2.0}, "targets": {"1": 1.0, "2": 1.0},
                    "schedule": {"1": 0.5, "2": 0.4},
                }
                for aim in aims.get(formulation, AIMS)
            ),
        )  # fmt: skip
    yield part(
        "the switching of branches",
        {"study": "switching", "data": _power_models_data(), "switchable": [1, 2, 3],
         "time_limit_s": 60.0},
    )  # fmt: skip
    yield part(
        "the expansion of a network",
        {"study": "expansion", "data": _power_models_data(candidate=True), "time_limit_s": 60.0},
    )
    yield part(
        "the dispatch of storage",
        {"study": "storage", "data": _power_models_data(storage=True), "profile": _day(3),
         "step_h": 1.0, "scaled_loads": [1], "time_limit_s": 60.0},
    )  # fmt: skip


def workload_json(scratch: Path) -> str:
    """The work as the text ``julia/compiled/replay.jl`` reads."""
    return json.dumps(
        [
            {
                "name": part.name, "package": part.package, "calls": part.calls,
                "leaves_out": part.leaves_out,
            }
            for part in parts(scratch)
        ]
    )


def digest() -> str:
    """What the work is, wherever the scratch folder of a setup lies."""
    return hashlib.sha256(workload_json(Path("scratch")).encode()).hexdigest()
