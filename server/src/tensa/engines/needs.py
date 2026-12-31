"""What each analysis waits for in a case, element by element, and what it assumes.

A rule reads the case document and answers either nothing or a :class:`Missing`: a sentence,
and the places where the values go (:class:`Place`), each named as the page, the MCP tools and
the workbook name it. :data:`RULES` says which analyses and which engines have each rule. They
are what the engines' own code refuses, so a new refusal there is a new rule here.

- A rule that stops every engine of an analysis, whatever is asked of it, makes the analysis
  not ready.
- One that stops only some engines, or only with some option, is *conditional*: the analysis
  runs without, and ``engines`` and ``when`` say what does not.
- Data that is absent and that an engine fills in by itself is *assumed*, and the sentence says
  what is taken in its place.

A place can carry a :class:`Suggestion`, a value with where it comes from: the other elements of
the case first, and typical data of the literature where there is some to cite. It is offered
and never applied here. Where nothing honest can be said (the price of a unit when no unit has
one, the reactance of a line whose length is not known) there is none.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property
from typing import Any, Literal

from tensa.core.errors import ElementValidationError
from tensa.engines.angle_limits import branches_of
from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    CostCurveRecord,
    GeneratorRecord,
    LineRecord,
    LoadRecord,
    TransformerRecord,
)
from tensa.engines.costs import convex_polynomial, convex_segments
from tensa.engines.distributed_slack import islands
from tensa.engines.keys import named
from tensa.engines.lacking import LEAVE_OUT, lacking_in, without_values
from tensa.engines.language import kinds
from tensa.engines.language.fill import CLASSICAL, SYSTEM_KEY, FilledKind, field_text, value_of
from tensa.engines.left_without import units_left_without, without_a_frequency
from tensa.engines.one_reference import with_one_reference
from tensa.engines.ops import ENGINE_LABELS
from tensa.engines.roles import IN_A_UNIT
from tensa.engines.sienna.dyr_models import unfinished_units
from tensa.engines.unit_models import overtaken, standing, stands_for_unit, unit_name
from tensa.engines.veragrid.beside import devices_lacking, incomplete_units
from tensa.engines.zero_sequence import case_power_factor, has_reactance

Branch = LineRecord | TransformerRecord


@dataclass(frozen=True)
class Suggestion:
    """A value that can be taken for one place, and where it comes from."""

    value: float | int | str | bool
    source: str


@dataclass(frozen=True)
class Place:
    """One value to fill in: the element, its field, and where the workbook has it.

    ``now`` is what the case has there, for a value that is there and will not do.
    """

    key: str
    kind: FilledKind
    name: str
    field: str
    label: str
    unit: str
    sheet: str
    column: str
    why: str
    suggestion: Suggestion | None = None
    now: float | int | str | bool | None = None


@dataclass(frozen=True)
class Missing:
    """One thing a case lacks for an analysis, with a sentence that says how to meet it.

    ``need`` is the kind of data and ``id`` the rule. ``enough`` says whether one element with
    its values does or all of them are needed, and ``values`` is the least number of values
    that meets it, 0 where it is not a value that is missing. ``engines`` are the ones that
    wait for it and ``when`` what has to be asked for it to matter; both are empty for what
    stops the analysis altogether. ``settled_by`` is the option of an engine that lets it run
    all the same, once it is turned on.
    """

    need: str
    detail: str
    id: str = ""
    enough: Literal["one", "all"] = "all"
    values: int = 0
    places: tuple[Place, ...] = ()
    engines: tuple[str, ...] = ()
    when: str = ""
    settled_by: str = ""


@dataclass(frozen=True)
class Rule:
    """One thing that can be missing, the analyses it matters to and the engines that ask it.

    ``engines`` empty stands for every engine of the analysis.
    """

    find: Callable[[CaseView], Missing | None]
    routines: frozenset[str]
    engines: frozenset[str] = frozenset()
    when: str = ""
    settled_by: str = ""


@dataclass(frozen=True)
class Needs:
    """What one analysis lacks on a case, by what it does to the analysis."""

    missing: tuple[Missing, ...] = ()
    conditional: tuple[Missing, ...] = ()
    assumed: tuple[Missing, ...] = ()


# --- the case, as the rules read it ----------------------------------------------------------


@dataclass(frozen=True)
class CaseView:
    """A case document with what more than one rule asks of it, worked out once."""

    document: CaseDocument
    found: dict[int, Missing | None] = field(default_factory=dict)

    @cached_property
    def units(self) -> list[GeneratorRecord]:
        """The generators in service."""
        return [unit for unit in self.document.generators if unit.in_service]

    def unit(self, key: str) -> GeneratorRecord:
        return next(unit for unit in self.document.generators if unit.key == key)

    @cached_property
    def branches(self) -> list[Branch]:
        """The branches in service."""
        return [branch for branch in branches_of(self.document) if branch.in_service]

    @cached_property
    def buses(self) -> dict[int, BusRecord]:
        return {bus.number: bus for bus in self.document.buses}

    @cached_property
    def machines(self) -> dict[str, Mapping[str, Any]]:
        """The params of the synchronous machine of each unit that has one, by the unit's key."""
        found: dict[str, Mapping[str, Any]] = {
            str(device.refs["gen"]): device.params
            for device in self.document.devices
            if "gen" in device.refs and kinds()[device.kind]["group"] == "SynGen"
        }
        for record in self.document.dynamics:
            if record.unit is not None and record.role == "machine":
                found.setdefault(record.unit, record.params or {})
        return found

    @cached_property
    def modelled(self) -> set[str]:
        """The units with a dynamic model of any kind that has a part in a unit."""
        return set(self.machines) | set(standing(self.document)) | {
            record.unit
            for record in self.document.dynamics
            if record.unit is not None and kinds().get(record.model, {}).get("group") in IN_A_UNIT
        }

    @cached_property
    def plants(self) -> set[str]:
        """The units that are converters, which have no reactance behind which they feed a fault."""
        converters = {
            record.unit
            for record in self.document.dynamics
            if record.unit is not None and record.model in kinds() and stands_for_unit(record.model)
        }
        return converters - set(self.machines)

    @cached_property
    def given_voltages(self) -> dict[int, Suggestion]:
        """The base voltage a bus without one can take, by its number."""
        return _voltages(self)

    def name_of(self, record: Any) -> str:
        """How a person tells the element from the others: its name, or where it stands."""
        if record.name:
            return str(record.name)
        if isinstance(record, BusRecord):
            return f"Bus {record.number}"
        if isinstance(record, LineRecord | TransformerRecord):
            kind = "Line" if isinstance(record, LineRecord) else "Transformer"
            return f"{kind} {self._bus(record.from_bus)} to {self._bus(record.to_bus)}, circuit {record.ckt}"
        if isinstance(record, GeneratorRecord):
            return unit_name(record, self.buses)
        return f"Load {record.id} at {self._bus(record.bus)}"

    def _bus(self, number: int) -> str:
        bus = self.buses.get(number)
        return str(bus.name) if bus is not None and bus.name else str(number)

    def place(
        self, record: Any, kind: FilledKind, name: str, why: str, suggestion: Suggestion | None = None
    ) -> Place:
        said = field_text(kind, name)
        return Place(
            key=SYSTEM_KEY if kind == "system" else record.key,
            kind=kind,
            name="The system" if kind == "system" else self.name_of(record),
            field=name,
            label=said.label,
            unit=said.unit,
            sheet=said.sheet,
            column=said.column,
            why=why,
            suggestion=suggestion,
            now=value_of(record, name),
        )


