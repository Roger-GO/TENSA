"""The voltage a power flow starts from at each bus, by one rule for every engine.

A solver looks for its solution from a first guess. Behind a transformer that turns the phase by
150 degrees a guess of 0 degrees is far from any state the network can be in, and the solver then
stops, or ends at a voltage near zero that meets the equations and no real network would hold. A
bus the case gives a voltage starts there. Any other, and with ``afresh`` every bus, starts at the
voltage a unit holds there, or at 1 pu, and at the angle a linear flow of the active powers
gives it.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from tensa.engines.case_doc import CaseDocument, LineRecord, TransformerRecord, system_base
from tensa.engines.joined import jumper_ends
from tensa.engines.language.holding import holding
from tensa.engines.language.running import as_it_runs
from tensa.engines.to_earth import branch_scale

#: The buses of the three phases behind a ``Fortescue``, with the degrees each lags its first bus.
_PHASES = {"busa": 0.0, "busb": 120.0, "busc": -120.0}

#: The least reactance of a branch here, per unit: two buses joined by less have one angle.
_LEAST_X = 1e-6
#: The largest angle, in radians, that is taken for an answer of the linear flow.
_MOST_ANGLE = 100.0
#: A bus under this at the end of a power flow stands on the lower branch of its voltage curve or
#: at the false solution of 0 pu, unless there is nothing better to be found.
COLLAPSED_PU = 0.5


def started_again(found_nothing: bool) -> str:
    """What is said of a power flow that was solved from the network's own start."""
    return (
        f"From the voltages the case stores, the power flow "
        f"{'finds no solution' if found_nothing else 'ends with a bus near zero voltage'}. It was "
        "solved from a start worked out from the network."
    )


def starting_voltages(document: CaseDocument, *, afresh: bool = False) -> dict[int, tuple[float, float]]:
    """The magnitude in per unit and the angle in degrees each bus starts at, by its number.

    What the case gives stands, unless ``afresh`` leaves it out: a solver that got nowhere from
    there starts again from the network alone.
    """
    held = holding(document).volts
    holds: dict[int, float] = {}
    turned: dict[int, float] = {}
    references = {bus.number for bus in document.buses if bus.type == "ref"}
    for unit in document.generators:
        if unit.in_service and unit.key in held:
            holds.setdefault(unit.bus, held[unit.key])
        if unit.in_service and unit.bus in references and unit.angle_set_deg is not None:
            turned.setdefault(unit.bus, unit.angle_set_deg)

    size: dict[int, float] = {}
    angle: dict[int, float] = {}
    for bus in document.buses:
        given = None if afresh else bus.v_pu
        size[bus.number] = given if given is not None else holds.get(bus.number, 1.0)
        if not afresh and bus.angle_deg is not None:
            angle[bus.number] = bus.angle_deg
        elif bus.number in references:
            angle[bus.number] = turned.get(bus.number, bus.angle_deg or 0.0)
    if len(angle) < len(document.buses):
        angle |= _linear_angles(as_it_runs(document), size, angle)
    return {number: (size[number], angle[number]) for number in size}


