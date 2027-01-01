"""What a run of Sienna goes through, as PowerSimulationsDynamics takes it.

A disturbance comes as one of a study document (``study_doc.Disturbance``), which is held to the
case and to what PSID can change (:func:`from_study`). At the start of a run the list becomes the
JSON list ``tds_run_json`` takes, with bus numbers and ids from the names of the System.

It also holds the islanding check of section 4 of ``design/multiengine/spec.md``: PSID cannot
simulate a network that splits, so a branch trip that would split it is refused here, before the
run, against the network as it is at that time (:func:`islands`): a branch that was closed again
before counts as in. The checks read the network of the case (``network_rows``) and need no System.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import ValidationError

from tensa.core.disturbance import BOLTED_FAULT_PU
from tensa.core.errors import DisturbanceValidationError
from tensa.engines.case_doc import CaseDocument, LineRecord, TransformerRecord
from tensa.engines.keys import KeyBook, KeyEntry
from tensa.engines.language.running import as_it_runs
from tensa.engines.study_doc import Disturbance, StudyDocError

# How many bus numbers the islanding refusal lists before "and N more".
_LISTED_BUSES = 10


def network_rows(document: CaseDocument) -> dict[str, Any]:
    """The buses and branches of a case as the islanding check reads them.

    A branch connects while it and the buses at its two ends are in service.
    """
    document = as_it_runs(document)
    branches: list[LineRecord | TransformerRecord] = [*document.lines, *document.transformers]
    return {
        "buses": [{"number": bus.number} for bus in document.buses],
        "branches": [
            {
                "key": branch.key,
                "from": branch.from_bus,
                "to": branch.to_bus,
                "available": branch.in_service,
            }
            for branch in branches
        ],
    }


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
        return None
    return "branch" if entry.bucket in ("line", "transformer") else entry.bucket


def from_study(neutral: Mapping[str, Any], book: KeyBook, base_mva: float) -> dict[str, Any]:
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
        return held
    key = str(item.target)
    bucket = _bucket_of(book, key)
    if bucket is None:
        raise DisturbanceValidationError(f"the case has no element {key!r} for the {item.kind}")
    if item.kind == "set":
        return _from_set(item, bucket, base_mva)
    wanted = _TARGETS[item.kind]
    if bucket != wanted:
        raise DisturbanceValidationError(f"a {item.kind} acts on a {wanted}, and {key!r} is none")
    return held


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


def islands(network: Mapping[str, Any], acting: Sequence[Mapping[str, Any]]) -> str | None:
    """Why the first branch trip of ``acting`` that splits the network as it is at that time
    cannot be run, or ``None`` when none does.

    At one time the branches that come back do so before any goes out.
    """
    rows = [dict(row) for row in network["branches"]]
    by_key = {row["key"]: row for row in rows}
    now = {**network, "branches": rows}
    switchings = [item for item in acting if item["kind"] in ("branch_trip", "branch_close")]
    for item in sorted(switchings, key=lambda one: (float(one["t"]), one["kind"] != "branch_close")):
        row = by_key.get(str(item["target"]))
        if item["kind"] == "branch_trip":
            refusal = islanding_refusal(now, str(item["target"]))
            if refusal is not None:
                return refusal
        if row is not None:
            row["available"] = item["kind"] == "branch_close"
    return None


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


def islanding_refusal(network: Mapping[str, Any], new_trip: str) -> str | None:
    """The refusal message for tripping ``new_trip``, or ``None`` when the trip splits nothing.

    The comparison is against the network as it is, so a case that is split already is not
    refused for that. The message names the branch key and the buses of the smallest new
    component (sorted, at most ten listed, then "and N more").
    """
    buses = [int(row["number"]) for row in network["buses"]]
    before = _components(buses, _ends(network, None))
    after = _components(buses, _ends(network, new_trip))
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


def _ends(network: Mapping[str, Any], without: str | None) -> list[tuple[int, int]]:
    """The ends of the branches that connect, but for the one with the key ``without``."""
    return [
        (int(row["from"]), int(row["to"]))
        for row in network["branches"]
        if row["available"] and row["key"] != without
    ]


def run_json_entries(
    acting: Sequence[Mapping[str, Any]],
    book: KeyBook,
    topology: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """The ``disturbances`` list ``tds_run_json`` takes, in the order given.

    A key becomes the bus numbers and ids the element has in the System, with its name
    there beside them: ``book`` has the name and ``topology`` the row of it. What a key
    reads as need not be either. A key that is not in the System raises :class:`DisturbanceValidationError` naming it.
    """
    entries: list[dict[str, Any]] = []
    for neutral in acting:
        kind = str(neutral["kind"])
        key = str(neutral.get("target") or neutral.get("bus"))
        address = _in_system(kind, book.entry_of(key), topology or {})
        if address is None:
            raise DisturbanceValidationError(
                f"the disturbance on {key} cannot be run: it is not in the System of the case"
            )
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


def _in_system(
    kind: str, entry: KeyEntry | None, topology: Mapping[str, Any]
) -> dict[str, Any] | None:
    """The numbers and ids of an element in the System, by its name there."""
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

