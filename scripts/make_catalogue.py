"""Write TENSA's catalogue of element kinds from the definitions of the engines.

``server/src/tensa/engines/language/catalogue.json`` is what the case document and the TENSA
workbook are written in: every kind of element, its parameters with unit, base, default and
meaning, what each reference points at, and how each engine calls them. It is made from the
whole of what the engines define, never from what a case happens to hold. Run it again when an
engine is upgraded and read the difference:

    python scripts/make_catalogue.py <psse_dynamic_mapping.yaml of PowerSystems>
"""

from __future__ import annotations

import ast
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

OUT = Path(__file__).parents[1] / "server/src/tensa/engines/language/catalogue.json"

#: Targets ANDES declares under a name it has no model or group of.
RENAMED = {"Synchronous": "SynGen"}
#: Values ANDES declares as references to a model it does not have: they are labels.
LABELS = {"Region", "Owner", "COI2"}
#: What a parameter is per unit of, by the property ANDES gives it.
BASES = {
    "power": "machine power", "ipower": "1 / machine power", "z": "machine impedance",
    "y": "machine admittance", "r": "machine impedance", "g": "machine admittance",
    "current": "machine current", "voltage": "rated voltage",
    "dc_voltage": "rated DC voltage", "dc_current": "rated DC current",
}  # fmt: skip


def default_of(value: Any) -> Any:
    """A default as JSON has it. ``None`` stands for none, which is what a NaN means."""
    if isinstance(value, float) and math.isnan(value):
        return None
    return value if isinstance(value, int | float | str | list | type(None)) else str(value)


def andes_kinds() -> dict[str, dict[str, Any]]:
    import andes
    from andes.core.param import ExtParam, IdxParam, NumParam

    from tensa.core.edit_log import _NOT_REFERENCES, _PAIRED_REFERENCES, _UNTYPED_REFERENCES

    system = andes.System(no_output=True, default_config=True)
    kinds: dict[str, dict[str, Any]] = {}
    for name, model in system.models.items():
        params: dict[str, dict[str, Any]] = {}
        for own, param in model.params.items():
            if own == "idx" or isinstance(param, ExtParam):
                continue
            entry: dict[str, Any] = {"type": "text"}
            if isinstance(param, IdxParam) and (name, own) not in _NOT_REFERENCES:
                pair = _PAIRED_REFERENCES.get(name)
                target = RENAMED.get(param.model, param.model) or _UNTYPED_REFERENCES.get((name, own))
                if pair and own == pair[1]:
                    entry = {"type": "reference", "kind_in": pair[0]}
                elif target not in LABELS:
                    if target not in system.models and target not in system.groups:
                        raise SystemExit(f"{name}.{own} refers to {target!r}, which is nothing")
                    entry = {"type": "reference", "to": target}
            elif getattr(param, "iconvert", None) is not None:
                entry = {"type": "list"}
            elif isinstance(param, NumParam):
                entry = {"type": "flag" if param.unit == "bool" else "number"}
                if param.unit and param.unit != "bool":
                    entry["unit"] = param.unit
                if base := next((text for key, text in BASES.items() if param.get_property(key)), None):
                    entry["per_unit_of"] = base
            entry["default"] = default_of(param.default)
            if param.get_property("mandatory"):
                entry["required"] = True
            if param.info:
                entry["help"] = " ".join(str(param.info).split())
            params[own] = entry
        kinds[name] = {"group": model.group, "params": params, "engines": {"andes": name}}
    return kinds


