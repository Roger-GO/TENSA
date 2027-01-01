"""What the dynamic models of a VeraGrid problem do at the point they start from.

VeraGrid sets each model to the power flow and keeps its limits. A model the power flow asks more
of than its limits allow then leaves that point at once, with nothing acting on it, and VeraGrid
says nothing of it. Here the start of a problem is read before its first step: an equation of a
unit that does not hold there, or a state that moves, is such a model. Where the equation is that
of a limit, the two sides of the limit say where the model starts and what it may have.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from itertools import chain
from typing import Any

import numpy as np

from tensa.engines.beyond_limits import Beyond, said_of_starts
from tensa.engines.case_doc import CaseDocument, DeviceRecord, GeneratorRecord
from tensa.engines.keys import named
from tensa.engines.language.plain import unit_of
from tensa.engines.veragrid.keymap import KeyMap
from tensa.engines.veragrid.rms_solver import nodes_of, stops_of

#: A start within this part of the limit is on it.
_NEAR = 1e-4

#: What an equation or a slope may be at most where the models stand still. The start is as exact
#: as the power flow, and ANDES holds its own to the same.
_STILL = 1e-4


def _beyond(
    key: str, variable: Any, start: float, limit: float, devices: Iterable[DeviceRecord], base: float
) -> Beyond:
    """The model of the unit ``key`` whose ``variable`` starts beyond ``limit``, with both as the
    case has them. VeraGrid has some limits on the base of the system ``base``, where the case
    gives them on the rating of the machine; the parameter that is the limit on either says which.

    The name VeraGrid gives a variable can have the models of the unit in it, its own last. Where
    it has none, the model is the one that gives this limit."""
    of_unit = list(devices)
    ratings = [v for d in of_unit if isinstance(v := d.params.get("Sn"), int | float) and v > 0]
    rating = ratings[0] if ratings else base
    giving = {
        (device.kind, scale)
        for device in of_unit
        for value in device.params.values()
        for scale in (1.0, rating / base)
        if isinstance(value, int | float) and math.isclose(value * scale, limit, rel_tol=1e-9)
    }
    called = re.split(r"[^0-9A-Z]+", str(variable.name).upper().replace("_", " "))
    of_it = [device.kind for device in of_unit if device.kind.upper() in called]
    if of_it:
        kind = max(of_it, key=lambda kind: called.index(kind.upper()))
        giving = {(of, scale) for of, scale in giving if of == kind}
        name = f"the {kind} of {key}"
    else:
        kinds = {kind for kind, _ in giving}
        name = f"the {kinds.pop()} of {key}" if len(kinds) == 1 else f"a model of {key}"
    scales = {scale for _, scale in giving}
    if len(scales) != 1:
        return Beyond(name, start > limit)
    scale = scales.pop()
    return Beyond(name, start > limit, start / scale, limit / scale)


def _values(problem: Any, x: Any) -> dict[int, float]:
    """The value at the start of everything an equation has in it."""
    found = {
        uid: float(problem._parameters_values[place].value)
        for uid, place in problem._uid2idx_params.items()
    }
    runtime = problem.variable_parameters_values
    found |= {uid: float(runtime[place]) for uid, place in problem._uid2idx_event_params.items()}
    found |= {uid: float(x[place]) for uid, place in problem.uid2idx_vars.items()}
    found[problem._glob_time.uid] = 0.0
    return found | dict.fromkeys(problem._external_time_uids, 0.0)


def _limits_in(equation: Any, at: Mapping[int, float]) -> Iterator[tuple[float, float]]:
    """The two sides of each comparison in an equation. VeraGrid writes a limit as a step at the
    difference of the value and the limit."""
    for node in nodes_of(equation):
        gap: Any = node.arg if getattr(node, "op", None) == "heaviside" else None
        if getattr(gap, "op", None) == "-" and hasattr(gap, "left"):
            sides = float(gap.left.eval_uid(at)), float(gap.right.eval_uid(at))
            yield sides
            yield sides[::-1]


def _past(start: float, limit: float) -> bool:
    return abs(start - limit) > _NEAR * max(abs(limit), 1.0)


def notes_on_start(problem: Any, keys: KeyMap, document: CaseDocument) -> list[str]:
    """What a run or an analysis of ``problem`` says of the point its models start from."""
    x = np.asarray(problem.get_x0(), dtype=float)
    slopes = np.asarray(problem.rhs_state(x, problem.get_dx0()), dtype=float)
    at, places = _values(problem, x), problem.uid2idx_vars
    base = float(document.base_mva or 100.0)
    held: dict[str, list[Beyond]] = defaultdict(list)
    left: dict[str, list[Beyond]] = defaultdict(list)
    moving: dict[str, None] = {}
    units: Iterable[GeneratorRecord | DeviceRecord] = (*document.generators, *document.devices)
    records = {record.key: record for record in units}
    devices: dict[str | None, list[DeviceRecord]] = defaultdict(list)
    for device in document.devices:
        devices[unit_of(device.key, records)].append(device)
    for key, generator in keys.generators.items():
        if not generator.active or generator.rms_model is None:
            continue
        for block in generator.rms_model.get_all_blocks():
            for variable, equation in zip(block.algebraic_vars, block.algebraic_eqs, strict=True):
                amiss = abs(float(equation.eval_uid(at)))
                if amiss <= _STILL:
                    continue
                moving[key] = None
                start = at[variable.uid]
                for value, limit in _limits_in(equation, at):
                    if (
                        math.isclose(value, start, rel_tol=1e-9)
                        and math.isclose(abs(value - limit), amiss, rel_tol=1e-6)
                        and _past(value, limit)
                    ):
                        held[key].append(
                            _beyond(key, variable, value, limit, devices[key], base)
                        )
            for state, slope in zip(block.state_vars, block.state_eqs, strict=True):
                if state.uid not in places:
                    continue
                if abs(slopes[places[state.uid]]) > _STILL:
                    moving[key] = None
                stops = block.state_limits.get(state) or stops_of(state, slope)
                if not stops:
                    continue
                start = at[state.uid]
                lower, upper = (float(stop.eval_uid(at)) for stop in stops[1:])
                if (start > upper and _past(start, upper)) or (start < lower and _past(start, lower)):
                    limit = upper if start > upper else lower
                    left[key].append(
                        _beyond(key, state, start, limit, devices[key], base)
                    )
    notes = said_of_starts(
        chain.from_iterable(held.values()),
        "VeraGrid keeps the limit, so the unit leaves the power flow from the start although "
        "nothing acts on it.",
    )
    notes += said_of_starts(
        chain.from_iterable(found for key, found in left.items() if key not in moving),
        "VeraGrid lets the model stand there, and the limit holds it once it has come back.",
    )
    others = [key for key in moving if key not in held]
    if others:
        notes.append(
            f"The dynamic models of {named(others)} do not stand still at the power flow, so the "
            "values move from the start although nothing acts on them. A limit of a model that "
            "the power flow goes beyond does this."
        )
    return notes


__all__ = ["notes_on_start"]