def _kind(branch: Branch) -> FilledKind:
    return "line" if isinstance(branch, LineRecord) else "transformer"


def _named(records: Iterable[Any], limit: int = 5) -> str:
    keys = [record.key for record in records]
    more = f" and {len(keys) - limit} more" if len(keys) > limit else ""
    return ", ".join(keys[:limit]) + more


def _round(value: float) -> float:
    return float(f"{value:.4g}")


def _all(id_: str, need: str, detail: str, places: Sequence[Place]) -> Missing:
    return Missing(need, detail, id_, "all", len(places), tuple(places))


# --- suggestions -----------------------------------------------------------------------------


def _rating(unit: GeneratorRecord) -> float | None:
    top = unit.op.p_max_mw if unit.op is not None else None
    return unit.mbase_mva or top


def _nearest(
    unit: GeneratorRecord, known: Sequence[tuple[GeneratorRecord, float]], what: str
) -> Suggestion | None:
    """The value of the unit of the case that is nearest in rating."""
    if not known:
        return None
    size = _rating(unit)
    if size is None:
        values = {value for _, value in known}
        if len(values) > 1:
            return None
        return Suggestion(values.pop(), f"{what} of every other unit of the case that has one")
    other, value = min(known, key=lambda item: abs((_rating(item[0]) or 0.0) - size))
    rated = _rating(other)
    said = f", rated {rated:g} MVA" if other.mbase_mva and rated else ""
    return Suggestion(value, f"{what} of {other.key}{said}, the unit nearest in rating")


def _of_machines(view: CaseView, name: str) -> list[tuple[GeneratorRecord, float]]:
    found = []
    for unit in view.document.generators:
        value = view.machines.get(unit.key, {}).get(name)
        if isinstance(value, int | float) and value > 0.0:
            found.append((unit, float(value)))
    return found


#: The least short-circuit impedance of a transformer by its rated power, in percent
#: (IEC 60076-5:2006, table 1): up to that many MVA, and what holds.
_IEC_60076_5 = (
    (0.63, 4.0), (1.25, 5.0), (2.5, 6.0), (6.3, 7.0), (25.0, 8.0), (40.0, 10.0), (63.0, 11.0),
    (100.0, 12.5),
)


def _reactance(view: CaseView, branch: Branch) -> Suggestion | None:
    twin = next(
        (
            other for other in branches_of(view.document)
            if other.key != branch.key and type(other) is type(branch) and other.x_pu
            and {other.from_bus, other.to_bus} == {branch.from_bus, branch.to_bus}
        ),
        None,
    )
    if twin is not None and twin.x_pu:
        same_base = isinstance(twin, LineRecord) or (
            isinstance(branch, TransformerRecord) and twin.rate_mva == branch.rate_mva
        )
        if same_base:
            return Suggestion(twin.x_pu, f"the reactance of {twin.key}, between the same buses")
    if isinstance(branch, LineRecord):
        return None
    base = branch.rate_mva or view.document.base_mva
    rating = branch.rate_a_mva or (branch.rate_mva if branch.rate_mva != view.document.base_mva else None)
    percent = next((p for top, p in _IEC_60076_5 if rating is not None and rating <= top), None)
    if percent is None or not rating or not base:
        return None
    return Suggestion(
        _round(percent / 100.0 * base / rating),
        f"the least short-circuit impedance of a transformer of {rating:g} MVA, {percent:g} % "
        "(IEC 60076-5, table 1)",
    )


def _rate(view: CaseView, branch: Branch) -> Suggestion | None:
    for other in branches_of(view.document):
        if (
            other.key != branch.key and other.rate_a_mva and type(other) is type(branch)
            and {other.from_bus, other.to_bus} == {branch.from_bus, branch.to_bus}
        ):
            return Suggestion(other.rate_a_mva, f"the flow limit of {other.key}, between the same buses")
    if isinstance(branch, TransformerRecord) and branch.rate_mva not in (None, view.document.base_mva):
        assert branch.rate_mva is not None
        return Suggestion(branch.rate_mva, "its rated power")
    return None


def _voltages(view: CaseView) -> dict[int, Suggestion]:
    """The base voltage of a bus without one, from the windings and the lines that end on it."""
    found: dict[int, Suggestion] = {}
    for transformer in view.document.transformers:
        for number, rated in (
            (transformer.from_bus, transformer.vn_from_kv), (transformer.to_bus, transformer.vn_to_kv)
        ):
            if rated:
                found.setdefault(number, Suggestion(rated, f"the rated voltage of {transformer.key} there"))
    for line in view.document.lines:
        for number, other in ((line.from_bus, line.to_bus), (line.to_bus, line.from_bus)):
            bus = view.buses.get(other)
            if bus is not None and bus.vn_kv:
                source = f"the base voltage of {bus.key}, at the other end of {line.key}"
                found.setdefault(number, Suggestion(bus.vn_kv, source))
    return found


# --- what is missing -------------------------------------------------------------------------


def _system_base(view: CaseView) -> Missing | None:
    base = view.document.base_mva
    if base is not None and base > 0.0:
        return None
    why = "Every impedance of the case is per unit of it."
    return _all(
        "system-base", "network",
        "The case has no system base power, so its per-unit values cannot be read. Give it in MVA.",
        [view.place(view.document, "system", "base_mva", why)],
    )


def _network(view: CaseView) -> Missing | None:
    document = view.document
    if not document.buses:
        return Missing("network", "The case has no bus. Add a bus to build its network.", "bus")
    if not (document.lines or document.transformers or document.generators):
        return Missing(
            "network",
            "The case has only a bare bus. Add a branch or a generator, and put a generator in service.",
            "elements",
        )
    if view.units:
        return None
    why = "Something has to feed the loads."
    return Missing(
        "network",
        "The case has no generator in service. Add a generator or put one in service.",
        "generator-in-service", "one", 1 if document.generators else 0,
        tuple(view.place(unit, "generator", "in_service", why) for unit in document.generators),
    )


