"""A stand-in for ``JuliaBridge``, so that a test of the Sienna engine needs no Julia.

``StandInBridge`` answers what the Julia modules answer of a case document: the names the
elements get in the System, the System in TENSA's terms and what the build says. It works them
out of the document it is handed, so a test can open any case and change it. The power flow is
the recorded one of ``tests/unit/sienna_samples/`` where there is one of the case's name, and
otherwise the voltages and the powers the document states. ``test_sienna_stand_in.py`` holds it
to the recorded answers of Julia. ``calls`` has each call with its arguments.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from tensa.core.open_case import OpenCase
from tensa.core.session.side import case_given
from tensa.engines.case_doc import validate_case_document
from tensa.engines.sienna.dyr_models import lacking_by_key
from tensa.engines.sienna.runtime import _HANDLERS
from tensa.engines.sienna.state import SiennaState

SAMPLES = Path(__file__).parent / "unit" / "sienna_samples"

# The recorded case of each document name. A MATPOWER case is recorded under a name of its own.
_RECORDED = {"case14": "case14_m"}

_TYPES = {"pq": "PQ", "pv": "PV", "ref": "REF", "isolated": "ISOLATED"}


def sample(name: str, kind: str) -> dict[str, Any]:
    """The recorded answer of ``kind`` (``build``, ``report``, ``topology``, ``pflow``)."""
    found: dict[str, Any] = json.loads((SAMPLES / f"{name}.{kind}.json").read_text("utf-8"))
    return found


def document_of(
    buses: str,
    branches: list[tuple[int, int]],
    units: list[tuple[int, dict[str, Any]]],
    loads: list[tuple[int, dict[str, Any]]] | None = None,
    **parts: Any,
) -> dict[str, Any]:
    """A small case: a bus of each type of ``buses`` (``"ref pv pq"``), numbered from 1, a line
    of 0.1 pu between each pair of ``branches``, and units and loads by their bus."""

    def numbered(kind: str, rows: list[tuple[int, dict[str, Any]]]) -> list[dict[str, Any]]:
        at = [bus for bus, _ in rows]
        return [
            {
                "key": f"{kind}:{bus}-{at[: i + 1].count(bus)}", "bus": bus,
                "id": str(at[: i + 1].count(bus)), "p_mw": 0.0, "q_mvar": 0.0, **row,
            }
            for i, (bus, row) in enumerate(rows)
        ]

    return {
        "tensa_case": 1, "name": "small", "base_mva": 100.0, "freq_hz": 60.0,
        "buses": [
            {"key": f"bus:{number}", "number": number, "type": kind, "vn_kv": 230.0, "v_pu": 1.0}
            for number, kind in enumerate(buses.split(), start=1)
        ],
        "lines": [
            {
                "key": f"branch:{one}-{other}-{branches[: i + 1].count((one, other))}",
                "from": one, "to": other, "ckt": str(branches[: i + 1].count((one, other))),
                "r_pu": 0.0, "x_pu": 0.1,
            }
            for i, (one, other) in enumerate(branches)
        ],
        "transformers": [],
        "generators": [{"v_set_pu": 1.0, **unit} for unit in numbered("gen", units)],
        "loads": numbered("load", loads or []),
        **parts,
    }


def with_cost(price: float = 10.0, **more: Any) -> dict[str, Any]:
    """The operations data of a unit of 0 to 200 MW at ``price`` $/MWh."""
    cost = {"kind": "polynomial", "coefficients": [price, 0.0], **more}
    return {"op": {"p_min_mw": 0.0, "p_max_mw": 200.0, "cost": cost}}


def as_it_stands(case: OpenCase, state: SiennaState) -> SiennaState:
    """``state`` with an open case and what happens in it, as a run is given them."""
    given = case.exchange()
    op, args = case_given("sienna", given)
    _HANDLERS[op](state, args)
    _HANDLERS["go_through"](state, {"disturbances": given["acting"]})
    return state


def open_session(workspace: Path, document: dict[str, Any], bridge: Any) -> SiennaState:
    """The state of the engine with ``document``, and ``bridge`` in the place of Julia."""
    state = SiennaState(workspace=str(workspace), session_id="s1", owner_pid=None, bridge=bridge)
    state.load_document(validate_case_document(document))
    return state


class StandInBridge:
    """Answers for the document it was last given; see the module docstring."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        self.started = False

    def start(self) -> None:
        self.started = True

    def _note(self, name: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> None:
        self.calls.append((name, args, kwargs))

    def called(self, name: str) -> list[tuple[tuple[Any, ...], dict[str, Any]]]:
        """The arguments of each call of ``name``, in order."""
        return [(args, kwargs) for call, args, kwargs in self.calls if call == name]

    def documents(self) -> list[dict[str, Any]]:
        """Each document a System was built of, in order."""
        return [json.loads(args[0]) for args, _ in self.called("build_case")]

    def versions(self) -> dict[str, Any]:
        found: dict[str, Any] = json.loads((SAMPLES / "versions.json").read_text("utf-8"))
        return found

    # ---- the case ---------------------------------------------------------------

    def build_case(
        self, document_json: str, rules_json: str, scratch: Path, unsimulated: str
    ) -> tuple[Any, dict[str, Any]]:
        self._note("build_case", (document_json, rules_json, scratch, unsimulated), {})
        session = _System(json.loads(document_json))
        by_kind: dict[str, list[str]] = {}
        for row in session.unsupported:
            by_kind.setdefault(row["model"], []).append(row["key"])
        session.notes = [
            {"level": "warning", "text": f"{', '.join(keys)}: left out, because PowerSystems has no model {kind}"}
            for kind, keys in by_kind.items()
        ]
        return session, {
            "names": session.names,
            "notes": [],
            "dynamics_notes": [note["text"] for note in session.notes],
            "left_out": {},
            "unsupported": session.unsupported,
        }

    def report(self, session: _System) -> dict[str, Any]:
        self._note("report", (session,), {})
        return {"notes": session.notes, "unsupported": session.unsupported}

    def topology(self, session: _System) -> dict[str, Any]:
        self._note("topology", (session,), {})
        return session.topology()

    def set_fields(self, session: _System, rows_json: str) -> dict[str, Any]:
        self._note("set_fields", (session, rows_json), {})
        return {"refused": [], "retyped": []}

    def pflow(self, session: _System, **options: Any) -> dict[str, Any]:
        self._note("pflow", (session,), options)
        name = _RECORDED.get(session.document["name"], session.document["name"])
        if (SAMPLES / f"{name}.pflow.json").is_file():
            return sample(name, "pflow")
        return session.stated_powers()


class _System:
    """What a System built of ``document`` would answer."""

    def __init__(self, document: dict[str, Any]) -> None:
        self.document = document
        self.notes: list[dict[str, Any]] = []
        self.names: list[dict[str, Any]] = []
        self.named: dict[str, Any] = {}
        buses = {bus["number"]: bus for bus in document["buses"]}
        self.live = {
            number: bus["in_service"] and bus["type"] != "isolated" for number, bus in buses.items()
        }
        given = [str(bus["name"] or "").strip() for bus in document["buses"]]
        self.called = {
            bus["number"]: str(bus["number"])
            if not own
            else f"{bus['name']}_{bus['number']}"
            if given.count(own) > 1
            else bus["name"]
            for bus, own in zip(document["buses"], given, strict=True)
        }
        for bus in document["buses"]:
            self._name(bus["key"], "bus", "Bus", bus["number"])
        for bucket, rows in (("line", document["lines"]), ("transformer", document["transformers"])):
            for row in rows:
                ends = f"{self.called[row['from']]}-{self.called[row['to']]}"
                self._name(row["key"], bucket, "Line", f"{ends}-i_{row['ckt']}")
        for load in document["loads"]:
            self._name(load["key"], "load", "PQ", f"load{load['bus']}{load['id']}")
        for shunt in document["shunts"]:
            self._name(shunt["key"], "shunt", "Shunt", f"{shunt['bus']}-{shunt['id']}")
        for unit in document["generators"]:
            slack = buses[unit["bus"]]["type"] == "ref" and self.live[unit["bus"]]
            name = f"generator-{unit['bus']}-{unit['id']}"
            self._name(unit["key"], "generator", "Slack" if slack else "PV", name)
        gone = lacking_by_key(validate_case_document(document))
        self.unsupported: list[dict[str, Any]] = []
        self.dynamics = []
        out: set[str] = set()
        # An exciter before the stabiliser that acts on it, whatever their order in the case.
        depth = {"machine": 0, "exciter": 1}
        ordered = sorted(document["devices"], key=lambda row: depth.get(row["key"].split("/")[-1], 2))
        for device in ordered:
            unit = self._unit_of(device["key"])
            refs = {ref for ref in device["refs"].values() if isinstance(ref, str)}
            if device["key"] in gone or (unit is not None and out & refs):
                out.add(device["key"])
                bus = next((number for number in buses if buses[number]["key"] in refs), 0)
                self.unsupported.append(
                    {
                        "key": device["key"], "model": device["kind"],
                        "bus": unit["bus"] if unit is not None else bus,
                        "id": str(unit["id"]) if unit is not None else "",
                        "reason": f"PowerSystems has no model {device['kind']}",
                    }
                )
                continue
            if unit is None:  # nor is a model that belongs to no unit in the System
                continue
            name = self.named[unit["key"]]
            self._name(device["key"], "dynamic", device["kind"], f"{name}/{device['kind']}")
            self.dynamics.append(
                {"bus": unit["bus"], "id": unit["id"], "model": device["kind"], "generator": name}
            )

    def _name(self, key: str, bucket: str, model: str, idx: Any) -> None:
        self.named[key] = idx
        self.names.append({"key": key, "bucket": bucket, "model": model, "idx": idx})

    def _unit_of(self, key: str) -> dict[str, Any] | None:
        units = {unit["key"]: unit for unit in self.document["generators"]}
        return units.get(key.split("/")[0]) if "/" in key else None

    def _there(self, row: dict[str, Any], *buses: int) -> bool:
        return bool(row["in_service"]) and all(self.live[bus] for bus in buses)

    def topology(self) -> dict[str, Any]:
        document, named = self.document, self.named
        buses = {bus["number"]: bus for bus in document["buses"]}
        dynamic = {row["generator"] for row in self.dynamics}
        branches = [
            {
                "name": named[row["key"]], "from": row["from"], "to": row["to"], "ckt": str(row["ckt"]),
                "kind": kind, "sienna_type": "Line" if kind == "line" else "TapTransformer",
                "r_pu": row["r_pu"], "x_pu": row["x_pu"], "b_pu": row.get("b_pu") or 0.0,
                "tap": row.get("tap") or 1.0, "shift_rad": math.radians(row.get("shift_deg") or 0.0),
                "rate_mva": row.get("rate_a_mva"), "available": self._there(row, row["from"], row["to"]),
            }
            for kind, rows in (("line", document["lines"]), ("transformer", document["transformers"]))
            for row in rows
        ]
        return {
            "base_mva": document["base_mva"],
            "freq_hz": document["freq_hz"],
            "buses": sorted(
                (
                    {
                        "number": number, "name": self.called[number], "vn_kv": bus["vn_kv"],
                        "type": _TYPES[bus["type"]] if self.live[number] else "ISOLATED",
                        "v_pu": bus["v_pu"] or 1.0,
                        "angle_rad": math.radians(bus["angle_deg"] or 0.0),
                        "available": self.live[number],
                    }
                    for number, bus in buses.items()
                ),
                key=lambda row: row["number"],
            ),
            "branches": sorted(
                branches,
                key=lambda row: (*sorted((row["from"], row["to"])), row["ckt"], row["name"]),
            ),
            "generators": sorted(
                (
                    {
                        "name": named[unit["key"]], "bus": unit["bus"], "id": str(unit["id"]),
                        "kind": "Slack" if buses[unit["bus"]]["type"] == "ref" else "PV",
                        "sienna_type": "ThermalStandard",
                        "p_mw": unit["p_mw"] or 0.0, "q_mvar": unit["q_mvar"] or 0.0,
                        "v_set_pu": unit["v_set_pu"] or 1.0,
                        "q_min_mvar": unit["q_min_mvar"], "q_max_mvar": unit["q_max_mvar"],
                        "mbase_mva": document["base_mva"],
                        "available": self._there(unit, unit["bus"]),
                        "has_dynamics": named[unit["key"]] in dynamic,
                    }
                    for unit in document["generators"]
                ),
                key=lambda row: (row["bus"], row["id"], row["name"]),
            ),
            "loads": sorted(
                (
                    {
                        "name": named[load["key"]], "bus": load["bus"], "id": str(load["id"]),
                        "sienna_type": "PowerLoad", "p_mw": load["p_mw"] or 0.0,
                        "q_mvar": load["q_mvar"] or 0.0, "available": self._there(load, load["bus"]),
                    }
                    for load in document["loads"]
                ),
                key=lambda row: (row["bus"], row["id"], row["name"]),
            ),
            "shunts": [
                {
                    "name": named[shunt["key"]], "bus": shunt["bus"], "order": order, "kind": "fixed",
                    "sienna_type": "FixedAdmittance", "g_mw": shunt["g_mw"] or 0.0,
                    "b_mvar": shunt["b_mvar"] or 0.0, "available": self._there(shunt, shunt["bus"]),
                }
                for order, shunt in enumerate(document["shunts"], start=1)
            ],
            "dynamics": sorted(
                self.dynamics, key=lambda row: (row["bus"], str(row["id"]), row["model"])
            ),
        }

    def stated_powers(self) -> dict[str, Any]:
        """A power flow answer with the voltages and powers the document states."""
        topology = self.topology()
        kept = ("name", "bus", "id", "p_mw", "q_mvar")
        return {
            "converged": True,
            "tolerance": 1e-9,
            "max_iterations": 30,
            "notes": [],
            "buses": [
                {field: row[field] for field in ("number", "v_pu", "angle_rad")}
                for row in topology["buses"]
            ],
            "branches": [
                {
                    "name": row["name"], "from": row["from"], "to": row["to"], "ckt": row["ckt"],
                    "p_from_mw": 0.0, "q_from_mvar": 0.0, "p_to_mw": 0.0, "q_to_mvar": 0.0,
                }
                for row in topology["branches"]
            ],
            "generators": [{field: row[field] for field in kept} for row in topology["generators"]],
            "loads": [{field: row[field] for field in kept} for row in topology["loads"]],
        }
