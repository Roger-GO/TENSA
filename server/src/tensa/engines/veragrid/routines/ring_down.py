"""The oscillations of a simulated response, by VeraGrid's matrix pencil method.

VeraGrid's own driver for this simulates electromagnetic transients of a fraction of a second.
Here its method is given the rotor speeds of its RMS simulation, which carry the swings of the
machines. The functions of the method are called one by one, since the choices the driver makes
between them do not suit swings: it takes the number of modes with the most energy for each,
which is one mode where there are two, it takes two swings half a hertz apart for one, and it
leaves out any that is gone well before the record ends.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from tensa.core.errors import AndesAppError, ElementValidationError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.distributed_slack import islands
from tensa.engines.routines import Answer
from tensa.engines.series_names import build_name
from tensa.engines.veragrid.keymap import KeyMap
from tensa.engines.veragrid.rms import _check_machines

_METHOD = (
    "VeraGrid's RMS simulation of the load step, and its matrix pencil method on the speeds of "
    "the machines after it."
)
# What a mode carries of the energy of the signal, at the least, to be listed.
_LEAST_SHARE = 1.0e-4
# The part of the signal that a set of poles may miss and still count as giving it back.
_FIT = 1.0e-3
# Patterns and singular values smaller than this part of the largest are the noise of the solver.
_FLOOR = 1.0e-6
_MOST_PATTERNS = 20
# Samples in a period of the fastest swing that is looked for.
_SAMPLES_A_PERIOD = 10.0
_LEAST_SAMPLES = 64
_MOST_SAMPLES = 1200
_LONGEST_STEP_S = 0.01


def _poles(signals: Any, step: float) -> tuple[Any, Any]:
    """The poles of the signals by VeraGrid's pencil, and what each carries of them.

    Every number of poles is tried up to what the signals hold, and the fewest that give them
    back as well as any are kept.
    """
    from VeraGridEngine.Simulations.SmallSignalStabilityEmt import era_matrix_pencil_core as era
    from VeraGridEngine.Simulations.SmallSignalStabilityEmt.era_matrix_pencil_options import (
        EraMatrixPencilOptions,
    )

    options = EraMatrixPencilOptions()
    # The poles are those of the few patterns the machines swing in, however many they are.
    left, sizes, _right = np.linalg.svd(signals, full_matrices=False)
    patterns = min(_MOST_PATTERNS, int(np.sum(sizes > _FLOOR * sizes[0])))
    reduced = left[:, :patterns] * (sizes[:patterns] / sizes[0])
    windows = era.build_block_hankel_matrix(reduced, era.compute_block_rows(len(reduced), options))
    split = era.compute_svd_decomposition(windows, options)
    values = split.get_singular_values()
    most = min(options.get_max_modes(), int(np.sum(values > _FLOOR * values[0])), len(values) - 1)
    tried: list[tuple[float, Any, Any]] = []
    for order in range(1, most + 1):
        later, sooner = era.build_square_tls_pencil(split.get_right_vectors(), order)
        poles = era.solve_tls_gevp(v2_matrix=later, v1_matrix=sooner)
        poles = poles[np.abs(poles) > 1.0e-6]
        if not len(poles):
            continue
        weights, error = era.solve_modal_residues(signals, poles)
        if math.isfinite(error):
            tried.append((error, poles, weights))
    if not tried:
        return np.zeros(0, dtype=complex), np.zeros(0)
    enough = max(2.0 * min(error for error, _poles, _weights in tried), _FIT)
    _error, poles, weights = next(one for one in tried if one[0] <= enough)
    shares = era.compute_modal_energies(signals, poles, weights)
    return np.log(poles) / step, shares


def find_modes(
    times: Any, signals: Any, from_hz: float, to_hz: float, solved_step: float | None = None
) -> list[dict[str, float]]:
    """The oscillating modes of signals sampled evenly, one row for each pair of poles.

    ``solved_step`` is the step of the trapezoidal rule the signals were solved with. The rule
    slows every swing down, by 0.8 % for one of 5 Hz at 0.01 s, in a way that is known and is
    taken out here.
    """
    signals = np.asarray(signals, dtype=float)
    size = float(np.max(np.abs(signals)))
    if size == 0.0:
        return []
    poles, shares = _poles(signals / size, float(times[1] - times[0]))
    if solved_step:
        poles = np.tanh(poles * solved_step / 2.0) * 2.0 / solved_step
    kept = [
        (complex(pole), float(share))
        for pole, share in zip(poles, shares, strict=True)
        if pole.imag > 0.0
        and from_hz <= pole.imag / (2.0 * math.pi) <= to_hz
        and share >= _LEAST_SHARE
    ]
    total = math.fsum(share for _pole, share in kept)
    kept.sort(key=lambda one: -one[1])
    return [
        {
            "mode": place,
            "real": pole.real,
            "imag": pole.imag,
            "frequency_hz": pole.imag / (2.0 * math.pi),
            "damping_pct": -100.0 * pole.real / abs(pole),
            "energy_pct": 100.0 * share / total,
        }
        for place, (pole, share) in enumerate(kept, start=1)
    ]


def _relative_speeds(document: CaseDocument, keys: KeyMap, traces: dict[str, Any]) -> tuple[Any, int]:
    """The speeds less the mean of their network, and how many machines are alone on theirs."""
    values = {row["name"]: row["values"] for row in traces["variables"]}
    island = islands(document)
    together: dict[int, list[Any]] = {}
    for record in document.generators:
        name = build_name("rotor_speed", record.key)
        # A unit apart from every network is left out of the simulation.
        if keys.generators[record.key].active and name in values:
            speed = np.array(values[name], dtype=float)
            together.setdefault(island[record.bus], []).append(speed)
    columns: list[Any] = []
    alone = 0
    for speeds in together.values():
        if len(speeds) == 1:
            alone += 1
            columns.append(speeds[0] - 1.0)
            continue
        mean = np.mean(speeds, axis=0)
        columns.extend(speed - mean for speed in speeds)
    return np.column_stack(columns), alone


def _out_of_step(document: CaseDocument, keys: KeyMap, traces: dict[str, Any]) -> int | None:
    """The first sample where two machines of one network are over a turn apart."""
    values = {row["name"]: row["values"] for row in traces["variables"]}
    island = islands(document)
    together: dict[int, list[Any]] = {}
    for key, unit in keys.generators.items():
        name = build_name("rotor_angle", key)
        if unit.active and name in values:
            at = island[int(str(unit.bus.code))]
            together.setdefault(at, []).append(np.array(values[name], dtype=float))
    firsts = [
        int(np.argmax(apart))
        for angles in together.values()
        if (apart := np.ptp(np.array(angles), axis=0) > 2.0 * math.pi).any()
    ]
    return min(firsts, default=None)


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Step the load at a tenth of the time, and look for the modes in what follows."""
    _exchange, document, _grid, keys = state.require()
    key = str(options["load"])
    record = next((load for load in document.loads if load.key == key), None)
    if record is None or key not in keys.loads:
        raise ElementValidationError(f"unknown load key {key!r}")
    if not keys.loads[key].active:
        raise ElementValidationError(f"load {key} is out of service, so it cannot step")
    p_mw, q_mvar = float(record.p_mw or 0.0), float(record.q_mvar or 0.0)
    change = float(options["load_step_pct"]) / 100.0
    if change == 0.0 or (p_mw == 0.0 and q_mvar == 0.0):
        raise ElementValidationError(f"the step leaves load {key} as it is, so nothing swings")
    from_hz, to_hz = float(options["from_hz"]), float(options["to_hz"])
    if from_hz >= to_hz:
        raise ElementValidationError(f"from_hz {from_hz:g} must be below to_hz {to_hz:g}")
    _check_machines(keys)

    t_end = float(options["t_end"])
    begin = t_end / 10.0
    # The samples are a whole number of steps apart, and there are enough of them.
    apart = min(1.0 / (_SAMPLES_A_PERIOD * to_hz), 0.9 * t_end / (2 * _LEAST_SAMPLES))
    every = max(1, math.ceil(apart / _LONGEST_STEP_S))
    step = apart / every
    notes = list(state.notes)
    try:
        found = state.run_tds(
            t_end=t_end,
            step=step,
            disturbances=[
                {
                    "kind": "load_step",
                    "target": key,
                    "t": begin,
                    "p_mw": p_mw * (1.0 + change),
                    "q_mvar": q_mvar * (1.0 + change),
                }
            ],
            load_model=options["load_model"],
        )
    except AndesAppError as error:
        return Answer(_METHOD, converged=False, status=str(error), notes=notes)
    notes.extend(found["notes"])
    if not found["converged"]:
        return Answer(_METHOD, converged=False, status=found["message"], notes=notes)

    times = np.array(found["traces"]["t"], dtype=float)
    if (lost := _out_of_step(document, keys, found["traces"])) is not None:
        return Answer(
            _METHOD,
            converged=False,
            status=(
                f"the machines lose synchronism {times[lost] - begin:.3g} s after the step, so "
                "they do not swing about an operating point"
            ),
            notes=notes,
        )
    speeds, alone = _relative_speeds(document, keys, found["traces"])
    first = int(np.searchsorted(times, begin + 1.5 * step))
    times, speeds = times[first::every], speeds[first::every]
    if len(times) > _MOST_SAMPLES:
        times, speeds = times[:_MOST_SAMPLES], speeds[:_MOST_SAMPLES]
        notes.append(f"The modes are looked for up to {times[-1]:.4g} s.")
    notes.append(
        "The speeds are taken less the mean of the machines on the same network, which leaves "
        "out the motion they share."
    )
    if alone:
        notes.append(
            "One machine is alone on its network; its own speed is taken."
            if alone == 1
            else f"{alone} machines are alone on their networks; their own speeds are taken."
        )
    seen = float(times[-1] - times[0])
    notes.append(
        f"A mode with less than {100.0 * _LEAST_SHARE:g} % of the energy of the signal is left "
        "out."
    )
    if from_hz * seen < 2.0:
        notes.append(
            f"A swing slower than {2.0 / seen:.3g} Hz shows less than twice in the {seen:.3g} s "
            "after the step, which is too little to trust its damping."
        )
    rows = find_modes(times, speeds, from_hz, to_hz, step)
    return Answer(
        method=_METHOD,
        status="solved" if rows else f"no oscillation from {from_hz:g} to {to_hz:g} Hz was found",
        summary={
            "modes": len(rows),
            "least_damping_pct": min((row["damping_pct"] for row in rows), default=None),
        },
        tables={"modes": rows},
        notes=notes,
    )


__all__ = ["find_modes", "run"]