def _reference(view: CaseView) -> Missing | None:
    """No engine solves a network that nothing holds the angle and the balance of."""
    if not view.units:
        return None
    running = {unit.bus for unit in view.units}
    references = [bus for bus in view.document.buses if bus.type == "ref"]
    if any(bus.in_service and bus.number in running for bus in references):
        return None
    why = "Its generator holds the angle and covers what the others do not give."
    if references:
        numbers = {bus.number for bus in references}
        idle = [unit for unit in view.document.generators if unit.bus in numbers]
        return Missing(
            "network",
            f"No reference bus has a generator in service ({_named(references)}). Put one in service "
            "or add a slack generator.",
            "reference", "one", 1 if idle else 0,
            tuple(view.place(unit, "generator", "in_service", why) for unit in idle),
        )
    able = [
        bus for bus in view.document.buses
        if bus.number in running and bus.in_service and bus.type != "isolated"
    ]
    sized = [(unit.p_mw if _rating(unit) is None else _rating(unit), unit) for unit in view.units]
    largest = max(sized, key=lambda item: item[0] or 0.0)[1]
    return Missing(
        "network",
        "The case has no reference bus. Make the bus of a generator the reference, or add a slack "
        "generator.",
        "reference", "one", 1 if able else 0,
        tuple(
            view.place(
                bus, "bus", "type", why,
                Suggestion("ref", f"{largest.key} on it is the largest generator in service")
                if bus.number == largest.bus else None,
            )
            for bus in able
        ),
    )


def _several_references(view: CaseView) -> Missing | None:
    """Two reference buses of one network share its balance, by the angle each holds."""
    one, kept = with_one_reference(view.document)
    others = [
        bus for bus, same in zip(view.document.buses, one.buses, strict=True) if bus.type != same.type
    ]
    if not others:
        return None
    why = "Its generator goes on holding the voltage, and gives the active power the case has for it."
    return _all(
        "several-references", "network",
        "Reference buses that are joined share the balance of their network, and this engine solves "
        f"a network with one. Keep {', '.join(kept)} and make these hold a voltage: {_named(others)}.",
        [
            view.place(bus, "bus", "type", why, Suggestion("pv", "it has a generator that holds the voltage"))
            for bus in others
        ],
    )


def _branch_reactance(view: CaseView) -> Missing | None:
    """A branch out of service is read with the others, so it needs its reactance as well."""
    without = [branch for branch in branches_of(view.document) if branch.x_pu is None]
    if not without:
        return None
    why = "The flow of a branch follows from its reactance, and none is taken in its place."
    return _all(
        "branch-reactance", "network",
        f"These branches have no reactance: {_named(without)}. Give each its own, or take it out of the case.",
        [view.place(branch, _kind(branch), "x_pu", why, _reactance(view, branch)) for branch in without],
    )


def _reactance_above_zero(view: CaseView) -> Missing | None:
    without = [branch for branch in view.branches if branch.x_pu is not None and branch.x_pu <= 0.0]
    if not without:
        return None
    why = "In time a branch is a resistance and an inductance, which has to be above zero."
    return _all(
        "positive-reactance", "network",
        f"These branches have a reactance of zero or below: {_named(without)}. This study needs one above it.",
        [view.place(branch, _kind(branch), "x_pu", why) for branch in without],
    )


def _reactance_not_zero(view: CaseView) -> Missing | None:
    without = [branch for branch in view.branches if branch.x_pu == 0.0]
    if not without:
        return None
    why = "The equations divide by it."
    return _all(
        "nonzero-reactance", "network",
        f"These branches have a reactance of zero, so the equations give them no flow: {_named(without)}.",
        [view.place(branch, _kind(branch), "x_pu", why) for branch in without],
    )


def _bus_voltage(view: CaseView) -> Missing | None:
    without = [bus for bus in view.document.buses if not bus.vn_kv]
    if not without:
        return None
    given = view.given_voltages
    why = "A current in amperes is worked out from it."
    return _all(
        "bus-voltage", "voltages",
        f"These buses have no base voltage: {_named(without)}. Give it in kV.",
        [view.place(bus, "bus", "vn_kv", why, given.get(bus.number)) for bus in without],
    )


def _classical(view: CaseView, unit: GeneratorRecord) -> list[Place]:
    """The two values that give a unit a classical machine."""
    inertia = _nearest(unit, _of_machines(view, "M"), "the inertia constant") or Suggestion(
        6.0,
        "H of 3 s, among those of thermal units (2.5 to 6 s) and of hydro units (2 to 4 s) in "
        "Kundur, Power System Stability and Control, table 3.2",
    )
    transient = _nearest(unit, _of_machines(view, "xd1"), "the transient reactance") or Suggestion(
        0.3,
        "among those of thermal units (0.15 to 0.4 pu) and of hydro units (0.2 to 0.5 pu) in "
        "Kundur, Power System Stability and Control, table 4.2",
    )
    why = "With these two it is a classical machine, a constant voltage behind a reactance."
    return [
        view.place(unit, "generator", f"{CLASSICAL}.M", why, inertia),
        view.place(unit, "generator", f"{CLASSICAL}.xd1", why, transient),
    ]


def _dynamics(view: CaseView) -> Missing | None:
    """A machine or plant has to belong to a generator in service."""
    if not view.units or any(unit.key in view.modelled for unit in view.units):
        return None
    return Missing(
        "dynamics",
        "The case has no dynamic models. Open it with its .dyr file, or give a generator a machine: "
        "its inertia and its transient reactance make a classical one.",
        "machine", "one", 2,
        tuple(place for unit in view.units for place in _classical(view, unit)),
    )


def _every_machine(view: CaseView) -> Missing | None:
    without = [unit for unit in view.units if unit.key not in view.modelled]
    if not without:
        return None
    return _all(
        "every-machine", "dynamics",
        f"These generators in service have no dynamic model: {_named(without)}. Here every one needs its own.",
        [place for unit in without for place in _classical(view, unit)],
    )


def _models_lacking(engine: str) -> Callable[[CaseView], Missing | None]:
    """The kinds of dynamic model of the case ``engine`` has no equations for."""

    def find(view: CaseView) -> Missing | None:
        # A unit that is told of as a whole has its own sentence (``why``).
        count = Counter(row["model"] for row in lacking_in(engine, view.document) if "why" not in row)
        if not count:
            return None
        named = ", ".join(
            f"{model} ({n} {'device' if n == 1 else 'devices'})" for model, n in sorted(count.items())
        )
        return Missing(
            "dynamics", f"{ENGINE_LABELS[engine]} has no model for {named}.", "models-lacking"
        )

    return find


def _in_sienna(document: CaseDocument) -> dict[str, str]:
    return {one.unit.key: one.said for one in unfinished_units(document)}


def _in_veragrid(document: CaseDocument) -> dict[str, str]:
    units = {key: one.detail for key, one in incomplete_units(document).items()}
    # Beside the units are the kinds whose equations in it are not to be relied on.
    kinds_told = {row["why"] for row in devices_lacking(document) if "why" in row} - set(units.values())
    return units | {why: why for why in sorted(kinds_told)}


def _no_frequency(engine: str) -> Callable[[CaseView], Missing | None]:
    """A part of the network where ``engine`` has a model for none of the units."""

    def find(view: CaseView) -> Missing | None:
        left = units_left_without(view.document, lacking_in(engine, view.document))
        alone = without_a_frequency(view.document, left, reference_holds=engine == "andes")
        if not alone:
            return None
        buses = f"bus{'es' if len(alone) > 1 else ''} {named([str(bus) for bus in alone])}"
        return Missing(
            "dynamics",
            f"No generator in the part of the network with {buses} has a dynamic model that "
            f"{ENGINE_LABELS[engine]} has, so nothing sets its frequency.",
            "no-frequency",
        )

    return find


