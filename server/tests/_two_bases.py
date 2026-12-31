"""One small system stated on two power bases, and the difference between its two runs.

A unit of 180 MVA on a bus of 20 kV feeds a load and a machine of 600 MVA through a transformer and
two parallel lines. What is on the system base (the branches) is restated for the base asked for;
ratings, and what is per unit of them, stay. The machine of the unit is rated for 21 kV, so its
own voltage base is not that of its bus.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from tensa.core.klu_pattern import factorise_new_patterns
from tensa.engines.andes.build import build_system
from tensa.engines.case_doc import CaseDocument

UNIT = "gen:1-1"
#: The step of the runs, in seconds. Both take the same, so what is left between them is not its error.
STEP = 1 / 120

_ROUND_ROTOR = {
    "D": 0.0, "ra": 0.003, "xl": 0.15, "xd": 1.8, "xq": 1.7, "xd1": 0.3, "xq1": 0.55, "xd2": 0.24,
    "xq2": 0.24, "Td10": 8.0, "Td20": 0.03, "Tq10": 0.4, "Tq20": 0.05, "S10": 0.1, "S12": 0.4,
}  # fmt: skip

Device = tuple[str, str, dict[str, Any], dict[str, Any]]

#: The machine of the unit, for a case that is about its controls.
MACHINE: Device = (
    "machine", "GENROU", {"bus": "bus:1", "gen": UNIT}, {"Sn": 180.0, "Vn": 21.0, "M": 8.0, **_ROUND_ROTOR},
)  # fmt: skip
#: Its voltage control, where the case is about something else.
EXCITER: Device = (
    "exciter", "SEXS", {"syn": "machine"},
    {"TATB": 0.4, "TB": 5.0, "K": 40.0, "TE": 0.1, "EMIN": -4.0, "EMAX": 6.0},
)  # fmt: skip

LOAD_UP = {"kind": "load_step", "target": "load:3-1", "t": 0.2, "p_mw": 330.0, "q_mvar": 60.0}
LOAD_DOWN = {"kind": "load_step", "target": "load:3-1", "t": 0.2, "p_mw": 150.0, "q_mvar": 20.0}
#: A short circuit of 30 ohm behind the transformer, which takes the unit to about half its voltage.
DIP = {"kind": "bus_fault", "bus": "bus:2", "t_on": 0.2, "t_clear": 0.35, "x_ohm": 30.0}


def document(
    base: float, devices: Iterable[Device], events: Iterable[Mapping[str, Any]], **unit: Any
) -> CaseDocument:
    """The system on ``base`` MVA. ``unit`` changes the record of the unit's static generator."""
    ohm = base / 230.0**2
    z = base / 100.0
    happening = []
    for number, event in enumerate(events, 1):
        told = {"key": f"event:{number}", **event}
        if (ohms := told.pop("x_ohm", None)) is not None:
            told |= {"r_pu": 0.0, "x_pu": ohms * ohm}
        happening.append(told)
    return CaseDocument.model_validate(
        {
            "tensa_case": 1, "name": "two bases", "base_mva": base, "freq_hz": 60.0,
            "buses": [
                {"key": f"bus:{number}", "number": number, "vn_kv": volts, "type": kind, "v_pu": 1.0, "angle_deg": 0.0}
                for number, volts, kind in ((1, 20.0, "pv"), (2, 230.0, "pq"), (3, 230.0, "pq"), (4, 230.0, "ref"))
            ],
            "lines": [
                {"key": f"branch:{a}-{b}-{ckt}", "from": a, "to": b, "ckt": ckt,
                 "r_pu": r * z, "x_pu": x * z, "b_pu": 0.04 / z}
                for a, b, ckt, r, x in ((2, 3, "1", 0.006, 0.06), (2, 3, "2", 0.008, 0.08), (3, 4, "1", 0.004, 0.04))
            ],
            "transformers": [
                {"key": "branch:1-2-1", "from": 1, "to": 2, "ckt": "1", "r_pu": 0.0, "x_pu": 0.06 * z, "b_pu": 0.0,
                 "vn_from_kv": 20.0, "vn_to_kv": 230.0, "tap": 1.0},
            ],
            "generators": [
                {"key": UNIT, "bus": 1, "id": "1", "p_mw": 120.0, "v_set_pu": 1.02, "mbase_mva": 180.0,
                 "q_min_mvar": -200.0, "q_max_mvar": 200.0} | unit,
                {"key": "gen:4-1", "bus": 4, "id": "1", "p_mw": 0.0, "v_set_pu": 1.01, "angle_set_deg": 0.0,
                 "mbase_mva": 600.0},
            ],
            "loads": [{"key": "load:3-1", "bus": 3, "id": "1", "p_mw": 240.0, "q_mvar": 40.0}],
            "devices": [
                {"key": "other", "kind": "GENROU", "refs": {"bus": "bus:4", "gen": "gen:4-1"},
                 "params": {"Sn": 600.0, "Vn": 230.0, "M": 8.0, **_ROUND_ROTOR}},
                *({"key": key, "kind": kind, "refs": refs, "params": params} for key, kind, refs, params in devices),
            ],
            "events": happening,
        }
    )  # fmt: skip


