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
    """The constants of each PSS/E record in their order, as VeraGrid's two tables name them."""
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
                        records[name] = names  # type: ignore[assignment]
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


def sienna_constants(mapping: str, structs: Path, record: str) -> list[str] | None:
    """The constants of a record by PowerSystems' own field names, in the order of the record."""
    head, tail = mapping.split("parameter_mapping:")
    found = re.search(rf"^\s*{record}:\s*\{{(.*?)\}}", head, re.M | re.S)
    if found is None:
        return None
    held = json.loads(structs.read_text(encoding="utf-8"))
    fields = {
        item["struct_name"]: [field["name"] for field in item.get("fields", [])]
        for item in held.get("auto_generated_structs", held)
    }
    names: dict[int, str] = {}
    for struct in re.findall(r"\w+:\s*(\w+)", found[1]):
        listed = re.search(rf"^\s*(?:{struct}|{record}):\s*\[(.*?)\]", tail, re.M | re.S)
        if listed is None:
            return None
        slots = re.findall(r"'[^']*'|[\w.]+", re.sub(r"#.*", "", listed[1]))
        for slot, field in zip(slots, fields.get(struct, []), strict=False):
            places = [int(item) for item in re.findall(r"\d+", slot)] if "." not in slot else []
            for part, place in enumerate(places, 1):
                names[place] = field if len(places) == 1 else f"{field}_{part}"
    return [names.get(place, f"c{place}") for place in range(1, max(names) + 1)] if names else None


def main(mapping: Path) -> None:
    kinds = andes_kinds()
    records = psse_records()
    text = mapping.read_text(encoding="utf-8").split("parameter_mapping:")[0]
    sienna = set(re.findall(r"^\s*([A-Z][A-Z0-9]+):\s*$", text, re.M))
    groups = psse_groups()
    whole = mapping.read_text(encoding="utf-8")
    structs = mapping.parents[1] / "descriptors/power_system_structs.json"
    for name in sorted(sienna - records.keys()):
        if (constants := sienna_constants(whole, structs, name)) is not None:
            records[name] = constants
    # A record nothing names the constants of keeps them by position, in ``values``.
    for name in groups:
        records.setdefault(name, [])
    for name, constants in records.items():
        kind = kinds.setdefault(
            name,
            {
                "group": groups.get(name),
                "params": {item: {"type": "number", "default": None} for item in constants},
                "engines": {},
            },
        )
        kind["psse"] = constants or None
        if name in groups:
            kind["engines"]["veragrid"] = name
    unnamed = sorted(sienna - kinds.keys())
    for name in sienna & kinds.keys():
        kinds[name]["engines"]["sienna"] = name
    OUT.write_text(json.dumps({"form": 1, "kinds": dict(sorted(kinds.items()))}, indent=1) + "\n", encoding="utf-8")
    count = {engine: sum(engine in kind["engines"] for kind in kinds.values()) for engine in ("andes", "sienna", "veragrid")}
    print(len(kinds), "kinds,", sum(len(kind["params"]) for kind in kinds.values()), "parameters; engines", count)
    print("records of Sienna nothing names the constants of:", unnamed)
    print("kinds with no group:", [name for name, kind in kinds.items() if kind["group"] is None])
    print("records kept by position:", [name for name, kind in kinds.items() if "psse" in kind and not kind["psse"]])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