def _unfinished(
    id_: str, find_in: Callable[[CaseDocument], dict[str, str]]
) -> Callable[[CaseView], Missing | None]:
    """The units whose models an engine cannot put together, with what it says of each."""

    def find(view: CaseView) -> Missing | None:
        twice = overtaken(view.document)
        said = [why for unit, why in find_in(view.document).items() if unit not in twice]
        return Missing("dynamics", ". ".join(said) + ".", id_) if said else None

    return find


def _values_of_models(engine: str) -> Callable[[CaseView], Missing | None]:
    """The values the dynamic models ``engine`` runs have to have, where a case leaves them out."""

    def find(view: CaseView) -> Missing | None:
        absent = without_values(engine, view.document)
        if not absent:
            return None
        kind = {device.key: device.kind for device in view.document.devices}
        said = "; ".join(f"{key} ({kind[key]}) has no {', '.join(names)}" for key, names in absent.items())
        return Missing(
            "dynamics",
            f"Some dynamic models lack values that have no usual one to take in their place: {said}. "
            "Give each its value.",
            "model-values", "all", sum(len(names) for names in absent.values()),
        )

    return find


def _one_for_a_unit(view: CaseView) -> Missing | None:
    twice = overtaken(view.document)
    if not twice:
        return None
    said = "; ".join(
        f"{view.name_of(view.unit(key))} has {' and '.join(f'{m.kind} ({m.key})' for m in models)}"
        for key, models in twice.items()
    )
    return Missing(
        "dynamics",
        "More than one dynamic model takes over the whole output of a generator, so it would be "
        f"there more than once: {said}. Delete one of them, or give each its share of the power "
        "where its kind has one (gammap and gammaq, which add up to 1).",
        "models-twice",
    )


def _drawing_load(view: CaseView) -> Missing | None:
    loads = view.document.loads
    if any(load.in_service and (load.p_mw or load.q_mvar) for load in loads):
        return None
    running = [load for load in loads if load.in_service]
    why = "The simulation starts with a small step of one load."
    return Missing(
        "network",
        "No load in service draws any power, and the simulation starts with a step of one. "
        + ("Give a load its power." if running else "Add a load."),
        "load", "one", 1 if running else 0,
        tuple(view.place(load, "load", "p_mw", why) for load in running),
    )