def psse_records() -> dict[str, list[str]]:
    """The values of each PSS/E record in their order, as VeraGrid's two tables name them.

    Its integers (the flags and the buses it names, ICONs to PSS/E) come before its constants.
    """
    import VeraGridEngine

    folder = Path(VeraGridEngine.__file__).parent / "IO/raw/versioned/base"
    records: dict[str, list[str]] = {}
    for file in ("dyr_standard_schemas.py", "dyr.py"):
        for node in ast.walk(ast.parse((folder / file).read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            called = getattr(node.func, "id", getattr(node.func, "attr", ""))
            if called == "dict":
                for word in node.keywords:
                    if word.arg and re.fullmatch(r"[A-Z][A-Z0-9]+", word.arg) and isinstance(word.value, ast.Tuple):
                        names = [getattr(item, "value", None) for item in word.value.elts]
                        if names and all(isinstance(item, str) for item in names):
                            records.setdefault(word.arg, names)  # type: ignore[arg-type]
            elif called == "DynamicModelSchema" and len(node.args) >= 2:
                name = getattr(node.args[0], "value", None)
                if isinstance(name, str) and isinstance(node.args[1], ast.Tuple):
                    names = [getattr(item, "value", None) for item in node.args[1].elts]
                    if all(isinstance(item, str) for item in names):
                        head = [item.value for item in node.args[2].elts] if len(node.args) > 2 else []
                        records[name] = head + names  # type: ignore[assignment,operator]
    return records


#: What a kind only a PSS/E record describes is connected to, by its group: the record names a bus
#: and the id of a unit on it, which stand for the element of this group there.
CONNECTED = {
    "SynGen": {"bus": "ACNode", "gen": "StaticGen"}, "RenGen": {"bus": "ACNode", "gen": "StaticGen"},
    "Exciter": {"syn": "SynGen"}, "TurbineGov": {"syn": "SynGen"},
    "PSS": {"avr": "Exciter"}, "VoltComp": {"avr": "Exciter"},
    "OverexcitationLimiter": {"avr": "Exciter"}, "UnderexcitationLimiter": {"avr": "Exciter"},
    "TurbineLoadController": {"syn": "SynGen"}, "RenExciter": {"reg": "RenGen"},
    "RenMechanical": {"ree": "RenExciter"}, "RenPlant": {"ree": "RenExciter"},
}  # fmt: skip


def andes_records(kinds: dict[str, dict[str, Any]]) -> dict[str, list[Any]]:
    """What each value of a PSS/E record is in ANDES's own words, for the records it reads.

    A value is the name of a param, or says how it is made: ``times`` of a param (H is half of
    M), a ``bus`` a param names, one ``end`` of a ``branch``, or the ``bus`` and the ``id`` of the
    unit a machine is. A value ANDES reads and drops gets a param of its own, so that it is kept.
    """
    import andes
    import yaml

    from tensa.core.dyr_columns import PSSE_COLUMNS

    spec = yaml.safe_load((Path(andes.__file__).parent / "io/psse-dyr.yaml").read_text(encoding="utf-8"))
    whole = {
        ("IEEEG1", "BUS2"): {"unit": "syn2", "take": "bus"},
        ("IEEEG1", "ID2"): {"unit": "syn2", "take": "id"},
        ("REPCA1", "BUS1"): {"branch": "line", "end": "from"},
        ("REPCA1", "BUS2"): {"branch": "line", "end": "to"},
        ("REPCA1", "CKTID"): {"branch": "line", "end": "circuit"},
    }
    records: dict[str, list[Any]] = {}
    for name, entry in spec.items():
        if entry.get("destination") != name or entry["inputs"][:2] != ["BUS", "ID"]:
            continue
        param_of: dict[str, Any] = {}
        for param, source in entry["outputs"].items():
            column, _, rule = str(source).partition(";")
            column = column.split(".")[-1].strip()
            if "2 * x" in rule:
                param_of[column] = {"param": param, "times": 0.5}
            elif "None" in rule:
                param_of[column] = {"bus": param}
            else:
                param_of.setdefault(column, param)
        order = PSSE_COLUMNS.get(name)
        record: list[Any] = []
        for column in order or entry["inputs"][2:]:
            here = whole.get((name, column)) or (column if order else param_of.get(column))
            if here is None:
                kinds[name]["params"][column] = {
                    "type": "number", "default": 0, "help": "a value of the PSS/E record ANDES does not use",
                }  # fmt: skip
                here = column
            params = kinds[name]["params"]
            if isinstance(here, str) and here not in params:
                # ANDES's reader names the speeds of WTTQA1's curve spd1 where its model has sp1.
                here = {item.replace("sp", "spd"): item for item in params}[here]
            if isinstance(here, str) and params[here]["type"] == "reference":
                here = {"bus": here}
            record.append(here)
        records[name] = record
    return records


#: The group of a record, by the role VeraGrid's reader gives it.
GROUPS = {
    "COMPENSATOR": "VoltComp", "EXCITER": "Exciter", "GOVERNOR": "TurbineGov",
    "LOAD_MOTOR": "Motor", "MACHINE": "SynGen", "STABILIZER": "PSS",
    "OVEREXCITATION": "OverexcitationLimiter", "UNDEREXCITATION": "UnderexcitationLimiter",
    "TURBINE_LOAD_CONTROLLER": "TurbineLoadController", "DERA_CONVERTER": "DG",
    "RENEWABLE_CONVERTER": "RenGen", "RENEWABLE_ELECTRICAL_CONTROL": "RenExciter",
    "RENEWABLE_MECHANICAL_CONTROL": "RenMechanical", "RENEWABLE_PLANT_CONTROL": "RenPlant",
}  # fmt: skip


def psse_groups() -> dict[str, str]:
    """The group of every PSS/E record VeraGrid's reader takes."""
    import VeraGridEngine

    file = Path(VeraGridEngine.__file__).parent / "IO/raw/dyr_to_veragrid.py"
    groups: dict[str, str] = {}
    for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
        if isinstance(node, ast.keyword) and node.arg and isinstance(node.value, ast.Call):
            call = node.value
            if getattr(call.func, "id", "") == "PsseDynamicBinding" and call.args:
                role = getattr(call.args[0], "attr", None)
                if role not in GROUPS:
                    raise SystemExit(f"{node.arg} has the role {role!r}, which has no group here")
                groups[node.arg] = GROUPS[role]
    return groups


#: The part of a unit PowerSystems holds a model in, by the slot of its record mapping.
SIENNA_PARTS = {
    "Machine": "machine",
    "Shaft": "shaft",
    "AVR": "avr",
    "TurbineGov": "prime_mover",
    "PSS": "pss",
    "Converter": "converter",
    "ActivePowerControl": "active_power_control",
    "ReactivePowerControl": "reactive_power_control",
    "InnerControl": "inner_control",
    "DynamicInjection": "dynamic_injection",
}
#: What a record leaves to the ``.raw`` file, by the field of the machine that holds it: the
#: param of the kind, and the field of the generator record for a kind without that param.
SIENNA_FROM_THE_UNIT = {"R": ("ra", "r_source_pu"), "Xd_p": ("xd1", "x_source_pu")}
#: The fields of the one machine whose record has none of them.
SIENNA_CLASSICAL = ("R", "Xd_p", "eq_p")
#: How a saturation is switched off by the names of the params, which PowerSystems says with zeros.
SIENNA_OFF = (
    (("S10", "S12"), (0.0, 1.0)),
    (("E1", "SE1", "E2", "SE2"), (0.0, 0.0, 1.0, 1.0)),
)
#: Two params PowerSystems has one field for, the second of them, as a PSS/E record has it too.
SIENNA_SAME = {"xq2": "xd2"}


class Sienna:
    """What PowerSystems says of the records it reads, from its mapping and its own source."""

    def __init__(self, mapping: Path) -> None:
        import yaml

        held = yaml.safe_load(mapping.read_text(encoding="utf-8"))
        self.kinds: dict[str, dict[str, str]] = {
            kind: parts
            for part in ("generator_mapping", "inverter_mapping", "additional_mapping")
            for kind, parts in held[part][0].items()
        }
        self.places: dict[str, Any] = held["parameter_mapping"][0]
        source = mapping.parents[1]
        structs = json.loads((source / "descriptors/power_system_structs.json").read_text(encoding="utf-8"))
        self.fields: dict[str, list[str]] = {
            item["struct_name"]: [field["name"] for field in item.get("fields", [])]
            for item in structs.get("auto_generated_structs", structs)
        }
        self.renamed: dict[str, str] = {}
        for path in sorted(source.rglob("*.jl")):
            text = path.read_text(encoding="utf-8")
            # A machine written by hand: its fields are the arguments of its constructor.
            for name, listed in re.findall(r"^function (\w+)\(\n((?:\s+\w+::[^\n]+,\n)+)\)", text, re.M):
                self.fields.setdefault(name, re.findall(r"^\s+(\w+)::", listed, re.M))
            for name, other in re.findall(r"^const (\w+) = (\w+)$", text, re.M):
                self.renamed[name] = other

    def slots(self, kind: str) -> dict[str, tuple[str, dict[str, float | list[int]]]]:
        """The part, its type, and what each of its fields takes: positions of the record, or a number."""
        parts: dict[str, tuple[str, dict[str, float | list[int]]]] = {}
        for slot, struct in self.kinds[kind].items():
            places = self.places[struct]
            if isinstance(places, dict):
                places = places[kind]
            held = self.renamed.get(struct, struct)
            if slot == "Shaft":
                held = "SingleMass"
            taken: dict[str, float | list[int]] = {}
            for field, place in zip(self.fields[held], places, strict=False):
                if isinstance(place, float):
                    taken[field] = place
                elif place != "NaN":
                    taken[field] = [int(item) for item in re.findall(r"\d+", str(place))]
            parts[SIENNA_PARTS[slot]] = (held, taken)
        return parts

    def constants(self, kind: str) -> list[str]:
        """The constants of a record by PowerSystems' own field names, in the order of the record."""
        names: dict[int, str] = {}
        for _, taken in self.slots(kind).values():
            for field, places in taken.items():
                if isinstance(places, list):
                    for part, place in enumerate(places, 1):
                        names[place] = field if len(places) == 1 else f"{field}_{part}"
        return [names.get(place, f"c{place}") for place in range(1, max(names) + 1)]

    def parts(self, kind: str, held: dict[str, Any]) -> dict[str, Any]:
        """The parts of ``kind`` with what each field is made of, by the names of its params.

        A field takes a param, an item of the record layout (``psse``: a bus, an end of a branch,
        a param and its factor), a list of these for a pair of limits or a curve, or
        ``{"value": number}`` where the record has no place for it. ``unit`` names the field of
        the generator record that stands in for a param that is not given.
        """
        layout = held["psse"]
        slots = self.slots(kind)
        last = max(
            place
            for _, taken in slots.values()
            for places in taken.values()
            if isinstance(places, list)
            for place in places
        )
        # PowerSystems' mapping of a record that begins with another machine counts from after it.
        ahead = sum(isinstance(item, dict) and "unit" in item for item in layout)
        if last == len(layout) - ahead:
            layout = layout[ahead:]
        # A lower voltage threshold no voltage is under is none, which is a zero there.
        layout = [{"param": item, "least": 0.0} if item == "VCL" else item for item in layout]
        named: dict[str, Any] = {}
        for part, (struct, taken) in slots.items():
            fields: dict[str, Any] = {
                field: {"value": places} if isinstance(places, float) else [layout[place - 1] for place in places]
                for field, places in taken.items()
            }
            for field, value in fields.items():
                if isinstance(value, list) and len(value) == 1:
                    fields[field] = value[0]
            if struct == "BaseMachine":
                fields = {field: {"value": 1.0} for field in SIENNA_CLASSICAL}
            for field, (param, own) in SIENNA_FROM_THE_UNIT.items() if part == "machine" else ():
                if isinstance(fields.get(field), dict) and "value" in fields[field]:
                    fields[field] = {"param": param, "unit": own} if param in held["params"] else {"unit": own}
            named[part] = {"type": struct, "fields": fields}
        used = {
            item
            for places in named.values()
            for value in places["fields"].values()
            for item in (value if isinstance(value, list) else [value])
            if isinstance(item, str)
        }
        for names, values in SIENNA_OFF:
            if used >= set(names) and "andes" in held["engines"]:
                named["off"] = {"params": list(names), "values": list(values)}
        same = {
            name: twin for name, twin in SIENNA_SAME.items() if name in held["params"] and twin in used
        }
        if same:
            named["same"] = same
        return named


def andes_dyr_only(kinds: dict[str, dict[str, Any]]) -> list[str]:
    """The records only ANDES's reader takes."""
    return list(andes_records(kinds))


def main(mapping: Path) -> None:
    from tensa.engines.language.psse import _WRITTEN_AS

    kinds = andes_kinds()
    records = psse_records()
    held = Sienna(mapping)
    sienna = held.kinds.keys()
    groups = psse_groups()
    for name in andes_dyr_only(kinds):
        records.setdefault(name, [])
    for name in sorted(sienna - records.keys()):
        records[name] = held.constants(name)
    # A record nothing names the constants of keeps them by position, in ``values``.
    for name in groups:
        records.setdefault(name, [])
    own = andes_records(kinds)
    for name, constants in records.items():
        connected = CONNECTED.get(groups.get(name) or "", {"bus": "ACNode"})
        kind = kinds.setdefault(
            name,
            {
                "group": groups.get(name),
                "params": {
                    **{
                        item: {"type": "reference", "to": to, "default": None, "required": True}
                        for item, to in connected.items()
                    },
                    **{item: {"type": "number", "default": None} for item in constants},
                },
                "engines": {},
            },
        )
        kind["psse"] = own.get(name) or constants or None
        if name in own and constants and len(constants) != len(own[name]):
            print(f"{name}: ANDES reads {len(own[name])} values, VeraGrid {len(constants)}")
        if name in groups:
            kind["engines"]["veragrid"] = name
    unnamed = sorted(sienna - kinds.keys())
    for name in sienna & kinds.keys():
        kinds[name]["engines"]["sienna"] = name
        kinds[name]["sienna"] = held.parts(name, kinds[name])
    for name, (other, difference) in _WRITTEN_AS.items():
        if other in sienna:
            kinds[name]["sienna"] = {"as": other, "differs": difference[0].upper() + difference[1:]}
    OUT.write_text(json.dumps({"form": 1, "kinds": dict(sorted(kinds.items()))}, indent=1) + "\n", encoding="utf-8", newline="\n")
    count = {engine: sum(engine in kind["engines"] for kind in kinds.values()) for engine in ("andes", "sienna", "veragrid")}
    print(len(kinds), "kinds,", sum(len(kind["params"]) for kind in kinds.values()), "parameters; engines", count)
    print("records of Sienna nothing names the constants of:", unnamed)
    print("kinds with no group:", [name for name, kind in kinds.items() if kind["group"] is None])
    print("records kept by position:", [name for name, kind in kinds.items() if "psse" in kind and not kind["psse"]])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
