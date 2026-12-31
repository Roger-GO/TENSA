"""Loads that vary with the voltage, in ANDES's power flow.

The case says what a load draws at 1 pu and how much of it is a constant impedance, current
and power. ANDES's power flow holds every load at one power, and its ``ZIP`` splits that power
at the voltage found. So the power each such load is held at is set here to what it draws at
the voltage of its bus, and the power flow solved again, until the two agree: the solution is
then the one an engine finds that has the dependence in its equations.

What such a load is in a run is here too: the shares of the case, or one law for all of it where
the run asks for that, and the steps and switches of the load as they act on its ``ZIP``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np

#: The attribute of a System that holds its loads of this kind.
_HELD = "tensa_voltage_loads"

#: The shares of a ``ZIP``: percent of the power at the voltage of the power flow.
_SHARES = tuple(f"k{letter}{own}" for letter in "pq" for own in "zip")

#: The attribute of a System that holds the shares of the case while a run has others.
_CASE_SHARES = "tensa_case_shares"

#: The attribute of a System whose events act on the ``ZIP`` of a load.
_FOLLOWED = "tensa_events_reach_zip"

#: The name ANDES's own messages about its loads and events go under.
_log = logging.getLogger("andes.tensa.loads")

#: Rounds of the power flow before the loads are said not to settle. A round takes the error
#: down by the part of a load's change that its own voltage gives back, a few percent far from
#: the nose of the network and all of it at the nose.
MOST_ROUNDS = 60


@dataclass(frozen=True)
class VoltageLoads:
    """The loads with a ``ZIP`` of a System, and their parts at 1 pu, per unit of the system."""

    buses: list[int | str]
    pq: list[int | str]
    zip: list[int | str]
    #: One row for each load: constant impedance, constant current, constant power.
    p: Any
    q: Any
    #: The parameters of each ``PQ`` and ``ZIP`` as they were before a power flow wrote what the
    #: load draws in their place, by model and idx.
    given: dict[tuple[str, str], dict[str, float]] = field(default_factory=dict)


def hold_voltage_loads(
    ss: Any, loads: list[tuple[int | str, int | str, int | str, list[float], list[float]]]
) -> None:
    """Keep on ``ss`` the bus, ``PQ`` and ``ZIP`` of each load and its parts at 1 pu."""
    if loads:
        buses, pq, splits, p, q = zip(*loads, strict=True)
        setattr(
            ss, _HELD, VoltageLoads(list(buses), list(pq), list(splits), np.array(p), np.array(q))
        )


def voltage_loads(ss: Any) -> VoltageLoads | None:
    """The loads :func:`hold_voltage_loads` kept on ``ss``."""
    found: VoltageLoads | None = getattr(ss, _HELD, None)
    return found


def _keep_what_was_given(ss: Any, loads: VoltageLoads) -> None:
    for model, devices, params in (("PQ", loads.pq, ("p0", "q0")), ("ZIP", loads.zip, _SHARES)):
        for param in params:
            values = getattr(ss, model).get(param, devices, attr="v")
            for idx, value in zip(devices, values, strict=True):
                loads.given.setdefault((model, str(idx)), {})[param] = float(value)


def loads_as_given(ss: Any) -> dict[tuple[str, str], dict[str, float]]:
    """What the case says of each load a power flow or a run has changed, by model and idx."""
    held: dict[str, Any] = getattr(ss, _CASE_SHARES, {})
    given = {
        ("ZIP", str(idx)): {name: float(values[at]) for name, values in held.items()}
        for at, idx in enumerate(ss.ZIP.idx.v if held else ())
    }
    loads = voltage_loads(ss)
    return given if loads is None else given | loads.given


def _set_at_the_voltage(ss: Any, loads: VoltageLoads) -> float:
    """Hold each load at what it draws at the voltage of its bus; the largest change, in pu."""
    if not loads.given:
        _keep_what_was_given(ss, loads)
    v = np.asarray(ss.Bus.get("v", loads.buses), dtype=float)
    at = np.stack((v**2, v, np.ones_like(v)), axis=1)
    largest = 0.0
    for letter, parts in (("p", loads.p), ("q", loads.q)):
        drawn = parts * at
        power = drawn.sum(axis=1)
        before = np.asarray(ss.PQ.get(f"{letter}0", loads.pq), dtype=float)
        largest = max(largest, float(np.max(np.abs(power - before))))
        ss.PQ.set(f"{letter}0", loads.pq, value=power, attr="v")
        whole = np.where(power == 0.0, 1.0, power)
        for own, column in zip("zip", drawn.T, strict=True):
            name = f"k{letter}{own}"
            # Nothing drawn has no shares to work out: those of the case stay.
            kept = np.asarray(ss.ZIP.get(name, loads.zip, attr="v"), dtype=float)
            share = np.where(power == 0.0, kept, 100.0 * column / whole)
            ss.ZIP.set(name, loads.zip, value=share, attr="v")
    return largest


def solve_with_voltage_loads(ss: Any, solve: Callable[[], None]) -> bool:
    """Call ``solve``, a run of the power flow of ``ss``, until its loads have settled.

    Whether they did, which is always so on a System with no such load. A run that does not
    converge ends it. The iterations of every round are counted.
    """
    give_shares_back(ss)
    solve()
    loads = voltage_loads(ss)
    if loads is None:
        return True
    tolerance = min(float(ss.PFlow.config.tol), 1e-6)
    for _ in range(MOST_ROUNDS):
        if not bool(getattr(ss.PFlow, "converged", False)):
            return True
        if _set_at_the_voltage(ss, loads) <= tolerance:
            return True
        before = int(getattr(ss.PFlow, "niter", 0))
        solve()
        ss.PFlow.niter += before
    return False


# ----- the same loads in a run -----


def give_shares_back(ss: Any) -> None:
    """Have each ``ZIP`` follow the shares of the case again."""
    held: dict[str, Any] | None = getattr(ss, _CASE_SHARES, None)
    if held is not None:
        for name, values in held.items():
            getattr(ss.ZIP, name).v[:] = values
        delattr(ss, _CASE_SHARES)


def give_one_law(ss: Any, own: str) -> None:
    """Have each ``ZIP`` of a System that is set up follow one law in a run: ``z`` for constant
    impedance, ``p`` for constant power. :func:`give_shares_back` undoes it."""
    give_shares_back(ss)
    if not ss.ZIP.n:
        return
    setattr(ss, _CASE_SHARES, {name: np.array(getattr(ss.ZIP, name).v) for name in _SHARES})
    for name in _SHARES:
        getattr(ss.ZIP, name).v[:] = 100.0 if name.endswith(own) else 0.0


def let_events_reach_zip(ss: Any) -> None:
    """Have a step of a load that has a ``ZIP``, and a switch of it, act on what it draws.

    The events of a case name the ``PQ``, which the ``ZIP`` replaces when a run starts: it is
    out of service from then on, so a change of its power reaches no equation and a switch puts
    it back in beside the ``ZIP``. A change of the power is taken here from the ``PQ``, where it
    is written, to the parts of the ``ZIP``, each in its share of the power at the voltage the
    run started from. A switch turns the ``ZIP`` off or on. A second call changes nothing.
    """
    if getattr(ss, _FOLLOWED, False) or not ss.ZIP.n:
        return
    setattr(ss, _FOLLOWED, True)
    place = {idx: at for at, idx in enumerate(ss.ZIP.pq.v)}
    alter, toggle = ss.Alter, ss.Toggle

    def reached(event: Any, is_time: Any) -> dict[int, int]:
        """The events that act now on such a load, each with the place of its ``ZIP``."""
        return {
            at: place[event.dev.v[at]]
            for at in range(event.n)
            if is_time[at] and event.u.v[at] and event.dev.v[at] in place
            and event.model.v[at] in ("PQ", "StaticLoad")
        }  # fmt: skip

    def altered(is_time: Any, own: Callable[[Any], Any] = alter.t.callback) -> Any:
        acted = own(is_time)
        for at, load in reached(alter, is_time).items():
            if alter.src.v[at] in ("Ppf", "Qpf"):
                _draw(ss, load)
        return acted

    def toggled(is_time: Any, own: Callable[[Any], Any] = toggle.t.callback) -> Any:
        here = reached(toggle, is_time)
        others = np.array(is_time, copy=True)
        others[list(here)] = False
        acted = own(others)
        for at, load in here.items():
            on = 1 - int(ss.ZIP.u.v[load])
            ss.set_status("ZIP", ss.ZIP.idx.v[load], on)
            _draw(ss, load)
            _log.info(
                "<Toggle %s>: load %s status changed to %d at t=%s sec.",
                toggle.idx.v[at], toggle.dev.v[at], on, toggle.t.v[at],
            )  # fmt: skip
        return acted or bool(here)

    alter.t.callback = altered
    toggle.t.callback = toggled


def _draw(ss: Any, load: int) -> None:
    """Have the ``ZIP`` at a place draw the power its ``PQ`` stands at, in its shares."""
    split = ss.ZIP
    v0 = float(split.v0.v[load])
    for letter, source in (("p", "Ppf"), ("q", "Qpf")):
        power = float(ss.PQ.get(source, split.pq.v[load], attr="v")) * float(split.u.v[load])
        for own, at_v0 in (("p", 1.0), ("i", v0), ("z", v0**2)):
            share = float(getattr(split, f"k{letter}{own}").v[load]) / 100.0
            getattr(split, f"{letter}{own}0").v[load] = power * share / at_v0


__all__ = [
    "VoltageLoads",
    "give_one_law",
    "give_shares_back",
    "hold_voltage_loads",
    "let_events_reach_zip",
    "loads_as_given",
    "solve_with_voltage_loads",
    "voltage_loads",
]
