"""A small network with one unit under test, for every dynamic model VeraGrid is said to run.

The network has a strong unit at bus 1, the unit under test at bus 2 and two loads at bus 3. A
model is put on the unit with what it needs beside it: an exciter on a machine, a stabiliser on
a machine with an exciter, a converter with its controls. The constants are those of
``_dynamic_constants``.

``try_kind`` holds a model to what the catalogue claims by listing an engine: the case builds, it
stays where it is when nothing happens, it runs a load step and a cleared fault, and it has
eigenvalues. Its answer is the reason it does not, or None.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from itertools import count
from typing import Any

import numpy as np

from tensa.core.errors import AndesAppError
from tensa.engines.case_doc import CaseDocument, validate_case_document
from tensa.engines.language import kinds
from tensa.engines.language.psse import read_records
from tensa.engines.veragrid.state import VeraGridState
from tests._dynamic_constants import constants

STEP_S = 1.0 / 120.0
FAULT = {"kind": "bus_fault", "bus": "bus:3", "t_on": 0.2, "t_clear": 0.3, "r_pu": 0.0, "x_pu": 0.1}
LOAD_STEP = {"kind": "load_step", "target": "load:3-1", "t": 0.2, "p_mw": 105.0, "q_mvar": 27.0}

_MACHINE = ("GENROU",)
_EXCITED = ("GENROU", "SEXS")
_BESIDE: dict[str, tuple[str, ...]] = {
    "SynGen": (),
    "DG": (),
    "Exciter": _MACHINE,
    "TurbineGov": _EXCITED,
    "PSS": _EXCITED,
    "VoltComp": _EXCITED,
    "TurbineLoadController": (*_EXCITED, "IEEEG1"),
    "OverexcitationLimiter": ("GENROU", "ESAC6A"),
    "UnderexcitationLimiter": _EXCITED,
    "Motor": _MACHINE,
}
"""What a model of each group needs on the unit."""

_WECC = ("REGCA1", "REECA1", "REPCA1")
_WECC_33 = ("REGCAU1", "REECAU1", "REPCAU1")
_WIND = ("REGCA1", "REECA1", "REPCTA1", "WTDTA1", "WTARA1", "WTTQA1", "WTPTA1")
_WIND_33 = ("REGCAU1", "REECAU1", "REPCTAU1", "WTDTAU1", "WTARAU1", "WTTQAU1", "WTPTAU1")
_PLANTS: tuple[tuple[str, ...], ...] = (
    _WECC,
    _WECC_33,
    ("REGCA1", "REECB1"),
    ("REGCAU1", "REECBU1"),
    ("REGCA1", "REECC1"),
    ("REGCAU1", "REECCU1"),
    _WIND,
    _WIND_33,
    ("WT3G1", "WT3E1", "WT3T1", "WT3P1"),
    ("WT4G1", "WT4E1"),
    ("GENROU", "ST7C", "UEL2C"),
    ("CSVGN1", "STBSVC"),
)
"""The sets of models that only work together."""


def models_with(kind: str) -> tuple[str, ...]:
    """The models of the unit under test, with ``kind`` among them where it is one of a unit."""
    for plant in _PLANTS:
        if kind in plant and kind not in ("GENROU", "ST7C", "CSVGN1"):
            return plant
    group = str(kinds()[kind]["group"])
    beside = _BESIDE[group]
    return beside if group == "Motor" or kind in beside else (*beside, kind)


def _record(bus: int, kind: str, ident: str = "1") -> str:
    return f"{bus} '{kind}' {ident} {' '.join(value for _name, value in constants(kind))} /\n"


def network(kind: str, models: tuple[str, ...] | None = None) -> CaseDocument:
    """The case ``kind`` is tried in, or one with ``models`` and no others on the unit."""
    group = kinds()[kind]["group"]
    on_unit = models_with(kind) if models is None else models
    # A static compensator gives no active power, and an induction motor of the unit's own
    # record takes it.
    power = 0.0 if "CSVGN1" in on_unit else -60.0 if kind in ("CIMTR2", "CIMTR4") else 80.0
    source = 0.2 if kind.startswith("CIMTR") else 0.25
    units = [(1, "1", 60.0, 500.0, 0.25), (2, "1", power, 110.0, source)]
    # Compensation between units needs the others.
    more = {"COMPCC": 1, "CCOMP4A": 2, "CCOMP4U1": 2}.get(kind, 0)
    units += [(2, str(2 + i), 20.0, 60.0, 0.25) for i in range(more)]
    place = {"area": 1, "zone": 1, "owner": 1, "vn_kv": 230.0}
    document = validate_case_document(
        {
            "tensa_case": 1,
            "name": kind,
            "base_mva": 100.0,
            "freq_hz": 60.0,
            "buses": [
                {"key": "bus:1", "number": 1, "type": "ref", "v_pu": 1.02, "angle_deg": 0.0} | place,
                {"key": "bus:2", "number": 2, "type": "pv", "v_pu": 1.01} | place,
                {"key": "bus:3", "number": 3, "type": "pq", "v_pu": 1.0} | place,
            ],
            "lines": [
                {
                    "key": f"branch:{a}-{b}-1", "from": a, "to": b, "ckt": "1",
                    "r_pu": x / 10.0, "x_pu": x, "b_pu": 0.05,
                }
                for a, b, x in ((1, 2, 0.1), (1, 3, 0.1), (2, 3, 0.12))
            ],
            "generators": [
                {
                    "key": f"gen:{bus}-{ident}", "bus": bus, "id": ident, "p_mw": p, "q_mvar": 0.0,
                    "v_set_pu": 1.02 if bus == 1 else 1.01, "mbase_mva": base,
                    "r_source_pu": 0.0, "x_source_pu": x, "q_max_mvar": 300.0, "q_min_mvar": -300.0,
                }
                for bus, ident, p, base, x in units
            ],
            "loads": [
                {"key": "load:3-1", "bus": 3, "id": "1", "p_mw": 95.0, "q_mvar": 25.0},
                {"key": "load:3-2", "bus": 3, "id": "2", "p_mw": 45.0, "q_mvar": 22.0},
            ],
        }
    )
    text = _record(1, "GENROU") + "".join(_record(2, model) for model in on_unit)
    for i in range(more):
        text += "".join(_record(2, model, str(2 + i)) for model in _EXCITED)
    if group == "Motor":
        text += _record(3, kind, "2")
    number = count(1)
    read = read_records(text, document, lambda model, _place: f"{model}:{next(number)}")
    if read.problems:
        raise AssertionError(read.problems)
    return document.model_copy(update={"devices": read.devices})


def opened(document: CaseDocument) -> VeraGridState:
    """A VeraGrid session with the case open."""
    state = VeraGridState()
    state.load_exchange({"document": document.model_dump(mode="json", by_alias=True)})
    return state


def simulate(
    state: VeraGridState, *disturbances: dict[str, Any], until: float, step: float = STEP_S
) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """The times and the series of a run, which is to reach its end."""
    answer = state.run_tds(
        t_end=until, step=step, disturbances=list(disturbances), load_model="impedance"
    )
    if answer["status"] != "success":
        raise AndesAppError(answer["message"])
    traces = answer["traces"]
    return np.array(traces["t"]), {v["name"]: np.array(v["values"]) for v in traces["variables"]}


def _at_rest(state: VeraGridState) -> str | None:
    _t, series = simulate(state, until=1.0)
    moved = {name: float(np.ptp(values)) for name, values in series.items()}
    worst = max(moved, key=lambda name: moved[name])
    # Angles in radians, the rest in per unit.
    return None if moved[worst] < 1e-3 else f"{worst} moves by {moved[worst]:.2g} with nothing acting"


def _load_step(state: VeraGridState) -> str | None:
    _t, coarse = simulate(state, LOAD_STEP, until=2.0)
    _t, fine = simulate(state, LOAD_STEP, until=2.0, step=STEP_S / 2.0)
    gaps = {
        name: float(np.max(np.abs(coarse[name] - fine[name][::2]))) for name in coarse
    }
    worst = max(gaps, key=lambda name: gaps[name])
    if gaps[worst] > 5e-3:
        return f"half the step gives another {worst}, by {gaps[worst]:.2g}"
    low = min(float(values.min()) for name, values in coarse.items() if name.startswith("voltage|"))
    return None if low > 0.8 else f"a voltage falls to {low:.2f} pu"


def _fault(state: VeraGridState) -> str | None:
    _t, series = simulate(state, FAULT, until=5.0)
    low = min(float(v[-1]) for name, v in series.items() if name.startswith("voltage|"))
    if low < 0.7:
        return f"a voltage is {low:.2f} pu at the end"
    angles = [v for name, v in series.items() if name.startswith("rotor_angle|")]
    apart = float(np.max(np.ptp(np.array(angles), axis=0))) if len(angles) > 1 else 0.0
    return None if apart < math.pi else "the units lose synchronism"


def _modes(state: VeraGridState) -> str | None:
    answer = state.run_eig(load_model="impedance")
    if not answer["mode_count"]:
        return "there is none"
    # A slow growing mode is a matter of the constants. A fast one here is one of the equations,
    # since the same system has just stood still and come back from a fault.
    growing = [z["real"] for z in answer["eigenvalues"] if z["real"] > 0.5]
    return f"one grows, at {max(growing):.3g} 1/s" if growing else None


CHECKS: tuple[tuple[str, Callable[[VeraGridState], str | None]], ...] = (
    ("at rest", _at_rest),
    ("a load step", _load_step),
    ("a cleared fault", _fault),
    ("eigenvalues", _modes),
)


def try_kind(kind: str) -> str | None:
    """Why VeraGrid does not run ``kind``, or None where it does all it is asked."""
    state = opened(network(kind))
    assert state.keys is not None
    if state.keys.left_out:
        return "; ".join(state.keys.left_out.values())
    for name, check in CHECKS:
        try:
            wrong = check(state)
        except AndesAppError as refusal:
            wrong = str(refusal)
        if wrong:
            return f"{name}: {wrong}"
    return None


__all__ = ["FAULT", "LOAD_STEP", "STEP_S", "models_with", "network", "opened", "simulate", "try_kind"]
