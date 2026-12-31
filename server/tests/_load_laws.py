"""One small system whose loads are told apart, run in each engine, for the tests of what the loads
are in a run (``tensa.engines.load_shares``)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from tensa.engines.case_doc import CaseDocument, validate_case_document
from tests._exchange import loaded_state

#: The load the case gives shares, and the one it gives none.
SHARED, PLAIN = "load:3-1", "load:4-1"
SHARES = {"p": [0.4, 0.3, 0.3], "q": [0.1, 0.65, 0.25]}
STEP = 1 / 240
#: How the power flow a run of ANDES starts from is solved.
FINELY = {"tolerance": 1e-10}
FAULT = {"kind": "bus_fault", "bus": "bus:4", "t_on": 0.5, "t_clear": 0.6, "r_pu": 0.0, "x_pu": 0.8}


def load_step(p_mw: float, q_mvar: float, t: float = 0.5, target: str = SHARED) -> dict[str, Any]:
    return {"kind": "load_step", "target": target, "t": t, "p_mw": p_mw, "q_mvar": q_mvar}


def system(shares: Mapping[str, Sequence[float]] | None = SHARES, **more: Any) -> CaseDocument:
    """Two machines and two loads on four buses, well away from 1 pu so that a share taken at 1 pu
    and one taken at the solved voltage are not the same."""

    def bus(number: int, kind: str) -> dict[str, Any]:
        return {"key": f"bus:{number}", "number": number, "vn_kv": 138.0, "type": kind}

    def line(one: int, two: int, x: float) -> dict[str, Any]:
        return {
            "key": f"branch:{one}-{two}-1", "from": one, "to": two, "ckt": "1",
            "r_pu": x / 10, "x_pu": x, "b_pu": 0.02,
        }  # fmt: skip

    def unit(number: int, p: float, v: float) -> dict[str, Any]:
        return {
            "key": f"gen:{number}-1", "bus": number, "id": "1", "p_mw": p, "q_mvar": 0.0,
            "v_set_pu": v, "mbase_mva": 100.0,
            "q_min_mvar": -200.0, "q_max_mvar": 200.0,
        }  # fmt: skip

    def machine(number: int, inertia: float) -> dict[str, Any]:
        return {
            "key": f"gen:{number}-1/machine", "kind": "GENROU",
            "refs": {"bus": f"bus:{number}", "gen": f"gen:{number}-1"},
            "params": {
                "Sn": 100.0, "Vn": 138.0, "fn": 60.0, "D": 2.0, "M": inertia, "ra": 0.0, "xl": 0.1,
                "xd": 1.5, "xq": 1.4, "xd1": 0.3, "xq1": 0.45, "xd2": 0.2, "xq2": 0.2,
                "Td10": 6.0, "Td20": 0.04, "Tq10": 0.6, "Tq20": 0.06, "S10": 0.0, "S12": 0.0,
            },
        }  # fmt: skip

    def exciter(number: int) -> dict[str, Any]:
        return {
            "key": f"gen:{number}-1/exciter", "kind": "SEXS", "refs": {"syn": f"gen:{number}-1/machine"},
            "params": {"TATB": 0.1, "TB": 10.0, "K": 50.0, "TE": 0.05, "EMIN": -5.0, "EMAX": 6.0},
        }  # fmt: skip

    loads = [
        {"key": SHARED, "bus": 3, "id": "1", "p_mw": 70.0, "q_mvar": 30.0, "zip": shares},
        {"key": PLAIN, "bus": 4, "id": "1", "p_mw": 50.0, "q_mvar": 20.0, "zip": None},
    ]
    return validate_case_document(
        {
            "tensa_case": 1, "name": "load laws", "base_mva": 100.0, "freq_hz": 60.0,
            "buses": [bus(1, "ref"), bus(2, "pv"), bus(3, "pq"), bus(4, "pq")],
            "lines": [line(1, 3, 0.12), line(2, 4, 0.15), line(3, 4, 0.1), line(1, 4, 0.25)],
            "generators": [unit(1, 60.0, 1.0), unit(2, 60.0, 0.97)],
            "loads": loads,
            "devices": [machine(1, 8.0), machine(2, 6.0), exciter(1), exciter(2)],
        }
        | more
    )  # fmt: skip


Run = tuple[np.ndarray[Any, Any], dict[str, np.ndarray[Any, Any]], list[str]]


def _andes(document: CaseDocument, folder: Path) -> Any:
    from tensa.core.wrapper import Wrapper

    wrapper = Wrapper(workspace=folder)
    wrapper.load_document(document)
    return wrapper


#: Models of the test systems that no engine has. Any other one of them has to run.
NO_ENGINE_HAS = frozenset({"WT4G1", "WESGOV", "CIM5AL"})


def _sienna(document: CaseDocument, folder: Path) -> Any:
    from tensa.engines.sienna.state import SiennaState

    state = SiennaState(workspace=str(folder), session_id=f"l{id(document)}", owner_pid=None)
    state.load_document(document)
    given = {device.kind for device in document.devices}
    assert {row["model"] for row in state.left_out} == given & NO_ENGINE_HAS
    assert state.run_pflow().converged
    return state


def run(
    engine: str, document: CaseDocument, folder: Path, load_model: str | None,
    events: Sequence[Mapping[str, Any]], t_end: float = 2.0,
) -> Run:  # fmt: skip
    """The voltages, the angles from bus 3 and the angle between the rotors, and the notes."""
    told = [dict(event) for event in events]
    if engine == "andes":
        wrapper = _andes(document.model_copy(update={"events": told}), folder)
        return andes_run(wrapper, load_model, t_end)
    if engine == "veragrid":
        state = loaded_state("veragrid", {"document": document.model_dump(mode="json", by_alias=True)})
        answer = state.run_tds(t_end=t_end, step=STEP, disturbances=told, load_model=load_model)
    else:
        state = _sienna(document, folder)
        state.go_through(told)
        asked = {} if load_model is None else {"load_model": load_model}
        answer = state.run_tds(tf=t_end, h=STEP, **asked)
    assert answer["converged"], answer["message"]
    found = {item["name"]: np.array(item["values"], dtype=float) for item in answer["traces"]["variables"]}
    return np.array(answer["traces"]["t"]), _only(found), answer["notes"]


def andes_run(wrapper: Any, load_model: str | None, t_end: float = 2.0) -> Run:
    wrapper.start_tds(load_model=load_model, pflow=FINELY)
    answer = wrapper.run_tds(t_end, h=STEP)
    ss = wrapper._ss  # noqa: SLF001
    assert answer.converged
    volts, angles = ss.dae.ts.y, ss.dae.ts.x
    found = {f"voltage|bus:{idx}": volts[:, at] for idx, at in zip(ss.Bus.idx.v, ss.Bus.v.a, strict=True)}
    found |= {f"angle|bus:{idx}": volts[:, at] for idx, at in zip(ss.Bus.idx.v, ss.Bus.a.a, strict=True)}
    found |= {f"rotor_angle|gen:{bus}-1": angles[:, at] for bus, at in zip(ss.GENROU.bus.v, ss.GENROU.delta.a, strict=True)}
    return np.array(ss.dae.ts.t), _only(found), answer.notes


def _only(found: dict[str, np.ndarray[Any, Any]]) -> dict[str, np.ndarray[Any, Any]]:
    kept = {name: values for name, values in found.items() if name.startswith("voltage|")}
    # No engine's angles have the same frame as another's, so each is told from the bus of the load.
    kept |= {f"angle|bus:{n}": _turned(found[f"angle|bus:{n}"] - found["angle|bus:3"]) for n in (1, 4, 5) if f"angle|bus:{n}" in found}
    rotors = [found.get(f"rotor_angle|gen:{n}-1") for n in (2, 1)]
    if rotors[0] is not None and rotors[1] is not None:
        kept["rotor_angle"] = _turned(rotors[0] - rotors[1])
    return kept


def _turned(angle: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
    return (angle + np.pi) % (2 * np.pi) - np.pi


def drawn(ran: Run) -> tuple[np.ndarray[Any, Any], np.ndarray[Any, Any]]:
    """What the load at bus 3 draws at each time in pu, as a complex power, and the voltage there: by
    the equations of the two lines that end on the bus, with nothing of an engine in them."""
    found = ran[1]
    v3 = found["voltage|bus:3"]
    into = np.zeros(len(v3), dtype=complex)
    for number, x in ((1, 0.12), (4, 0.1)):
        far = found[f"voltage|bus:{number}"] * np.exp(1j * found[f"angle|bus:{number}"])
        into += (far - v3) / complex(x / 10, x) - v3 * 0.01j
    return v3 * np.conj(into), v3


def law(shares: Mapping[str, Sequence[float]], ratio: np.ndarray[Any, Any], v0: float) -> np.ndarray[Any, Any]:
    """What a load of 1 + 1j at 1 pu and these shares draws at ``ratio`` times the voltage ``v0``, over
    what it draws at ``v0``."""

    def part(z: float, i: float, p: float) -> np.ndarray[Any, Any]:
        v = ratio * v0
        return np.asarray((z * v**2 + i * v + p) / (z * v0**2 + i * v0 + p))

    return part(*shares["p"]) + 1j * part(*shares["q"])


def modes(engine: str, document: CaseDocument, folder: Path, load_model: str | None) -> tuple[list[complex], list[str]]:
    """The eigenvalues, the largest first, and the notes."""
    if engine == "andes":
        answer: Any = _andes(document, folder).run_eig(load_model=load_model, pflow=FINELY)
        values, notes = answer.eigenvalues, answer.notes
    elif engine == "veragrid":
        state = loaded_state("veragrid", {"document": document.model_dump(mode="json", by_alias=True)})
        answer = state.run_eig(load_model=load_model)
        return _ordered(complex(z["real"], z["imag"]) for z in answer["eigenvalues"]), answer["notes"]
    else:
        state = _sienna(document, folder)
        answer = state.run_eig(**({} if load_model is None else {"load_model": load_model}))
        values, notes = answer.eigenvalues, state.eig_notes
    return _ordered(complex(z.real, z.imag) for z in values), notes


def _ordered(values: Any) -> list[complex]:
    # The angle of the whole system is a mode at zero, or two where nothing holds the speed.
    return sorted((z for z in values if abs(z) > 1e-3), key=lambda z: (z.real, z.imag))


def furthest(one: Run, other: Run, events: Sequence[Mapping[str, Any]]) -> dict[str, float]:
    """The largest difference of each quantity, a step away from where something is switched."""
    at = np.arange(0.0, min(one[0][-1], other[0][-1]), 0.01)
    for event in events:
        for name in ("t", "t_on", "t_clear"):
            if name in event:
                at = at[np.abs(at - event[name]) > 0.015]
    return {
        name: float(np.max(np.abs(np.interp(at, one[0], values) - np.interp(at, other[0], other[1][name]))))
        for name, values in one[1].items()
    }
