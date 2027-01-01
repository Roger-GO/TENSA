"""Write TENSA's catalogue of element kinds from the definitions of the engines.

``server/src/tensa/engines/language/catalogue.json`` is what the case document and the TENSA
workbook are written in: every kind of element, its parameters with unit, base, default and
meaning, what each reference points at, and how each engine calls them. It is made from the
whole of what the engines define, never from what a case happens to hold. The units and the
meanings come from ``catalogue_units.py``, and the base of a value ANDES converts from how
ANDES converts it. VeraGrid is named for the kinds it runs a study with and not for all it reads:
``try_veragrid_kinds.py`` tries each, and is run first when VeraGrid is upgraded. Run this again
when an engine is upgraded and read the difference:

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

sys.path.insert(0, str(Path(__file__).parent))

import catalogue_units

OUT = Path(__file__).parents[1] / "server/src/tensa/engines/language/catalogue.json"

#: What VeraGrid reads and does not run, with the reason. ``try_veragrid_kinds.py`` finds them.
NOT_RUN = Path(__file__).parent / "veragrid_not_run.json"

#: Targets ANDES declares under a name it has no model or group of.
RENAMED = {"Synchronous": "SynGen"}
#: Values ANDES declares as references to a model it does not have: they are labels.
LABELS = {"Region", "Owner", "COI2"}
#: What a value ANDES converts is per unit of, by the property ANDES gives it.
QUANTITIES = {
    "power": "{} power", "ipower": "1 / {} power", "z": "{} impedance", "y": "{} admittance",
    "r": "{} DC impedance", "g": "{} DC admittance", "current": "{} current",
    "dc_current": "{} DC current",
}  # fmt: skip
#: Groups whose elements are electrical machines or stand for one.
MACHINES = {"SynGen", "RenGen", "Motor", "StaticGen"}
#: A bias in MW, which ANDES multiplies by a ratio of powers.
SCALED_OTHERWISE = {("ACE", "bias"), ("ACEc", "bias")}
#: What ANDES fills in for every element and TENSA does not take for the case's: without them a load
#: is one of constant power in a power flow at any voltage (``engines/andes/own_numbers.py``).
NOT_A_DEFAULT = {("PQ", "vmin"), ("PQ", "vmax")}


def andes_base(model: Any, name: str) -> str | None:
    """What a value is per unit of, by how ANDES converts it (``System.calc_pu_coeff``).

    ANDES multiplies a marked value by a ratio of the model's own ``Sn`` and the system base.
    ``Sn`` is the model's own number, or that of the machine it belongs to, or the rating
    of the turbine where one is given (``NumSelect``). A model without ``Sn`` takes the system
    base, whatever its text says, and a DC element its own DC voltage and current. What the
    ANDES adapter converts itself has its base in ``catalogue_units.py``.
    """
    from andes.core.param import ExtParam
    from andes.core.service import NumSelect

    from tensa.engines.andes.bases import QUANTITY

    param = model.params[name]
    quantity = next((text for key, text in QUANTITIES.items() if param.get_property(key)), None)
    if quantity is None or (model.class_name, name) in SCALED_OTHERWISE | QUANTITY.keys():
        return None
    if " DC " in quantity:
        return quantity.format("device")
    rating = model.__dict__.get("Sn")
    if rating is None:
        return quantity.format("system")
    if isinstance(rating, NumSelect):
        return quantity.format("turbine")
    if isinstance(rating, ExtParam) or model.group in MACHINES:
        return quantity.format("machine")
    return quantity.format("device")


def default_of(value: Any) -> Any:
    """A default as JSON has it. ``None`` stands for none, which is what a NaN means."""
    if isinstance(value, float) and math.isnan(value):
        return None
    return value if isinstance(value, int | float | str | list | type(None)) else str(value)


def andes_kinds() -> dict[str, dict[str, Any]]:
    import andes
    from andes.core.param import ExtParam, IdxParam, NumParam

    from tensa.engines.andes.references import (
        _NOT_REFERENCES,
        _PAIRED_REFERENCES,
        _UNTYPED_REFERENCES,
    )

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
                if base := andes_base(model, own):
                    entry["per_unit_of"] = base
            entry["default"] = None if (name, own) in NOT_A_DEFAULT else default_of(param.default)
            # ANDES's source has some of its numbers in quotes, and a flag as True.
            if entry["type"] in ("number", "flag") and isinstance(entry["default"], str | bool):
                value = float(entry["default"])
                entry["default"] = int(value) if value.is_integer() else value
            if param.get_property("mandatory"):
                entry["required"] = True
            if param.info:
                entry["help"] = " ".join(str(param.info).split())
            params[own] = entry
        kinds[name] = {"group": model.group, "params": params, "engines": {"andes": name}}
    return kinds


#: The constants of a record both sources lack, by the names PSS/E prints them with.
PRINTED = {
    "TGOV1DU": ["R", "T1", "VMAX", "VMIN", "T2", "T3", "Dt", "DBH", "DBL", "TRATE"],
}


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
        ("WTTQA1", "TRATE"): "Tn",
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
                    "type": "number", "default": 0, "help": "A value of the PSS/E record that ANDES does not use.",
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


def describe(kinds: dict[str, dict[str, Any]]) -> list[str]:
    """Give every parameter its unit, its base and its text, and name those without a unit.

    ``"unit": ""`` is a value without a unit, which a flag, a text and a reference to a file or a
    model by name also are. No ``unit`` at all is one that is not known. A reference has none.
    """
    used, unknown = set(), []
    for kind, item in kinds.items():
        for name, param in item["params"].items():
            told = catalogue_units.entry_of(kind, item["group"], name)
            if told is not None:
                used.add((told.section, told.name))
            if param["type"] == "reference":
                if not param.get("help") and told is not None:
                    param["help"] = told.help
                continue
            if told is None or not told.number:
                if param["type"] == "number":
                    unknown.append(f"{kind}.{name}")
                else:
                    param["unit"] = ""
                continue
            if told.unit is None:
                unknown.append(f"{kind}.{name}")
            else:
                param["unit"] = told.unit
            if told.base:
                if param.get("per_unit_of", told.base) != told.base:
                    raise SystemExit(f"{kind}.{name} is per unit of {param['per_unit_of']}, not of {told.base}")
                param["per_unit_of"] = told.base
            if told.help:
                param["help"] = told.help
            if "per_unit_of" in param and not ("p.u." in (unit := param.get("unit", "p.u.")) or unit == "s"):
                raise SystemExit(f"{kind}.{name} is in {param['unit']} and has a base")
    if stale := sorted(catalogue_units.tables().keys() - used):
        raise SystemExit(f"the tables speak of parameters no kind has: {stale}")
    return unknown


def put_in_order(kinds: dict[str, dict[str, Any]]) -> None:
    """The entries of every parameter in one order, whatever engine they came from."""
    order = ("type", "to", "kind_in", "unit", "per_unit_of", "default", "required", "help")
    for item in kinds.values():
        for name, param in item["params"].items():
            item["params"][name] = {key: param[key] for key in order if key in param}


def build(mapping: Path) -> tuple[dict[str, dict[str, Any]], list[str], list[str]]:
    """The kinds, the parameters whose unit is not known, and the records nothing names."""
    from tensa.engines.language.psse import _WRITTEN_AS

    kinds = andes_kinds()
    records = psse_records()
    held = Sienna(mapping)
    sienna = held.kinds.keys()
    groups = psse_groups()
    left_out: dict[str, str] = json.loads(NOT_RUN.read_text(encoding="utf-8"))
    if strange := left_out.keys() - groups.keys():
        raise SystemExit(f"{NOT_RUN.name} names what VeraGrid does not read: {sorted(strange)}")
    for name in andes_dyr_only(kinds):
        records.setdefault(name, [])
    for name, printed in PRINTED.items():
        records.setdefault(name, printed)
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
        if name in left_out:
            kind["not_run"] = {"veragrid": left_out[name]}
        elif name in groups:
            kind["engines"]["veragrid"] = name
    unnamed = sorted(sienna - kinds.keys())
    for name in sienna & kinds.keys():
        kinds[name]["engines"]["sienna"] = name
        kinds[name]["sienna"] = held.parts(name, kinds[name])
    for name, (other, difference) in _WRITTEN_AS.items():
        if other in sienna:
            kinds[name]["sienna"] = {"as": other, "differs": difference[0].upper() + difference[1:]}
    unknown = describe(kinds)
    put_in_order(kinds)
    return dict(sorted(kinds.items())), unknown, unnamed


def dump(kinds: dict[str, dict[str, Any]]) -> str:
    """The text of the file."""
    return json.dumps({"form": 1, "kinds": kinds}, indent=1) + "\n"


def main(mapping: Path) -> None:
    kinds, unknown, unnamed = build(mapping)
    OUT.write_text(dump(kinds), encoding="utf-8", newline="\n")
    count = {engine: sum(engine in kind["engines"] for kind in kinds.values()) for engine in ("andes", "sienna", "veragrid")}
    print(len(kinds), "kinds,", sum(len(kind["params"]) for kind in kinds.values()), "parameters; engines", count)
    print("no unit is known of:", unknown)
    print("records of Sienna nothing names the constants of:", unnamed)
    print("kinds with no group:", [name for name, kind in kinds.items() if kind["group"] is None])
    print("records kept by position:", [name for name, kind in kinds.items() if "psse" in kind and not kind["psse"]])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
