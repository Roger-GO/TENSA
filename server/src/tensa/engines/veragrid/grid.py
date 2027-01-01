"""The VeraGrid grid of an exchange, with its devices by TENSA key and its dynamic models."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from typing import Any

from tensa.engines.case_doc import DYNAMICS_NOTE, CaseDocument, validate_case_document
from tensa.engines.file_numbers import numbered_for_files
from tensa.engines.keys import in_order, named
from tensa.engines.language.plain import SWITCHED_SHUNT_FIXED
from tensa.engines.one_reference import balanced_at, with_one_reference
from tensa.engines.veragrid.build import NO_FREQUENCY, GridBuilder
from tensa.engines.veragrid.dynamics import attach_dynamics
from tensa.engines.veragrid.keymap import KeyMap


def _logger_sentences(logger: Any, severity: str) -> list[str]:
    """Read one severity from VeraGrid's file logger without relying on column order."""
    try:
        records = logger.to_df().to_dict(orient="records")
    except (AttributeError, TypeError, ValueError):
        return []
    sentences: list[str] = []
    for record in records:
        level = str(record.get("Severity", record.get("severity", ""))).lower()
        if severity not in level:
            continue
        text = str(record.get("Comment", record.get("Message", record))).strip()
        device = str(record.get("Device", "")).strip()
        if device and device not in text:
            text = f"{device}: {text}"
        if text:
            sentences.append(text)
    return list(dict.fromkeys(sentences))  # a study of several steps says a thing at each


#: A line of VeraGrid's log inside the text of an exception: the time, the severity, what it says.
_LOG_LINE = re.compile(r"\d{2}:\d{2}:\d{2} (\w+): *(.*?) *(?=\n|$|\d{2}:\d{2}:\d{2} \w+:)")


def reason_of(exc: BaseException) -> str:
    """What an exception of VeraGrid says, with the log it carries cut to its errors."""
    text = str(exc)
    logged = _LOG_LINE.findall(text)
    if not logged:
        return text.strip()
    said = text[: _LOG_LINE.search(text).start()].strip()  # type: ignore[union-attr]
    errors = dict.fromkeys(line for severity, line in logged if severity.lower() == "error")
    return " ".join([said, *errors]).strip()


def _of_the_case(document: CaseDocument, *, steps: bool) -> list[str]:
    """What the case itself says of what an engine is given of it.

    ``steps`` is whether the grid has the steps of the switched shunts, of which the builder
    then says what there is to say.
    """
    return [
        note
        for note in document.notes
        if note != DYNAMICS_NOTE and not (steps and note.startswith(SWITCHED_SHUNT_FIXED))
    ]


def build_grid(
    exchange: dict[str, Any],
    *,
    for_opf: bool = False,
    for_dc: bool = False,
    for_file: bool = False,
    for_factors: bool = False,
) -> tuple[Any, KeyMap, list[str]]:
    """The VeraGrid grid of the exchange's document, its devices by key, and what to say of it.

    One grid serves every study. An optimal power flow (``for_opf``) reads no dynamic models
    and takes each load as constant. ``for_dc`` is a study with DC equations alone, whose shunts
    draw what they do at 1 pu (``draw_at_one_per_unit``). ``for_file`` is the grid of the ``.veragrid`` file, which
    holds more than a study is given (see ``build.py``). ``for_factors`` is a study by the factors
    of a transfer or an outage. That and ``for_opf`` have one reference bus for each connected
    part of the network (``one_reference.py``).
    """
    document = numbered_for_files(validate_case_document(exchange["document"]))
    kept: list[str] = []
    if for_opf or for_factors:
        document, kept = with_one_reference(document)
    grid, keys, said = GridBuilder(document, for_file=for_file).build()
    notes = _of_the_case(document, steps=for_file)
    if not for_opf:
        keys.dynamics_notes = attach_dynamics(document, grid, keys)
        notes.extend(keys.dynamics_notes)
    notes.extend(said)
    if for_factors:
        notes.extend(balanced_at(kept))
    if for_opf:
        notes = [note for note in notes if not note.startswith(NO_FREQUENCY)]
        notes.extend(_loads_at_nominal(keys))
    elif not for_file:
        # An optimal power flow takes only the angle from its reference bus.
        drop_empty_references(grid)
    if for_dc:
        keys.drawn, _back = draw_at_one_per_unit(grid)
    return grid, keys, list(dict.fromkeys(notes))