def _linear_angles(
    document: CaseDocument, size: dict[int, float], known: dict[int, float]
) -> dict[int, float]:
    """The angle in degrees of every bus that is not in ``known``, from a flow of the active
    powers through the reactances. A part with no known angle turns about its first bus.
    ``size`` is the voltage at which the shunts draw."""
    base = system_base(document)
    vn = {bus.number: bus.vn_kv for bus in document.buses}
    place = {bus.number: i for i, bus in enumerate(document.buses)}
    ends: list[tuple[int, int]] = []
    susceptance: list[float] = []
    shift: list[float] = []
    branches: list[LineRecord | TransformerRecord] = [*document.lines, *document.transformers]
    for branch in branches:
        if not branch.in_service:
            continue
        x = (branch.x_pu or 0.0) * branch_scale(branch, vn, base)
        ends.append((place[branch.from_bus], place[branch.to_bus]))
        susceptance.append(1.0 / (x if abs(x) > _LEAST_X else _LEAST_X))
        turn = branch.shift_deg if isinstance(branch, TransformerRecord) else None
        shift.append(np.radians(turn or 0.0))
    number_of = {bus.key: bus.number for bus in document.buses}
    for one_end, other in jumper_ends(document).values():
        ends.append((place[number_of[one_end]], place[number_of[other]]))
        susceptance.append(1.0 / _LEAST_X)
        shift.append(0.0)
    for device in document.devices:
        if device.kind != "Fortescue" or not device.in_service:
            continue
        # The three phases of a network stand a third of a turn apart.
        given = device.params.get("x")
        size_x = abs(given) if isinstance(given, int | float) else 0.0
        for own, behind in _PHASES.items():
            ends.append((place[number_of[str(device.refs["bus"])]], place[number_of[str(device.refs[own])]]))
            susceptance.append(1.0 / max(size_x, _LEAST_X))
            shift.append(np.radians(behind))

    injected = np.zeros(len(place))
    for unit in document.generators:
        injected[place[unit.bus]] += (unit.p_mw or 0.0) / base if unit.in_service else 0.0
    for load in document.loads:
        injected[place[load.bus]] -= (load.p_mw or 0.0) / base if load.in_service else 0.0
    for shunt in document.shunts:
        drawn = (shunt.g_mw or 0.0) * size[shunt.bus] ** 2 / base
        injected[place[shunt.bus]] -= drawn if shunt.in_service else 0.0

    count = len(place)
    angles = np.zeros(count)
    fixed = np.zeros(count, dtype=bool)
    for number, degrees in known.items():
        angles[place[number]], fixed[place[number]] = np.radians(degrees), True
    one = np.asarray(ends, dtype=int).reshape(-1, 2)
    b, turn_by = np.asarray(susceptance), np.asarray(shift)
    _hold_one_of_each_part(fixed, one)
    solved = _solved(one, b, turn_by, injected, angles, fixed)
    if solved is None:
        # Reactances of either sign can cancel at a bus. Their sizes never do.
        solved = _solved(one, np.abs(b), turn_by, injected, angles, fixed)
    found = angles if solved is None else solved
    return {number: float(np.degrees(found[i])) for number, i in place.items() if number not in known}


def _solved(one: Any, b: Any, turn_by: Any, injected: Any, angles: Any, fixed: Any) -> Any | None:
    """The angles of the linear flow in radians, or ``None`` where it has no single answer."""
    import warnings

    from scipy.sparse import coo_matrix  # type: ignore[import-untyped]
    from scipy.sparse.linalg import (  # type: ignore[import-untyped]
        MatrixRankWarning,
        spsolve,
    )

    count = len(angles)
    # The flow from a to b is b (angle_a - angle_b - shift).
    rows = np.concatenate([one[:, 0], one[:, 1], one[:, 0], one[:, 1]])
    columns = np.concatenate([one[:, 0], one[:, 1], one[:, 1], one[:, 0]])
    matrix = coo_matrix((np.concatenate([b, b, -b, -b]), (rows, columns)), shape=(count, count)).tocsr()
    drive, answer = injected.copy(), angles.copy()
    np.add.at(drive, one[:, 0], b * turn_by)
    np.add.at(drive, one[:, 1], -b * turn_by)
    free = np.flatnonzero(~fixed)
    if not len(free):
        return answer
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", MatrixRankWarning)
        found = np.atleast_1d(
            spsolve(matrix[free][:, free].tocsc(), (drive - matrix @ angles)[free])
        )
    # A flow turned by more than some full turns is the noise of a matrix that has no inverse.
    if not np.isfinite(found).all() or np.abs(found).max() > _MOST_ANGLE:
        return None
    answer[free] = found
    return answer


def _hold_one_of_each_part(fixed: Any, ends: Any) -> None:
    """Mark the first bus of each connected part in which no angle is known."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components  # type: ignore[import-untyped]

    count = len(fixed)
    links = coo_matrix((np.ones(len(ends)), (ends[:, 0], ends[:, 1])), shape=(count, count))
    _parts, part = connected_components(links, directed=False)
    has = set(part[fixed].tolist())
    for i in range(count):
        if part[i] not in has:
            has.add(part[i])
            fixed[i] = True


__all__ = ["COLLAPSED_PU", "started_again", "starting_voltages"]