def _middle_cost(unit: GeneratorRecord) -> float | None:
    """The cost of one more MWh half way between the limits of a unit, in $/MWh."""
    op = unit.op
    if op is None or op.cost is None:
        return None
    try:
        if op.cost.kind == "piecewise":
            segments = convex_segments(unit)
            return segments[len(segments) // 2][2]
        c2, c1, _ = convex_polynomial(unit)
    except ElementValidationError:
        return None
    if c2 and (op.p_min_mw is None or op.p_max_mw is None):
        return None
    return c1 + 2.0 * c2 * ((op.p_min_mw or 0.0) + (op.p_max_mw or 0.0)) / 2.0


def _costs(view: CaseView) -> Missing | None:
    without = [unit for unit in view.units if unit.op is None or unit.op.cost is None]
    if not without:
        return None
    known = [
        (unit, _round(cost)) for unit in view.document.generators
        if (cost := _middle_cost(unit)) is not None
    ]
    why = "The generators are dispatched by what each asks for a MWh."
    return _all(
        "cost", "costs",
        f"These generators have no cost: {_named(without)}. Give each what a MWh of it costs, or a "
        "whole curve on the sheet Generator costs of the workbook.",
        [
            view.place(
                unit, "generator", "cost_c1", why,
                _nearest(unit, known, "the cost of a MWh, half way between its limits,"),
            )
            for unit in without
        ],
    )


def _top(view: CaseView, unit: GeneratorRecord) -> Suggestion | None:
    """The rating of a unit as its largest power, unless it is only the system base."""
    if not unit.mbase_mva or unit.mbase_mva == view.document.base_mva or (unit.p_mw or 0.0) > unit.mbase_mva:
        return None
    return Suggestion(unit.mbase_mva, "its rated power, at a power factor of 1")


def _limits(names: tuple[str, ...], why: str) -> Callable[[CaseView], Missing | None]:
    """The active power limits ``names`` of every generator in service."""

    def find(view: CaseView) -> Missing | None:
        places, units = [], []
        for unit in view.units:
            absent = [name for name in names if value_of(unit, name) is None]
            if absent:
                units.append(unit)
            for name in absent:
                least = Suggestion(0.0, "a unit that can be turned down to nothing")
                if name == "p_max_mw":
                    suggestion = _top(view, unit)
                else:
                    suggestion = None if (unit.p_mw or 0.0) < 0.0 else least
                places.append(view.place(unit, "generator", name, why, suggestion))
        if not places:
            return None
        words = "limits on their active power" if len(names) > 1 else "upper limit on their active power"
        return _all(
            "active-limits" if len(names) > 1 else "active-maximum", "limits",
            f"These generators lack {words}: {_named(units)}. Give the MW each can go down and up to."
            if len(names) > 1
            else f"These generators have no {words}: {_named(units)}. Give the most MW each can give.",
            places,
        )

    return find


def _too_little_power(view: CaseView) -> Missing | None:
    """A part of the network whose units, all at their most, give less than its loads draw.

    Only the part of a load that is a constant power is counted, since the rest can fall with
    the voltage, and a part with a unit whose upper limit is not given is left out: what is
    found has no solution whatever an engine does.
    """
    part = islands(view.document)
    drawn: dict[int, float] = {}
    for load in view.document.loads:
        if load.in_service and load.p_mw is not None and load.bus in part:
            steady = load.p_mw if load.zip is None else load.p_mw * load.zip.p[2]
            drawn[part[load.bus]] = drawn.get(part[load.bus], 0.0) + steady
    units: dict[int, list[GeneratorRecord]] = {}
    for unit in view.units:
        units.setdefault(part.get(unit.bus, unit.bus), []).append(unit)
    short: list[tuple[float, float, list[GeneratorRecord]]] = []
    for at, load_mw in drawn.items():
        limits = [value_of(unit, "p_max_mw") for unit in units.get(at, [])]
        if not limits or None in limits:
            continue
        most = math.fsum(limits)
        if load_mw > most + 1e-6 * max(1.0, abs(most)):
            short.append((load_mw, most, units[at]))
    if not short:
        return None
    said = "; ".join(
        f"the loads joined to {_named(found)} draw {load_mw:.4g} MW and it gives {most:.4g} MW at most"
        if len(found) == 1
        else f"the loads joined to {_named(found)} draw {load_mw:.4g} MW and they give {most:.4g} MW "
        "at most together"
        for load_mw, most, found in short
    )
    why = "The units of a part of the network that stands alone have to carry its loads."
    return Missing(
        "limits",
        f"A part of the network cannot carry its loads: {said}. Raise a limit, put a unit in "
        "service, join the part to the rest or lower its loads.",
        "too-little-power", "one", 1,
        tuple(view.place(unit, "generator", "p_max_mw", why) for _, _, found in short for unit in found),
    )


def too_little_power(document: CaseDocument) -> str | None:
    """What :func:`_too_little_power` says of a case, for a run that found no solution."""
    found = _too_little_power(view_of(document))
    return found.detail if found is not None else None


def _cost_shape(degree_only: bool) -> Callable[[CaseView], Missing | None]:
    """A cost an engine cannot take: one that is not convex, or, for VeraGrid, no polynomial."""

    def refused(unit: GeneratorRecord, cost: CostCurveRecord) -> bool:
        if degree_only and cost.kind != "polynomial":
            return True
        try:
            if cost.kind == "piecewise":
                convex_segments(unit)
            elif not degree_only or len(cost.coefficients or []) > 3:
                convex_polynomial(unit)
        except ElementValidationError:
            return True
        return False

    def find(view: CaseView) -> Missing | None:
        units = [
            unit for unit in view.units
            if unit.op is not None and unit.op.cost is not None and refused(unit, unit.op.cost)
        ]
        if not units:
            return None
        text = (
            "a cost that is not a polynomial of degree 2 or less"
            if degree_only
            else "a cost that is above degree 2 or falls the more the unit gives"
        )
        # A quadratic curve keeps its other terms when one is given; any other is replaced.
        falling = "It cannot be below 0: a MWh would cost less the more the unit gives."
        whole = "A cost given here takes the place of the whole curve."
        return _all(
            "polynomial-cost" if degree_only else "convex-cost", "costs",
            f"These generators have {text}: {_named(units)}.",
            [
                view.place(unit, "generator", "cost_c1", whole)
                if (value_of(unit, "cost_c2") or 0.0) >= 0.0
                else view.place(unit, "generator", "cost_c2", falling)
                for unit in units
            ],
        )

    return find


def _mixed_costs(view: CaseView) -> Missing | None:
    costs = [unit.op.cost for unit in view.units if unit.op is not None and unit.op.cost is not None]
    pieces = [cost for cost in costs if cost.kind == "piecewise"]
    curved = [c for c in costs if c.kind == "polynomial" and len(c.coefficients or []) > 2 and (c.coefficients or [0])[-3]]
    if not pieces or not curved:
        return None
    return Missing(
        "costs",
        "Some generators have a cost in pieces and others a quadratic one, which pandapower's "
        "optimal power flow does not take together.",
        "mixed-costs",
    )


def _crossed_limits(view: CaseView) -> Missing | None:
    crossed = [
        unit for unit in view.units
        if unit.q_min_mvar is not None and unit.q_max_mvar is not None and unit.q_min_mvar > unit.q_max_mvar
    ]
    if not crossed:
        return None
    why = "The lower limit has to be the smaller."
    return Missing(
        "costs",
        f"The lower reactive limit of these generators is above the upper one: {_named(crossed)}.",
        "crossed-limits", "all", len(crossed),
        tuple(
            view.place(unit, "generator", name, why)
            for unit in crossed for name in ("q_min_mvar", "q_max_mvar")
        ),
    )


def _phase_shifter(view: CaseView) -> Missing | None:
    shifters = [branch for branch in view.document.transformers if branch.in_service and branch.shift_deg]
    if not shifters:
        return None
    return Missing(
        "network",
        "Sienna's ptdf network model has no phase shifter, which the case has in service: "
        f"{_named(shifters)}.",
        "phase-shifter",
    )


def _voltage_limits(view: CaseView) -> Missing | None:
    without = [
        bus for bus in view.document.buses
        if bus.type != "isolated" and (bus.v_min_pu is None or bus.v_max_pu is None)
    ]
    if not without:
        return None
    given: dict[tuple[str, float | None], Counter[float]] = {}
    for bus in view.document.buses:
        for name in ("v_min_pu", "v_max_pu"):
            value = value_of(bus, name)
            if value is not None:
                given.setdefault((name, bus.vn_kv), Counter())[value] += 1
    usual = {"v_min_pu": 0.95, "v_max_pu": 1.05}
    why = "The voltage is held between the two."

    def suggested(bus: BusRecord, name: str) -> Suggestion:
        others = given.get((name, bus.vn_kv))
        if others and bus.vn_kv:
            return Suggestion(others.most_common(1)[0][0], f"what most buses of {bus.vn_kv:g} kV of the case have")
        return Suggestion(usual[name], "5 % from the nominal voltage, as range A of ANSI C84.1 has it")

    return _all(
        "voltage-limits", "voltage-limits",
        f"These buses have no voltage limits: {_named(without)}. Give them here, or give one pair for "
        "all of them with the run.",
        [
            view.place(bus, "bus", name, why, suggested(bus, name))
            for bus in without for name in usual if value_of(bus, name) is None
        ],
    )


def _reactance_places(view: CaseView, units: Iterable[GeneratorRecord], why: str) -> list[Place]:
    known = [
        (unit, float(unit.x_subtransient_pu)) for unit in view.document.generators
        if has_reactance(unit) and unit.x_subtransient_pu is not None
    ]
    typical = Suggestion(
        0.2,
        "among those of thermal units (0.12 to 0.25 pu) and of hydro units (0.15 to 0.35 pu) in "
        "Kundur, Power System Stability and Control, table 4.2",
    )
    return [
        view.place(
            unit, "generator", "x_subtransient_pu", why,
            None if unit.key in view.plants
            else _nearest(unit, known, "the subtransient reactance") or typical,
        )
        for unit in units
        if unit.key not in view.machines
    ]


def _impedance(view: CaseView) -> Missing | None:
    """At least one generator in service needs a subtransient reactance."""
    if not view.units or any(has_reactance(unit) for unit in view.units):
        return None
    why = "The machine feeds the fault from behind it."
    places = _reactance_places(view, (unit for unit in view.units if unit.key not in view.plants), why)
    return Missing(
        "machine-impedance",
        "No generator in service has a subtransient reactance, which this analysis needs. Give the "
        "machines theirs, or open the case with its .dyr file.",
        "machine-reactance", "one", 1 if places else 0, tuple(places),
    )


def _every_impedance(view: CaseView) -> Missing | None:
    without = [unit for unit in view.units if not has_reactance(unit)]
    if not without:
        return None
    why = "Every generator in service is a voltage behind its reactance in this study."
    return _all(
        "every-reactance", "machine-impedance",
        f"These generators in service have no subtransient reactance: {_named(without)}. Here every one "
        "needs its own.",
        _reactance_places(view, without, why),
    )


def _power_factor(view: CaseView) -> Missing | None:
    without = [
        unit for unit in view.document.generators if has_reactance(unit) and case_power_factor(unit) is None
    ]
    if not without:
        return None
    why = "The rated power factor is the one over the other, and IEC 60909 corrects the machine by it."
    places = []
    for unit in without:
        if not unit.mbase_mva and unit.key not in view.machines:
            places.append(view.place(unit, "generator", "mbase_mva", why))
        top = unit.op.p_max_mw if unit.op is not None else None
        if top is None or top <= 0.0 or (unit.mbase_mva and top > unit.mbase_mva):
            places.append(view.place(unit, "generator", "p_max_mw", why))
    return _all(
        "rated-power-factor", "machine-impedance",
        f"The rated power factor of these machines is not known: {_named(without)}. It follows from "
        "their largest active power and their rated power, or can be given with the run.",
        places,
    )


def _unrated(view: CaseView) -> list[Branch]:
    return [branch for branch in view.branches if not branch.rate_a_mva]


def _rating_places(view: CaseView, branches: Iterable[Branch], why: str) -> tuple[Place, ...]:
    return tuple(view.place(branch, _kind(branch), "rate_a_mva", why, _rate(view, branch)) for branch in branches)


def _ratings(view: CaseView) -> Missing | None:
    """A limit study needs the rating of at least one branch in service."""
    if any(branch.rate_a_mva for branch in view.branches):
        return None
    return Missing(
        "ratings",
        "No branch in service has a flow limit, so there is no limit to study. Give the branches theirs.",
        "rating", "one", 1 if view.branches else 0,
        _rating_places(view, view.branches, "A flow is held against it."),
    )


def _line_resistance(view: CaseView) -> Missing | None:
    without = [line for line in view.document.lines if line.in_service and not (line.r_pu and line.r_pu > 0.0)]
    if not without:
        return None
    return _all(
        "line-resistance", "network",
        f"These lines have no resistance: {_named(without)}. A line that is studied needs one.",
        [view.place(line, "line", "r_pu", "It is what the temperature corrects.") for line in without],
    )


def _setpoints(view: CaseView) -> Missing | None:
    held = [unit for unit in view.units if (bus := view.buses.get(unit.bus)) is not None and bus.type != "pq"]
    if not held or any(unit.v_set_pu is not None for unit in held):
        return None
    why = "The voltages are brought as near to it as they go."
    return Missing(
        "voltages",
        "No generator has a voltage setpoint to come near to. Give one, or give one voltage for all "
        "buses with the run.",
        "setpoint", "one", 1,
        tuple(view.place(unit, "generator", "v_set_pu", why, _stored(view, unit)) for unit in held),
    )


def _stored(view: CaseView, unit: GeneratorRecord) -> Suggestion | None:
    bus = view.buses.get(unit.bus)
    if bus is None or not bus.v_pu:
        return None
    return Suggestion(bus.v_pu, f"the voltage the case stores for {bus.key}")


def _areas(view: CaseView) -> Missing | None:
    """A transfer is between areas, so the buses have to be in two of them."""
    if len({bus.area for bus in view.document.buses if bus.area is not None}) > 1:
        return None
    zones = {bus.zone for bus in view.document.buses if bus.zone is not None}
    why = "What goes from one area to another is measured on the branches between them."
    without = [bus for bus in view.document.buses if bus.area is None]
    return Missing(
        "areas",
        "All buses are in one area, and a transfer is between two. Give the buses their areas.",
        "area", "all", max(1, len(without)),
        tuple(
            view.place(
                bus, "bus", "area", why,
                Suggestion(bus.zone, "its zone") if len(zones) > 1 and bus.zone is not None else None,
            )
            for bus in view.document.buses
        ),
    )


def _tie(view: CaseView) -> Missing | None:
    areas = {bus.number: bus.area for bus in view.document.buses}
    if len({area for area in areas.values() if area is not None}) < 2:
        return None
    if any(
        None not in (one := areas.get(branch.from_bus), other := areas.get(branch.to_bus)) and one != other
        for branch in view.branches
    ):
        return None
    return Missing(
        "areas", "No branch in service joins two areas, so nothing can be sent from one to another.", "tie",
    )


def _moved_generation(view: CaseView) -> Missing | None:
    """Two areas on one network, each with a unit that has an output to raise or lower.

    The units of a reference bus count with no output of their own: they get what balances the
    network.
    """
    areas = {bus.number: bus.area for bus in view.document.buses if bus.in_service}
    if len(set(areas.values()) - {None}) < 2:
        return None
    part = islands(view.document)
    on: dict[int, set[int]] = {}
    for unit in view.units:
        area = areas.get(unit.bus)
        if area is not None and (unit.p_mw or view.buses[unit.bus].type == "ref"):
            on.setdefault(part[unit.bus], set()).add(area)
    if any(len(found) > 1 for found in on.values()):
        return None
    why = "The transfer raises the generators of one area and lowers those of the other."
    idle = [
        unit for unit in view.document.generators
        if areas.get(unit.bus) is not None and areas[unit.bus] not in on.get(part[unit.bus], set())
    ]
    places = [
        view.place(unit, "generator", "p_mw", why) for unit in idle if unit.in_service and not unit.p_mw
    ] + [
        view.place(unit, "generator", "in_service", why) for unit in idle if not unit.in_service and unit.p_mw
    ]
    return Missing(
        "areas",
        "No two areas of one network have a generator in service with an output, so there is no generation "
        "to move from one to another. "
        + ("Give one of these generators its output or put it in service." if places
           else "Add a generator to a second area, or give the buses other areas."),
        "area-generation", "one", 1 if places else 0, tuple(places),
    )


# --- what is assumed -------------------------------------------------------------------------


def _absent(
    id_: str, need: str, kind: FilledKind, names: tuple[str, ...], text: str,
    records: Callable[[CaseView], Iterable[Any]],
    suggest: Callable[[CaseView, Any], Suggestion | None] | None = None,
) -> Callable[[CaseView], Missing | None]:
    """A rule on data that is optional: ``text`` says what is taken where it is absent.

    ``{n}`` in it is how many elements lack it, and ``{all}`` how many there are.
    """

    def find(view: CaseView) -> Missing | None:
        every = list(records(view))
        places, lacking = [], 0
        for record in every:
            absent = [name for name in names if value_of(record, name) is None]
            lacking += bool(absent)
            for name in absent:
                suggestion = suggest(view, record) if suggest is not None else None
                places.append(view.place(record, kind, name, "", suggestion))
        if not places:
            return None
        return Missing(need, text.format(n=lacking, all=len(every)), id_, "all", 0, tuple(places))

    return find


def _some_unrated(view: CaseView) -> Missing | None:
    unrated = _unrated(view)
    if not unrated:
        return None
    return Missing(
        "ratings",
        f"{len(unrated)} of {len(view.branches)} branches in service have no flow limit. Nothing says "
        "when one of them is overloaded, so none is reported or held.",
        "unrated", "all", 0, _rating_places(view, unrated, ""),
    )


def _no_infeed(view: CaseView) -> Missing | None:
    without = [unit for unit in view.units if not has_reactance(unit)]
    if not without or len(without) == len(view.units):
        return None
    return Missing(
        "machine-impedance",
        f"{len(without)} of {len(view.units)} generators in service have no subtransient reactance, so "
        "they feed no fault current and are no path for an unbalance.",
        "no-infeed", "all", 0, tuple(_reactance_places(view, without, "")),
    )


def _static_units(id_: str, taken: str) -> Callable[[CaseView], Missing | None]:
    """The units an engine simulates without a dynamic model, and what it takes them for."""

    def find(view: CaseView) -> Missing | None:
        without = [unit for unit in view.units if unit.key not in view.modelled]
        if not without or len(without) == len(view.units):
            return None
        return Missing(
            "dynamics",
            f"{len(without)} of {len(view.units)} generators in service have no dynamic model. {taken}",
            id_, "all", 0, tuple(place for unit in without for place in _classical(view, unit)),
        )

    return find


def _units(view: CaseView) -> list[GeneratorRecord]:
    return view.units


def _holding(view: CaseView) -> list[GeneratorRecord]:
    return [unit for unit in view.units if (bus := view.buses.get(unit.bus)) is not None and bus.type != "pq"]


def _loads(view: CaseView) -> list[LoadRecord]:
    return [load for load in view.document.loads if load.in_service]


def _scheduled(view: CaseView) -> list[GeneratorRecord]:
    return [unit for unit in view.units if (bus := view.buses.get(unit.bus)) is not None and bus.type != "ref"]


# --- which analysis has which ----------------------------------------------------------------

_DISPATCH = frozenset({"opf", "opf_series", "uc", "sim", "sddp", "switching", "storage_dispatch"})
_DYNAMIC = frozenset({"eig", "tds", "ring_down"})
_FAULTS = frozenset({
    "short_circuit", "unbalanced_fault", "pflow_3ph", "pflow_3ph_series", "harmonics", "protection",
    "protection_sequence",
})  # fmt: skip
_WAVEFORM = frozenset({"emt", "emt_eig"})
_TRANSFERS = frozenset({
    "transfer_capacity", "optimal_transfer_capacity", "transfer_capacity_series",
    "optimal_transfer_capacity_series",
})  # fmt: skip
_BEST_TRANSFERS = frozenset({"optimal_transfer_capacity", "optimal_transfer_capacity_series"})
_WATCHED = frozenset({
    "contingency", "contingency_series", "cascade", "nodal_capacity", "investments", "candidate_investments",
    "conductor_choice", "switching", "expansion",
}) | _TRANSFERS  # fmt: skip
_FLOWS = frozenset({
    "pflow", "dcpf", "cpf", "se", "pflow_series", "stochastic_pflow", "sigma", "clustering", "tap_control",
    "line_temperature", "equivalent", "opf_aims",
})  # fmt: skip
#: The analyses that read the case and solve nothing, so they need no reference bus.
_UNSOLVED = frozenset({"matrices", "topology", "inputs_analysis"})
_SOLVED = _DISPATCH | _DYNAMIC | _FAULTS | _WAVEFORM | _WATCHED | _FLOWS | {"reliability"}
_CONVERTED = _SOLVED | _UNSOLVED | {"diagnostic"}

#: Every routine these rules know. A test holds it to the table of the analyses.
KNOWN = _CONVERTED

#: What Sienna solves the case's own power flow for. The others need no more than a reference.
_ONE_BALANCE = frozenset({"pflow", "dcpf", "eig", "tds", "pflow_series", "contingency"})

_SIENNA, _PANDAPOWER, _VERAGRID = (frozenset({name}) for name in ("sienna", "pandapower", "veragrid"))
_BOTH_LIMITS = _limits(("p_min_mw", "p_max_mw"), "A generator is moved between the two.")
_AC = "with an AC network"
_UNLESS_LEFT_OUT = "unless those models are left out"
#: The engines that run the dynamic models of a case.
_SIMULATES = ("andes", "sienna", "veragrid")

#: What stops an analysis, or some of its engines or options, in the order it is told.
RULES: tuple[Rule, ...] = (
    Rule(_network, _SOLVED | _UNSOLVED),
    Rule(_system_base, _CONVERTED),
    Rule(_branch_reactance, _CONVERTED),
    Rule(_reference, _SOLVED),
    Rule(_several_references, _ONE_BALANCE, _SIENNA),
    Rule(_dynamics, _DYNAMIC - {"ring_down"}),
    Rule(_every_machine, _DYNAMIC, _SIENNA | _VERAGRID),
    Rule(_one_for_a_unit, _DYNAMIC),
    *(
        Rule(_models_lacking(engine), _DYNAMIC, frozenset({engine}), _UNLESS_LEFT_OUT, LEAVE_OUT)
        for engine in _SIMULATES
    ),
    Rule(_unfinished("sienna-unfinished", _in_sienna), _DYNAMIC, _SIENNA, _UNLESS_LEFT_OUT, LEAVE_OUT),
    Rule(_unfinished("veragrid-unfinished", _in_veragrid), _DYNAMIC, _VERAGRID,
         _UNLESS_LEFT_OUT, LEAVE_OUT),
    *(Rule(_no_frequency(engine), _DYNAMIC, frozenset({engine})) for engine in _SIMULATES),
    *(Rule(_values_of_models(engine), _DYNAMIC, frozenset({engine})) for engine in _SIMULATES),
    Rule(_drawing_load, frozenset({"ring_down"})),
    Rule(_costs, _DISPATCH),
    Rule(_costs, frozenset({"opf_aims"}), when="for the least cost"),
    Rule(_BOTH_LIMITS, _DISPATCH | {"opf_aims", "expansion"}),
    Rule(_BOTH_LIMITS, _BEST_TRANSFERS, when="for the generators of the two areas"),
    Rule(_limits(("p_max_mw",), "It is the load the unit can serve."), frozenset({"reliability"}),
         when="for the study of generation adequacy"),
    Rule(_too_little_power, frozenset({"opf"}), when="unless the network is left out (copper plate)"),
    Rule(_cost_shape(False), _DISPATCH, _SIENNA | _PANDAPOWER),
    Rule(_cost_shape(True), _DISPATCH, _VERAGRID),
    Rule(_mixed_costs, frozenset({"opf", "opf_series"}), _PANDAPOWER),
    Rule(_crossed_limits, _DISPATCH | {"opf_aims", "expansion"}, _PANDAPOWER),
    Rule(_phase_shifter, frozenset({"uc", "sim"}), _SIENNA, "with the ptdf network model"),
    Rule(_voltage_limits, frozenset({"opf", "opf_series"}), when=_AC),
    Rule(_voltage_limits, frozenset({"opf_aims"}), when="with AC equations"),
    Rule(_impedance, _FAULTS),
    Rule(_every_impedance, _WAVEFORM),
    Rule(_reactance_above_zero, _WAVEFORM),
    Rule(_reactance_not_zero, frozenset({"switching", "storage_dispatch", "expansion"})),
    Rule(_reactance_not_zero, frozenset({"opf_aims"}), when="with DC equations"),
    Rule(_bus_voltage, frozenset({"short_circuit"}), _PANDAPOWER),
    Rule(_bus_voltage, frozenset({"line_temperature"}), when="for the lines that are studied"),
    Rule(_line_resistance, frozenset({"line_temperature"}), when="for the lines that are studied"),
    Rule(_power_factor, frozenset({"short_circuit", "unbalanced_fault", "protection"}), _PANDAPOWER,
         "unless a rated power factor is given with the run"),
    Rule(_ratings, _WATCHED),
    Rule(_ratings, frozenset({"opf_aims"}), when="for the least loading"),
    Rule(_ratings, frozenset({"line_temperature"}), when="for the temperature rise at the rating"),
    Rule(_setpoints, frozenset({"opf_aims"}), when="for the least voltage error"),
    Rule(_areas, _TRANSFERS),
    Rule(_tie, _TRANSFERS),
    Rule(_moved_generation, _TRANSFERS - _BEST_TRANSFERS),
)

_PRICED = frozenset({"uc", "sim"})
#: What is taken in the place of data a case does not give.
ASSUMED: tuple[Rule, ...] = (
    Rule(_some_unrated, _WATCHED | _DISPATCH | {"reliability", "opf_aims"}),
    Rule(_no_infeed, _FAULTS),
    Rule(_static_units("static-units", "ANDES has each hold its voltage and the active power of the power "
                       "flow. One at the reference bus holds its voltage and its angle, at whatever power "
                       "that takes."),
         _DYNAMIC, frozenset({"andes"})),
    Rule(_absent("setpoint-assumed", "voltages", "generator", ("v_set_pu",),
                 "{n} of {all} generators that hold a voltage give none: 1 pu is taken.", _holding, _stored),
         _SOLVED),
    Rule(_absent("output-assumed", "network", "generator", ("p_mw",),
                 "{n} of {all} generators in service give no active power: 0 MW is taken.", _scheduled),
         _SOLVED - _DISPATCH),
    Rule(_absent("load-assumed", "network", "load", ("p_mw", "q_mvar"),
                 "{n} of {all} loads in service lack their active or their reactive power: 0 is taken.", _loads),
         _SOLVED),
    Rule(_absent("reactive-limits", "voltages", "generator", ("q_min_mvar", "q_max_mvar"),
                 "{n} of {all} generators in service lack a reactive limit: none is held there.", _units),
         frozenset({"pflow", "cpf", "opf", "opf_series", "opf_aims"})),
    Rule(_absent("voltage-limits-unchecked", "voltage-limits", "bus", ("v_min_pu", "v_max_pu"),
                 "{n} of {all} buses have no voltage limits. Their voltage is not checked unless limits "
                 "are given with the run.", lambda view: view.document.buses),
         frozenset({"contingency", "contingency_series", "investments"})),
    Rule(_absent("ramps", "costs", "generator", ("ramp_up_mw_per_min", "ramp_down_mw_per_min"),
                 "{n} of {all} generators in service lack a ramp limit, so none holds there.", _units),
         _PRICED | {"opf_series"}, _SIENNA | _VERAGRID),
    Rule(_absent("minimum-times", "costs", "generator", ("min_up_h", "min_down_h"),
                 "{n} of {all} generators in service lack a minimum time on or off, so none holds there.",
                 _units),
         _PRICED),
    Rule(_absent("start-up", "costs", "generator", ("startup_usd",),
                 "{n} of {all} generators in service have no start-up cost: starting is taken as free.", _units),
         _PRICED),
    Rule(_absent("rating-assumed", "machine-impedance", "generator", ("mbase_mva",),
                 "{n} of {all} generators in service have no rated power. Their reactances are read per "
                 "unit of the system base.", _units),
         _FAULTS | _WAVEFORM | _DYNAMIC),
    Rule(_absent("frequency", "network", "system", ("freq_hz",),
                 "The case does not give its frequency: 60 Hz is taken.", lambda view: [view.document]),
         _FAULTS | _WAVEFORM | _DYNAMIC),
    Rule(_absent("resistance", "network", "line", ("r_pu",),
                 "{n} of {all} lines have no resistance: 0 is taken, so they have no losses.",
                 lambda view: view.document.lines),
         _SOLVED),
    Rule(_absent("voltage-assumed", "voltages", "bus", ("vn_kv",),
                 "{n} of {all} buses have no base voltage. The per-unit results do not need it; currents in "
                 "amperes there have no meaning.", lambda view: view.document.buses,
                 lambda view, bus: view.given_voltages.get(bus.number)),
         _SOLVED),
)


def view_of(document: CaseDocument) -> CaseView:
    """``document`` as the rules read it. What a rule finds is kept with it."""
    return CaseView(document)


def _found(view: CaseView, rule: Rule) -> Missing | None:
    at = id(rule.find)
    if at not in view.found:
        view.found[at] = rule.find(view)
    return view.found[at]


def needs_of(view: CaseView, routine: str, engines: Sequence[str]) -> Needs:
    """What ``routine``, which ``engines`` have, lacks on a case."""
    missing: list[Missing] = []
    conditional: list[Missing] = []
    assumed: list[Missing] = []
    asked: dict[tuple[Missing, str, str], list[str]] = {}
    for rule in RULES:
        if routine not in rule.routines:
            continue
        asking = tuple(engine for engine in engines if not rule.engines or engine in rule.engines)
        found = _found(view, rule) if asking else None
        if found is None:
            continue
        # What several engines have a rule of their own for is told once, with all of them.
        who = asked.setdefault((found, rule.when, rule.settled_by), [])
        who += (engine for engine in asking if engine not in who)
    for (found, when, settled_by), who in asked.items():
        everyone = len(who) == len(engines)
        if everyone and not when:
            missing.append(found)
        else:
            conditional.append(
                replace(found, engines=() if everyone else tuple(who), when=when, settled_by=settled_by)
            )
    for rule in ASSUMED:
        if routine not in rule.routines:
            continue
        asking = tuple(engine for engine in engines if not rule.engines or engine in rule.engines)
        found = _found(view, rule) if asking else None
        if found is not None:
            assumed.append(replace(found, engines=asking if len(asking) < len(engines) else ()))
    return Needs(tuple(missing), tuple(conditional), tuple(assumed))


def refused_by(view: CaseView, routine: str, engine: str) -> list[Missing]:
    """What ``engine`` refuses ``routine`` for and another engine may not, whatever is asked.

    Each is a refusal the engine has itself once it has started and read the case. What an
    option can answer (``when``) is left to it, and so is what is assumed.
    """
    return [
        found
        for rule in RULES
        if engine in rule.engines and routine in rule.routines and not rule.when
        and (found := _found(view, rule)) is not None
    ]


def met(view: CaseView) -> dict[str, bool]:
    """Whether a case has each kind of data the table of the analyses names."""
    waits: dict[str, tuple[Callable[[CaseView], Missing | None], ...]] = {
        "network": (_network,),
        "dynamics": (_dynamics,),
        "costs": (_costs, _BOTH_LIMITS),
        "limits": (_BOTH_LIMITS,),
        "machine-impedance": (_impedance,),
        "every-machine": (_every_machine,),
        "every-impedance": (_every_impedance, _reactance_above_zero),
        "ratings": (_ratings,),
        "areas": (_areas,),
    }
    running = bool(view.units)
    return {
        need: all(find(view) is None for find in finds) and (running or need in ("network", "ratings", "areas"))
        for need, finds in waits.items()
    }


__all__ = [
    "ASSUMED",
    "KNOWN",
    "RULES",
    "CaseView",
    "Missing",
    "Needs",
    "Place",
    "Rule",
    "Suggestion",
    "met",
    "needs_of",
    "too_little_power",
    "view_of",
]
