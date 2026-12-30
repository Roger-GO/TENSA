#!/usr/bin/env python3
"""Write the models of ANDES and their parameters, as TENSA offers them, to one file.

The server process never imports ANDES, so what a person or a script can add to a
system is read from ANDES here and kept in the package, in
``server/src/tensa/core/andes_models.json``. ``tensa.core.wrapper.params`` puts it
together with the hand-written table of the common models: those keep the order,
the kinds and the required flags they have there, and gain what they lack.

Regenerate it when ANDES is upgraded, from the root of the repository::

    PYTHONPATH=server/src python scripts/build_andes_models.py

``server/tests/unit/test_andes_models.py`` fails when the file is not what the
installed ANDES gives.

Every model is written except those of ``LEFT_OUT_GROUPS``, and every parameter
that is the model's own except those of ``LEFT_OUT_PARAMS``. A parameter that ANDES
reads from another device (``ExtParam``) is no parameter of the model.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

OUT = Path(__file__).resolve().parents[1] / "server" / "src" / "tensa" / "core" / "andes_models.json"

#: Groups whose models are no element of a system, with the reason.
LEFT_OUT_GROUPS = {
    "Information": "Summary holds free text about the case and takes no part in any run",
    "OutputSelect": "Output picks what ANDES stores, which a run's own request does in TENSA",
    "TimedEvent": "Fault, Toggle and Alter are disturbances, which have a route of their own",
}

#: Parameters no run and no table has a use for, with the reason.
LEFT_OUT_PARAMS = {
    "xcoord": "where a bus stands is kept in the layout of the diagram",
    "ycoord": "where a bus stands is kept in the layout of the diagram",
    "subidx": "the number of a generator on its bus in a PSS/E file, which ANDES saves nowhere",
    "wmod": "a control mode of a PSS/E file, which ANDES neither uses nor saves",
    "coi2": "names a device of COI2, a model ANDES does not have",
}

#: The kind of a reference by what it names; any other is text with ``refers_to``.
KIND_OF_TARGET = {
    "ACNode": "bus_idx",
    "Bus": "bus_idx",
    "StaticGen": "gen_idx",
    "SynGen": "syn_idx",
}

#: One spelling for each unit ANDES writes in several ways. ``None`` is no unit.
UNITS = {
    "bool": None,
    "boolean": None,
    "int": None,
    "float": None,
    "string": None,
    "p.u.": "pu",
    "p.u": "pu",
    "sec": "s",
    "second": "s",
    "seconds": "s",
    "radian": "rad",
    "degree": "deg",
    "deg.": "deg",
    "p.u./sec": "pu/s",
    "p.u./deg.": "pu/deg",
    "p.u.(sys)": "pu (system base)",
    "p.u. (mach base)": "pu (machine base)",
    "p.u. (gen base)": "pu (machine base)",
    "p.u. (MW)": "pu (MW)",
    "p.u. (Hz)": "pu (Hz)",
    "p.u. (power)": "pu (power)",
    "kWs/KVA": "kWs/kVA",
}

#: Units ANDES leaves out, or has wrong (a rating is in MVA, not in MW).
UNIT_OF = {
    "Sn": "MVA",
    "Vn": "kV",
    **{(m, p): "pu" for m in ("PV", "Slack") for p in ("v0", "vmax", "vmin", "ra", "xs")},
}

#: What a model is where ANDES has no line on it.
INFO = {
    "TGOV1": "Steam turbine and governor.",
    "TGOV1DB": "Steam turbine and governor (TGOV1) with a speed deadband.",
    "GAST": "Gas turbine and governor.",
    "HYGOV": "Hydro turbine and governor.",
    "HYGOVDB": "Hydro turbine and governor (HYGOV) with a speed deadband.",
    "HYGOV4": "Hydro turbine and governor, type 4.",
    "IEESGO": "IEEE standard turbine and governor.",
    "IEEEVC": "IEEE voltage compensator, between a machine and its exciter.",
    "EXDC2": "DC exciter, IEEE type DC2.",
    "ESDC1A": "DC exciter, IEEE type DC1A.",
    "ESDC2A": "DC exciter, IEEE type DC2A.",
    "IEEET1": "DC exciter, IEEE type 1.",
    "IEEET3": "Exciter, IEEE type 3.",
    "EXAC1": "AC exciter, IEEE type AC1.",
    "EXAC2": "AC exciter, IEEE type AC2.",
    "AC8B": "AC exciter, IEEE type AC8B, with a PID regulator.",
    "ESAC1A": "AC exciter, IEEE type AC1A.",
    "ESAC5A": "AC exciter, IEEE type AC5A.",
    "ESST1A": "Static exciter, IEEE type ST1A.",
    "ESST3A": "Static exciter, IEEE type ST3A.",
    "IEEEST": "IEEE stabilizer with one input signal. ANDES adds the frequency measurement "
    "it needs where none is given.",
    "ST2CUT": "Stabilizer with two input signals. ANDES adds the frequency measurement it "
    "needs where none is given.",
    "TG2": "Type 2 turbine governor: a droop with one lead-lag block.",
    "ESST4B": "Static exciter type 4B, a potential or compound source controlled rectifier.",
    "RCp": "DC line of a resistor and a capacitor in parallel.",
    "RCs": "DC line of a resistor and a capacitor in series.",
    "RLs": "DC line of a resistor and an inductor in series.",
    "RLCs": "DC line of a resistor, an inductor and a capacitor in series.",
    "RLCp": "DC line of a resistor, an inductor and a capacitor in parallel.",
}

#: What a person has to know of a model before adding one, after what it is.
WARNINGS = {
    "ESDC1A": "ANDES 2.0.0 stops a time-domain run of a system that has one: its regulator "
    "limits are read from a value that is never set. ESDC2A and IEEET1 are close to it.",
    "WTARV1": "Unfinished in ANDES 2.0.0: its pitch angle has no equation, so a time-domain "
    "run with one stops at the first step.",
    "FreqDiv": "ANDES needs one on every bus of the system.",
    "PLBVFU1": "A TimeSeries device has to give it the voltage (Vts) and the frequency (fts).",
}

#: What ANDES needs and does not mark mandatory: without it ``setup()`` or the
#: start of a time-domain run fails.
NEEDED = frozenset(
    {
        ("Line", "bus1"),
        ("Line", "bus2"),
        ("Jumper", "bus1"),
        ("Jumper", "bus2"),
        ("DGPRCT1", "busfreq"),
        ("DGPRCTExt", "busfreq"),
    }
)


def _text(value: Any) -> str | None:
    """``value`` on one line and without markup, or ``None`` where there is nothing in it."""
    text = " ".join(str(value or "").split())
    text = re.sub(r":math:`\\?([^`]*)`", r"\1", text).replace("`", "")
    return text or None


def _first_sentence(doc: Any) -> str | None:
    """The first paragraph of a docstring on one line, which is what the model is."""
    paragraph = str(doc or "").strip().split("\n\n")[0]
    text = _text(paragraph)
    return text.rstrip(".") + "." if text else None


def _default(value: Any) -> Any:
    """A default as JSON holds it; a list literal stays the text ANDES reads."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, list | tuple):
        return str(list(value))
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        return int(value) if value.is_integer() and abs(value) < 1e15 else value
    return value