@dataclass
class Run:
    """What a run gave, in units that no base has a part in."""

    values: dict[str, Any] = field(default_factory=dict)
    times: Any = None
    #: The limits the devices under test came to, as ``<kind>.<limiter>.<flag>``: ``l`` and ``u``
    #: for the limits of a value, ``lr`` and ``ur`` for those of its rate.
    hit: set[str] = field(default_factory=set)

    def furthest(self, other: Run) -> tuple[float, str]:
        """The largest difference of a value from ``other``'s, over how far that value moved in the
        run or a thousandth of its size, and which value it is."""
        import numpy as np

        assert np.allclose(self.times, other.times, rtol=0, atol=1e-9)
        found = [(0.0, "")]
        for name, mine in self.values.items():
            theirs = other.values[name]
            size = max(float(np.ptp(mine)), 1e-3 * float(np.max(np.abs(mine))), 1e-4)
            found.append((float(np.max(np.abs(mine - theirs))) / size, name))
        return max(found)


def run(case: CaseDocument, until: float, watch: Iterable[str] = ()) -> Run:
    """A time-domain run by ANDES of the System TENSA builds of ``case``."""
    built = build_system(case)
    assert built.left_out == []
    return run_system(built.system, until, watch)


def run_system(ss: Any, until: float, watch: Iterable[str] = ()) -> Run:
    """The voltages (kV and degrees against bus 4), the speeds (Hz) and the powers the machines
    and the unit's converter give (MW, MVAr) through a time-domain run of ANDES."""
    import numpy as np

    ss.files.no_output = True
    # A load draws what it is told to, whatever the voltage, down to its own lower limit.
    ss.PQ.config.update({"p2p": 1, "p2i": 0, "p2z": 0, "q2q": 1, "q2i": 0, "q2z": 0})
    ss.TDS.config.criteria = 0
    ss.TDS.config.fixt = 1
    ss.TDS.config.tstep = STEP
    ss.TDS.config.honest = 1
    ss.TDS.config.tol = 1e-9
    ss.TDS.config.no_tqdm = 1
    ss.TDS.config.tf = until
    ss.PFlow.config.tol = 1e-12
    result = Run()
    kinds = [ss.models[kind] for kind in watch]
    factorise_new_patterns()
    assert ss.setup()
    assert ss.PFlow.run()

    def look(_t: float, system: Any) -> None:
        # Never a shorter step than the one asked for: the two runs would part there.
        system.TDS.deltatmin = STEP
        for model in kinds:
            for name, block in model.discrete.items():
                for flag in ("zl", "zu", "zlr", "zur"):
                    if name.endswith("_db") or not hasattr(block, flag):
                        continue
                    if np.any(np.asarray(getattr(block, flag)) == 1):
                        result.hit.add(f"{model.class_name}.{name}.{flag[1:]}")

    ss.TDS.callpert = look
    assert ss.TDS.run()
    assert ss.dae.t >= until - 1e-6, "the run stopped short"
    ts, base = ss.dae.ts, float(ss.config.mva)
    result.times = np.array(ts.t)
    volts = np.array(ss.Bus.Vn.v)
    result.values = {f"V{n} kV": ts.y[:, a] * volts[n - 1] for n, a in enumerate(ss.Bus.v.a, 1)}
    angle = np.degrees(ts.y[:, ss.Bus.a.a] - ts.y[:, [ss.Bus.a.a[3]]])
    result.values |= {f"angle {n + 1} deg": angle[:, n] for n in range(3)}
    for name, model in ss.models.items():
        if not model.n:
            continue
        if model.group == "SynGen":
            for at in range(model.n):
                result.values[f"{name} {at} Hz"] = ts.x[:, model.omega.a[at]] * 60.0
                result.values[f"{name} {at} MW"] = ts.y[:, model.Pe.a[at]] * base
                result.values[f"{name} {at} MVAr"] = ts.y[:, model.Qe.a[at]] * base
        elif model.group in ("RenGen", "DG", "Motor"):
            for own, unit in (("Pe", "MW"), ("Qe", "MVAr"), ("p", "MW"), ("q", "MVAr")):
                if (variable := getattr(model, own, None)) is not None and hasattr(variable, "a"):
                    result.values[f"{name} {unit}"] = ts.y[:, variable.a[0]] * base
    return result