def draw_at_one_per_unit(grid: Any) -> tuple[list[Any], Callable[[], None]]:
    """Have everything on the grid draw what it does at 1 pu as constant power, which is what DC
    equations have for every voltage: the shunts, and the loads that follow the voltage.

    VeraGrid's DC equations take the constant power of the loads and nothing else. What a shunt
    draws becomes a load at its bus. The answer is those loads, and what puts it all back.
    """
    import VeraGridEngine as vg

    names = ("P", "Q", "Ir", "Ii", "G", "B")
    before = [
        (load, [float(getattr(load, name)) for name in names]) for load in grid.get_loads()
    ]
    shunts = [(shunt, float(shunt.G)) for shunt in grid.get_shunts() if shunt.active and shunt.G]
    for load, (p, q, i_real, i_reactive, conductance, susceptance) in before:
        load.P, load.Q = p + i_real + conductance, q - i_reactive - susceptance
        load.Ir = load.Ii = load.G = load.B = 0.0
    drawn = []
    for shunt, mw in shunts:
        shunt.G = 0.0
        drawn.append(vg.Load(name=f"what {shunt.name} draws", P=mw))
        grid.add_load(bus=shunt.bus, api_obj=drawn[-1])

    def back() -> None:
        for load in drawn:
            grid.delete_injection_device(load)
        for load, values in before:
            for name, value in zip(names, values, strict=True):
                setattr(load, name, value)
        for shunt, mw in shunts:
            shunt.G = mw

    return drawn, back


def loads_as_constant_power(loads: Iterable[Any], v_pu: Callable[[Any], float]) -> int:
    """Make each load one of constant power, at what it takes at the voltage ``v_pu`` gives for
    it, and answer how many depended on the voltage."""
    varying = 0
    for load in loads:
        current, admittance = complex(load.Ir, -load.Ii), complex(load.G, -load.B)
        if not current and not admittance:
            continue
        v = v_pu(load)
        total = complex(load.P, load.Q) + current * v + admittance * v**2
        load.P, load.Q = total.real, total.imag
        load.Ir = load.Ii = load.G = load.B = 0.0
        varying += 1
    return varying


def _loads_at_nominal(keys: KeyMap) -> list[str]:
    """Make each load what a dispatch serves: constant power, at what it takes at 1 pu."""
    varying = loads_as_constant_power(keys.loads.values(), lambda _load: 1.0)
    if not varying:
        return []
    return [
        f"Loads that depend on the voltage: {varying}. The optimal power flow takes them as "
        "constant, at what they take at 1 pu."
    ]


def drop_empty_references(grid: Any) -> list[Any]:
    """Takes the reference off each bus that has no unit in service, and answers those buses.

    A reference bus is a source for VeraGrid with or without a unit. One without holds
    nothing here, so no power comes from a unit the case does not have.
    """
    supplied = {id(unit.bus) for unit in grid.get_generators() if unit.active}
    dropped = [bus for bus in grid.buses if bus.is_slack and id(bus) not in supplied]
    for bus in dropped:
        bus.is_slack = False
    return dropped


def leave_out_unreferenced(grid: Any, keys: KeyMap) -> list[str]:
    """Switch off each part of the network without a reference bus that has a unit in service,
    and answer the keys of its buses that were in service.

    For a study that measures from the reference buses. Where a part has none, VeraGrid's
    power flow lets a unit there that holds a voltage take the place, or gives the part no
    voltage at all, and a method that then solves for every other bus has nothing to hold.
    """
    drop_empty_references(grid)
    near: dict[int, list[Any]] = {}
    for branch in grid.get_branches():
        first, second = branch.bus_from, branch.bus_to
        if branch.active and first.active and second.active:
            near.setdefault(id(first), []).append(second)
            near.setdefault(id(second), []).append(first)
    waiting = [bus for bus in grid.buses if bus.active and bus.is_slack]
    reached = {id(bus) for bus in waiting}
    while waiting:
        for bus in near.get(id(waiting.pop()), []):
            if id(bus) not in reached:
                reached.add(id(bus))
                waiting.append(bus)
    left_out = [key for key, bus in keys.buses.items() if bus.active and id(bus) not in reached]
    for key in left_out:
        keys.buses[key].active = False
    return left_out


def splitting_branches(grid: Any) -> set[int]:
    """The branches (by ``id``) whose loss alone splits the network."""
    import networkx as nx

    graph = nx.MultiGraph()
    for branch in grid.get_branches():
        first, second = branch.bus_from, branch.bus_to
        if branch.active and first.active and second.active and first is not second:
            graph.add_edge(id(first), id(second), key=id(branch))
    simple = nx.Graph(graph)
    return {
        next(iter(graph[first][second]))
        for first, second in nx.bridges(simple)
        if graph.number_of_edges(first, second) == 1
    }


def not_among_the_outages(branches: dict[str, Any], split: set[int]) -> list[str]:
    """What a study says of the branches (by key) it does not take out as they split the network."""
    left = sorted((key for key, branch in branches.items() if id(branch) in split), key=in_order)
    if not left:
        return []
    return [f"These branches are not taken out, as the loss of one splits the network: {named(left)}."]


__all__ = [
    "build_grid",
    "draw_at_one_per_unit",
    "drop_empty_references",
    "not_among_the_outages",
    "splitting_branches",
]