def _param(model: str, name: str, param: Any, target: str | None) -> dict[str, Any]:
    from andes.core.param import IdxParam, NumParam

    from tensa.core.edit_log import is_label

    entry: dict[str, Any] = {"name": name}
    label = isinstance(param, IdxParam) and is_label(name, param)
    if label:
        entry["kind"] = "number"
    elif isinstance(param, IdxParam):
        entry["kind"] = KIND_OF_TARGET.get(target or "", "string")
    elif isinstance(param, NumParam) and param.iconvert is None:
        entry["kind"] = "number"
    else:
        # A NumParam with a converter takes a list as text: "[0.2, 0.2]".
        entry["kind"] = "string"

    default = _default(param.default)
    number_without_default = entry["kind"] == "number" and default is None and not label
    if (
        name in ("idx", "name")
        or param.get_property("mandatory")
        or (model, name) in NEEDED
        or number_without_default
    ):
        entry["required"] = True
    unit = UNITS.get(param.unit, param.unit)
    if entry["kind"] == "number":
        unit = UNIT_OF.get((model, name)) or UNIT_OF.get(name) or unit
    if unit:
        entry["unit"] = unit
    if default is not None:
        entry["default"] = default
    info = _text(param.info)
    if info and param.unit in ("bool", "boolean"):
        info += " (0 or 1)"
    if info:
        entry["info"] = info
    if target is not None and not label:
        entry["refers_to"] = target
    return entry


def build() -> dict[str, Any]:
    """What the file holds, read from the installed ANDES."""
    import andes
    from andes.core.param import ExtParam

    from tensa.core.edit_log import reference_params

    system = andes.System(no_output=True, default_config=True)
    targets = reference_params(system)
    models: dict[str, Any] = {}
    for name, model in system.models.items():
        if model.group in LEFT_OUT_GROUPS:
            continue
        params = []
        for param_name, param in model.params.items():
            if isinstance(param, ExtParam) or param_name in LEFT_OUT_PARAMS:
                continue
            target = targets.get((name, param_name))
            # ANDES declares references to groups it does not have (Region, Owner).
            known = target in system.groups or target in system.models
            if target is not None and not known and not target.startswith("<"):
                target = None
            params.append(_param(name, param_name, param, target))
        # The name before the status, as every table and form has it.
        first = [p for wanted in ("idx", "name") for p in params if p["name"] == wanted]
        rest = [p for p in params if p["name"] not in ("idx", "name")]
        told = (INFO.get(name) or _first_sentence(type(model).__doc__), WARNINGS.get(name))
        models[name] = {
            "group": model.group,
            "info": " ".join(text for text in told if text) or None,
            "params": first + rest,
        }
    return {"andes": andes.__version__, "models": models}


def dump(data: dict[str, Any]) -> str:
    """The file's text: one line per parameter, so a change of ANDES reads as a diff."""
    lines = ["{", f' "andes": {json.dumps(data["andes"])},', ' "models": {']
    models = list(data["models"].items())
    for position, (name, model) in enumerate(models):
        lines.append(f"  {json.dumps(name)}: {{")
        lines.append(f'   "group": {json.dumps(model["group"])},')
        lines.append(f'   "info": {json.dumps(model["info"], ensure_ascii=False)},')
        lines.append('   "params": [')
        rows = [f"    {json.dumps(param, ensure_ascii=False)}" for param in model["params"]]
        lines.append(",\n".join(rows))
        lines.append("   ]")
        lines.append("  }" + ("," if position < len(models) - 1 else ""))
    lines += [" }", "}"]
    return "\n".join(lines) + "\n"


def main() -> None:
    data = build()
    OUT.write_text(dump(data), encoding="utf-8", newline="\n")
    params = sum(len(model["params"]) for model in data["models"].values())
    print(f"{len(data['models'])} models, {params} parameters of ANDES {data['andes']}")


if __name__ == "__main__":
    main()
