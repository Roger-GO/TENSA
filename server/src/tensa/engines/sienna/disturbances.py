"""Pending disturbances of a Sienna session, in the neutral form of section
6.4 of ``design/multiengine/spec.md``.

A disturbance comes in one of two forms. The specs of the disturbance route are
mapped onto the neutral kinds (a ``Fault`` on a bus is ``bus_fault``; a
``Toggle`` on a line is ``branch_trip``, on a generator ``gen_trip``), and what
cannot be mapped is refused, naming what the engine takes. A disturbance of a
study document (``study_doc.Disturbance``) is neutral as it comes
(``from_study``). At the start of a run the pending list becomes the JSON list
``tds_run_json`` takes, with bus numbers and ids from the key book.

It also holds the islanding check of spec section 4: PSID cannot simulate a
network that splits, so a branch trip that would island the system is refused
here, before the run, against the network as it is at that time
(``walk_switchings``): a branch that was closed again before counts as in. The
checks are pure functions of the topology JSON and import no Julia and no
engine.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import ValidationError

from tensa.core.disturbance import BOLTED_FAULT_PU, AlterSpec, FaultSpec, ToggleSpec
from tensa.core.errors import DisturbanceValidationError
from tensa.engines.keys import KeyBook, KeyEntry
from tensa.engines.study_doc import Disturbance, StudyDocError

# What a refusal names as the kinds the engine takes.
_TAKES = (
    "the Sienna engine takes a Fault on a bus, a Toggle on a Line "
    "(a branch trip) or on a generator (a generator trip)"
)

# How many bus numbers the islanding refusal lists before "and N more".
_LISTED_BUSES = 10


@dataclass(frozen=True)
class PendingDisturbance:
    """One disturbance a Sienna session holds for its next run.

    ``spec`` is the route's spec as accepted, so ``list_disturbances`` answers
    exactly what was posted, as the ANDES wrapper's log does; it is ``None``
    for one that came in the neutral form. ``neutral`` is the section 6.4
    form: ``kind``, the target's key (``bus`` for a fault), and the times and
    values, powers in MW and MVAr.
    """

    spec: FaultSpec | ToggleSpec | None
    neutral: dict[str, Any]


def unit_key_of(book: KeyBook, bus: int, id: str) -> str | None:
    """The unit key (``gen:<bus>-<id>``) of the generator at ``bus`` with
    ``id``, or ``None`` when the book holds none.

    A machine entry's key is ``<unit key>/<role>``; the unit key is the part
    before the ``/``. Static generator entries (``PV``, ``Slack``) hold the
    unit key itself. The first entry found in assignment order wins, and before
    all of them the unit whose name in the System says this bus and id, since the
    key of a document need not.
    """
    for model in ("PV", "Slack"):
        found = book.key_of(model, f"generator-{bus}-{id}")
        if found is not None:
            return found
    wanted = f"gen:{bus}-{id}"
    for entry in book.entries():
        if entry.bucket != "generator" and not (
            entry.bucket == "dynamic" and entry.key.startswith(wanted + "/")
        ):
            continue
        if entry.bucket == "generator" and entry.key == wanted:
            return entry.key
        if entry.bucket == "dynamic":
            head, separator, _role = entry.key.partition("/")
            if separator and head == wanted:
                return head
    return None


def to_pending(
    spec: FaultSpec | ToggleSpec | AlterSpec, book: KeyBook
) -> PendingDisturbance:
    """Map one accepted spec to its neutral form.

    Raises :class:`DisturbanceValidationError` for what the Sienna engine does
    not take, with a message that names what it does take.
    """
    if isinstance(spec, FaultSpec):
        bus_key_found = book.key_of("Bus", spec.bus_idx)
        if bus_key_found is None:
            raise DisturbanceValidationError(
                f"the Sienna engine has no bus {spec.bus_idx!r} for the fault"
            )
        neutral: dict[str, Any] = {
            "kind": "bus_fault",
            "bus": bus_key_found,
            "t_on": spec.tf,
            "t_clear": spec.tc,
            "r_pu": spec.rf,
            "x_pu": spec.xf,
        }
        return PendingDisturbance(spec=spec, neutral=neutral)
    if isinstance(spec, ToggleSpec):
        if spec.model == "Line":
            branch_key_found = book.key_of("Line", spec.dev_idx)
            if branch_key_found is None:
                raise DisturbanceValidationError(
                    f"the Sienna engine has no branch {spec.dev_idx!r} for the toggle"
                )
            neutral = {"kind": "branch_trip", "target": branch_key_found, "t": spec.t}
            return PendingDisturbance(spec=spec, neutral=neutral)
        # A machine entry (``GENROU`` with idx ``generator-2-1/GENROU``) or
        # the static generator the toggle names (``PV`` or ``Slack``). The
        # first key found that is a generator's or a machine's wins; a key of
        # another bucket (a load, a shunt) is not a generator trip.
        key: str | None = None
        for model in (spec.model, "PV", "Slack"):
            candidate = book.key_of(model, spec.dev_idx)
            if candidate is None:
                continue
            entry = book.entry_of(candidate)
            if entry is not None and entry.bucket in ("dynamic", "generator"):
                key = candidate
                break
        if key is not None:
            unit_key = key.split("/", 1)[0]
            neutral = {"kind": "gen_trip", "target": unit_key, "t": spec.t}
            return PendingDisturbance(spec=spec, neutral=neutral)
        # A model that can name a generator (a static generator model, or a
        # dynamic-machine model the case holds) whose idx the book does not
        # hold is a toggle on a generator the case lacks. Any other model is
        # not a generator at all and is refused with what the engine takes.
        if spec.model in ("PV", "Slack") or any(
            entry.model == spec.model and entry.bucket == "dynamic"
            for entry in book.entries()
        ):
            raise DisturbanceValidationError(
                f"the Sienna engine has no generator {spec.dev_idx!r} for the toggle"
            )
        raise DisturbanceValidationError(
            f"{_TAKES}; it does not take a Toggle on {spec.model}"
        )
    raise DisturbanceValidationError(f"{_TAKES}; it does not take an Alter")


# What each kind acts on.
_TARGETS = {
    "branch_trip": "branch",
    "branch_close": "branch",
    "gen_trip": "generator",
    "setpoint": "generator",
    "load_step": "load",
}

# What a ``set`` can change during a run, by what it acts on. PSID changes no
# parameter of a device that runs, so these are the ones that are something
# else as well: the switch of a branch or a unit, the power of a load and the
# impedance of a branch.
_SWITCH_PARAMS = frozenset({"u", "in_service"})
_SET_TAKES = {
    "branch": "in_service, r_pu and x_pu of a branch",
    "generator": "in_service of a generator, and angle_deg of an infinite bus "
    "(a setpoint changes a generator's references)",
    "load": "in_service, p_mw and q_mvar of a load",
}


def _bucket_of(book: KeyBook, key: str) -> str | None:
    """What the element ``key`` names is: ``branch``, ``generator``, ``load`` or
    another bucket of the book; ``None`` for a key the case does not hold."""
    entry = book.entry_of(key)
    if entry is None:
        address = _parse_device_key(key, "gen:")
        if address is not None and unit_key_of(book, *address) == key:
            return "generator"
        return None
    return "branch" if entry.bucket in ("line", "transformer") else entry.bucket


def from_study(neutral: dict[str, Any], book: KeyBook, base_mva: float) -> PendingDisturbance:
    """One disturbance of a study document, held to the case.

    Raises :class:`DisturbanceValidationError` for a document that is not one,
    a target the case does not hold or that is of another kind than the
    disturbance acts on, and a ``set`` of something PSID cannot change.
    """
    try:
        item = Disturbance.model_validate(neutral)
    except StudyDocError as exc:
        raise DisturbanceValidationError(str(exc)) from exc
    except ValidationError as exc:
        problem = exc.errors()[0]
        place = ".".join(str(part) for part in problem["loc"])
        text = problem["msg"].removeprefix("Value error, ")
        raise DisturbanceValidationError(f"{place}: {text}" if place else text) from exc
    held = item.model_dump(mode="json", exclude_none=True)
    if item.kind == "bus_fault":
        if _bucket_of(book, str(item.bus)) != "bus":
            raise DisturbanceValidationError(f"the case has no bus {item.bus!r} for the fault")
        return PendingDisturbance(spec=None, neutral=held)
    key = str(item.target)
    bucket = _bucket_of(book, key)
    if bucket is None:
        raise DisturbanceValidationError(f"the case has no element {key!r} for the {item.kind}")
    if item.kind == "set":
        return PendingDisturbance(spec=None, neutral=_from_set(item, bucket, base_mva))
    wanted = _TARGETS[item.kind]
    if bucket != wanted:
        raise DisturbanceValidationError(f"a {item.kind} acts on a {wanted}, and {key!r} is none")
    return PendingDisturbance(spec=None, neutral=held)


def _from_set(item: Disturbance, bucket: str, base_mva: float) -> dict[str, Any]:
    """The kind a ``set`` stands for, or the refusal of a parameter PSID cannot change."""
    key, param = str(item.target), str(item.param)
    assert item.value is not None
    at: dict[str, Any] = {"target": key, "t": item.t}
    if param in _SWITCH_PARAMS and bucket in _SET_TAKES:
        if item.method not in (None, "=") or item.value not in (0.0, 1.0):
            raise DisturbanceValidationError(f"{param} of {key} can be set to 0 or 1")
        on = item.value == 1.0
        if bucket == "branch":
            return {"kind": "branch_close" if on else "branch_trip", **at}
        if on:
            raise DisturbanceValidationError(
                f"PowerSimulationsDynamics cannot bring {key} into service during a run"
            )
        if bucket == "generator":
            return {"kind": "gen_trip", **at}
        return {"kind": "load_step", **at, "p_mw": 0.0, "q_mvar": 0.0}
    method = {} if item.method in (None, "=") else {"method": item.method}
    if bucket == "load" and param in ("p_mw", "p0", "q_mvar", "q0"):
        # ``p0`` and ``q0`` are in per unit of the system base; a factor has no unit.
        per_unit = param in ("p0", "q0") and item.method not in ("*", "/")
        name = "p_mw" if param.startswith("p") else "q_mvar"
        value = item.value * base_mva if per_unit else item.value
        return {"kind": "load_step", **at, name: value, **method}
    if bucket == "branch" and param in ("r", "r_pu", "x", "x_pu"):
        name = "r_pu" if param.startswith("r") else "x_pu"
        return {"kind": "branch_change", **at, name: item.value, **method}
    if bucket == "generator" and param == "angle_deg":
        return {"kind": "setpoint", **at, "signal": "angle_ref", "value": item.value, **method}
    takes = _SET_TAKES.get(bucket, "; ".join(_SET_TAKES.values()))
    raise DisturbanceValidationError(
        f"PowerSimulationsDynamics cannot change {param} of {key} during a run; it can change {takes}"
    )


@dataclass(frozen=True)
class Switching:
    """A branch that goes out (``trip``), comes back (``close``) or changes
    from what it is (``toggle``) at ``t``. ``branch`` is the branch as the
    topology JSON has it, ``key`` its key."""

    t: float
    action: Literal["trip", "close", "toggle"]
    key: str
    branch: str


def walk_switchings(
    topology: dict[str, Any], switchings: Sequence[Switching]
) -> tuple[list[Literal["trip", "close"]], str | None]:
    """What each switching does, in the order given, and the refusal of the
    first that islands the network as it is at that time (or ``None``).

    At one time the branches that come back do so before any goes out.
    """
    rows = [dict(row) for row in topology.get("branches", [])]
    by_id = {f"branch:{int(r['from'])}-{int(r['to'])}-{r.get('ckt', '')}": r for r in rows}
    now = {**topology, "branches": rows}
    done: list[Literal["trip", "close"]] = ["trip"] * len(switchings)
    refusal: str | None = None
    for t in sorted({item.t for item in switchings}):
        trips: list[Switching] = []
        for position, item in enumerate(switchings):
            if item.t != t:
                continue
            row = by_id.get(item.branch)
            out = row is not None and not row.get("available", True)
            if item.action == "close" or (item.action == "toggle" and out):
                done[position] = "close"
                if row is not None:
                    row["available"] = True
            else:
                trips.append(item)
        for item in trips:
            if refusal is None:
                refusal = islanding_refusal(now, set(), item.branch)
                if refusal is not None:
                    # The message names the branch by its key, not by the
                    # topology's own ends and circuit.
                    refusal = refusal.replace(item.branch, item.key, 1)
            row = by_id.get(item.branch)
            if row is not None:
                row["available"] = False
    return done, refusal


def _parse_branch_key(key: str) -> tuple[int, int, str] | None:
    """``branch:7-8-1`` to ``(7, 8, "1")``, else ``None``."""
    if not key.startswith("branch:"):
        return None
    parts = key[len("branch:") :].split("-", 2)
    if len(parts) != 3 or not parts[0].isdigit() or not parts[1].isdigit():
        return None
    return (int(parts[0]), int(parts[1]), parts[2])


def _parse_device_key(key: str, prefix: str) -> tuple[int, str] | None:
    """``load:7-1`` with ``load:`` to ``(7, "1")``, else ``None``."""
    if not key.startswith(prefix):
        return None
    parts = key[len(prefix) :].split("-", 1)
    if len(parts) != 2 or not parts[0].isdigit():
        return None
    return (int(parts[0]), parts[1])


def _parse_bus_key(key: str) -> int | None:
    """``bus:7`` to ``7``, else ``None``."""
    if not key.startswith("bus:"):
        return None
    text = key[len("bus:") :]
    return int(text) if text.isdigit() else None


def _components(
    buses: list[int], edges: list[tuple[int, int]]
) -> list[list[int]]:
    """The connected components of ``buses`` over ``edges``, each sorted, the
    largest first (ties by the smallest bus number)."""
    neighbours: dict[int, set[int]] = {bus: set() for bus in buses}
    for from_bus, to_bus in edges:
        if from_bus in neighbours and to_bus in neighbours:
            neighbours[from_bus].add(to_bus)
            neighbours[to_bus].add(from_bus)
    components: list[list[int]] = []
    unseen = set(buses)
    while unseen:
        start = min(unseen)
        component: list[int] = []
        stack = [start]
        unseen.discard(start)
        while stack:
            bus = stack.pop()
            component.append(bus)
            for neighbour in neighbours[bus]:
                if neighbour in unseen:
                    unseen.discard(neighbour)
                    stack.append(neighbour)
        components.append(sorted(component))
    components.sort(key=lambda part: (-len(part), part[0]))
    return components


def islanded_buses(
    topology: dict[str, Any], tripped: set[str]
) -> list[int]:
    """The buses the branch trips of ``tripped`` cut off from the largest
    component of the network, sorted, or the empty list.

    ``topology`` is the topology JSON the state holds: ``buses`` (each with
    its ``number``) and ``branches`` (each with ``from``, ``to``, ``ckt`` and
    ``available``). Only ``available`` branches connect buses. ``tripped``
    holds branch keys (``branch:<from>-<to>-<ckt>``); a key that parses and
    names a branch of the topology removes that branch, any other is ignored
    (the run's own checks refuse it). A branch already out of service
    (``available`` false) connects nothing, so tripping it changes nothing.
    """
    buses = [int(row["number"]) for row in topology.get("buses", [])]
    edges: list[tuple[int, int]] = []
    for branch in topology.get("branches", []):
        if not branch.get("available", True):
            continue
        from_bus = int(branch["from"])
        to_bus = int(branch["to"])
        ckt = str(branch.get("ckt", ""))
        if f"branch:{from_bus}-{to_bus}-{ckt}" in tripped:
            continue
        edges.append((from_bus, to_bus))
    components = _components(buses, edges)
    if len(components) <= 1:
        return []
    return [bus for part in components[1:] for bus in part]


def islanding_refusal(
    topology: dict[str, Any], pending_trips: set[str], new_trip: str
) -> str | None:
    """The refusal message for tripping ``new_trip`` with ``pending_trips``
    already held, or ``None`` when the trip splits nothing.

    The comparison is against the network with the pending trips alone, so a
    case whose file is already split is not refused for that, and two trips
    that together split the network refuse the second. The message names the
    branch key and the buses of the smallest new component (sorted, at most
    ten listed, then "and N more").
    """
    before = _components(
        [int(row["number"]) for row in topology.get("buses", [])],
        _available_edges(topology, pending_trips),
    )
    after = _components(
        [int(row["number"]) for row in topology.get("buses", [])],
        _available_edges(topology, pending_trips | {new_trip}),
    )
    if len(after) <= len(before):
        return None
    # The smallest component the new trip made: the last of the sorted list.
    cut_off = after[-1]
    listed = ", ".join(str(bus) for bus in cut_off[:_LISTED_BUSES])
    if len(cut_off) > _LISTED_BUSES:
        listed += f" and {len(cut_off) - _LISTED_BUSES} more"
    return (
        f"tripping {new_trip} islands the network: buses {listed} lose their "
        f"connection to the rest; PowerSimulationsDynamics cannot simulate a "
        f"network that splits, so the Sienna engine refuses it before the run"
    )


def _available_edges(
    topology: dict[str, Any], tripped: set[str]
) -> list[tuple[int, int]]:
    """The ends of the available branches with the trips of ``tripped``
    removed, as ``islanded_buses`` reads them."""
    edges: list[tuple[int, int]] = []
    for branch in topology.get("branches", []):
        if not branch.get("available", True):
            continue
        from_bus = int(branch["from"])
        to_bus = int(branch["to"])
        ckt = str(branch.get("ckt", ""))
        if f"branch:{from_bus}-{to_bus}-{ckt}" in tripped:
            continue
        edges.append((from_bus, to_bus))
    return edges


def run_json_entries(
    pending: list[PendingDisturbance],
    book: KeyBook,
    switched: Sequence[Literal["trip", "close"]] | None = None,
    topology: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """The ``disturbances`` list ``tds_run_json`` takes, in pending order.

    Keys become bus numbers and ids through ``book``, with the name the element
    has in the System beside them: PowerSystems numbers the circuits of a
    MATPOWER case its own way. ``switched`` says for every branch trip or
    closing, in order, which of the two it is (``walk_switchings``). A key whose
    text does not parse is looked up by its name in ``topology``. One that is not
    there either, or that the book no longer holds (the case was reloaded under
    it; the run must not guess), raises
    :class:`DisturbanceValidationError` naming the key.
    """
    entries: list[dict[str, Any]] = []
    turns = iter(switched or ())
    for item in pending:
        neutral = item.neutral
        kind = str(neutral["kind"])
        key = str(neutral.get("target") or neutral.get("bus"))
        address = _address(kind, key) or _in_topology(kind, book.entry_of(key), topology or {})
        if address is None or _bucket_of(book, key) is None:
            raise DisturbanceValidationError(
                f"the disturbance on {key} cannot be run: "
                "the case no longer holds it"
            )
        if kind in ("branch_trip", "branch_close"):
            kind = f"branch_{next(turns, kind.removeprefix('branch_'))}"
        given = {k: v for k, v in neutral.items() if k not in ("kind", "target", "bus")}
        if kind == "bus_fault" and not given.get("r_pu") and not given.get("x_pu"):
            # Julia adds the admittance of a fault to the network, and a bolted one has none.
            given["x_pu"] = BOLTED_FAULT_PU
        entries.append({"kind": kind, **address, **_name_of(book.entry_of(key)), **given})
    return entries


def _name_of(entry: KeyEntry | None) -> dict[str, str]:
    """The name PowerSystems has for a branch, a generator or a load."""
    if entry is None or entry.bucket == "bus" or not isinstance(entry.idx, str):
        return {}
    return {"name": entry.idx}


def _in_topology(
    kind: str, entry: KeyEntry | None, topology: Mapping[str, Any]
) -> dict[str, Any] | None:
    """The numbers and ids of an element whose key says none, by its name in the System."""
    if entry is None:
        return None
    if kind == "bus_fault":
        return {"bus": int(entry.idx)}
    fields: tuple[str, ...] = ("bus", "id")
    rows = "loads" if kind == "load_step" else "generators"
    if kind.startswith("branch_"):
        rows, fields = "branches", ("from", "to", "ckt")
    row = next((r for r in topology.get(rows, []) if r.get("name") == entry.idx), None)
    return None if row is None else {field: row[field] for field in fields}


def _address(kind: str, key: str) -> dict[str, Any] | None:
    """The numbers and ids in the key of what ``kind`` acts on, else ``None``."""
    if kind == "bus_fault":
        bus = _parse_bus_key(key)
        return None if bus is None else {"bus": bus}
    if kind.startswith("branch_"):
        ends = _parse_branch_key(key)
        return None if ends is None else {"from": ends[0], "to": ends[1], "ckt": ends[2]}
    device = _parse_device_key(key, "load:" if kind == "load_step" else "gen:")
    return None if device is None else {"bus": device[0], "id": device[1]}
