"""Whole systems made at random: a network of ``_networks`` with everything the analyses read.

Costs, ratings, limits and areas are complete, and every unit that holds a voltage has a machine
with, by chance, an exciter, a governor and a stabiliser, on ratings of its own. In every third
system the other units have one too. An odd seed has the part apart and the bus out of service of
``network``; an even one is a single network.
"""

from __future__ import annotations

import random
from typing import Any

from tensa.engines.case_doc import CaseDocument, validate_case_document
from tests._networks import network


def _machine(draw: random.Random, key: str, unit: dict[str, Any], base: float) -> dict[str, Any]:
    rating = unit.get("mbase_mva") or base
    common = {"Sn": rating, "D": draw.choice([0.0, 2.0]), "M": draw.uniform(5.0, 14.0)}
    if draw.random() < 0.2:
        kind, params = "GENCLS", {"xd1": 0.3, "ra": 0.003}
    else:
        xd = draw.uniform(1.2, 2.1)
        kind, params = "GENROU", {
            "xd": xd, "xq": 0.94 * xd, "xd1": 0.3, "xq1": 0.55, "xd2": 0.2, "xq2": 0.2, "xl": 0.12,
            "ra": 0.003, "Td10": draw.uniform(5.0, 9.0), "Tq10": 0.6, "Td20": 0.035, "Tq20": 0.05,
            "S10": draw.choice([0.0, 0.05]), "S12": draw.choice([0.0, 0.3]),
        }
        if not params["S10"] or not params["S12"]:
            params |= {"S10": 0.0, "S12": 0.0}
    return {
        "key": f"{key}/machine", "kind": kind, "refs": {"bus": f"bus:{unit['bus']}", "gen": key},
        "params": common | params,
    }  # fmt: skip


def _controls(draw: random.Random, key: str) -> list[dict[str, Any]]:
    made: list[dict[str, Any]] = []
    on = {"syn": f"{key}/machine"}
    exciter = draw.choice(["SEXS", "EXST1", "IEEET1", "EXDC2", None])
    params: dict[str, dict[str, float]] = {
        "SEXS": {"TATB": 0.1, "TB": 10.0, "K": 100.0, "TE": 0.05, "EMIN": -5.0, "EMAX": 6.0},
        "EXST1": {
            "TR": 0.02, "VIMAX": 0.2, "VIMIN": -0.2, "TC": 1.0, "TB": 10.0, "KA": 150.0, "TA": 0.02,
            "VRMAX": 6.0, "VRMIN": -5.0, "KC": 0.0, "KF": 0.03, "TF": 1.0,
        },
        "IEEET1": {
            "TR": 0.02, "KA": 40.0, "TA": 0.06, "VRMAX": 6.0, "VRMIN": -6.0, "KE": 1.0, "TE": 0.5,
            "KF": 0.08, "TF": 1.0, "E1": 3.0, "SE1": 0.05, "E2": 4.0, "SE2": 0.3,
        },
        "EXDC2": {
            "TR": 0.02, "KA": 40.0, "TA": 0.06, "TC": 1.0, "TB": 1.0, "VRMAX": 6.0, "VRMIN": -6.0,
            "KE": 1.0, "TE": 0.5, "KF1": 0.08, "TF1": 1.0, "E1": 3.0, "SE1": 0.05, "E2": 4.0,
            "SE2": 0.3,
        },
    }  # fmt: skip
    if exciter is not None:
        made.append({"key": f"{key}/exciter", "kind": exciter, "refs": on, "params": params[exciter]})
        if draw.random() < 0.4:
            made.append({
                "key": f"{key}/pss", "kind": "IEEEST", "refs": {"avr": f"{key}/exciter"},
                "params": {
                    "MODE": 1, "A1": 0.0, "A2": 0.0, "A3": 0.0, "A4": 0.0, "A5": 0.0, "A6": 0.0,
                    "T1": 0.1, "T2": 0.03, "T3": 0.1, "T4": 0.03, "T5": 5.0, "T6": 5.0, "KS": 5.0,
                    "LSMAX": 0.1, "LSMIN": -0.1, "VCU": 0.0, "VCL": 0.0,
                },
            })  # fmt: skip
    governor = draw.choice(["TGOV1", "GAST", "HYGOV", None])
    governors: dict[str, dict[str, float]] = {
        "TGOV1": {"R": 0.05, "VMAX": 1.5, "VMIN": 0.0, "T1": 0.3, "T2": 2.0, "T3": 7.0, "Dt": 0.0},
        "GAST": {
            "R": 0.05, "T1": 0.4, "T2": 0.1, "T3": 3.0, "AT": 1.5, "KT": 2.0, "VMAX": 1.5,
            "VMIN": 0.0, "Dt": 0.0,
        },
        "HYGOV": {
            "R": 0.05, "r": 0.4, "Tr": 6.0, "Tf": 0.05, "Tg": 0.4, "VELM": 0.2, "GMAX": 1.5,
            "GMIN": 0.0, "Tw": 1.2, "At": 1.2, "Dt": 0.0, "qNL": 0.05,
        },
    }  # fmt: skip
    if governor is not None:
        made.append({"key": f"{key}/governor", "kind": governor, "refs": on, "params": governors[governor]})
    return made


def _share_the_load(made: dict[str, Any]) -> None:
    """Give the units of each network apart its load, so that no turbine starts by taking power."""
    off = {bus["number"] for bus in made["buses"] if not bus.get("in_service", True)}
    near: dict[int, set[int]] = {bus["number"]: set() for bus in made["buses"]}
    for branch in (*made["lines"], *made["transformers"]):
        if branch.get("in_service", True) and not {branch["from"], branch["to"]} & off:
            near[branch["from"]].add(branch["to"])
            near[branch["to"]].add(branch["from"])
    left = set(near) - off
    while left:
        part, reach = set(), [min(left)]
        while reach:
            if (number := reach.pop()) not in part:
                part.add(number)
                reach += near[number]
        left -= part
        wanted = sum(
            load["p_mw"] or 0.0
            for load in made["loads"]
            if load["bus"] in part and load.get("in_service", True)
        )
        units = [u for u in made["generators"] if u["bus"] in part and u.get("in_service", True)]
        given = sum(unit["p_mw"] or 0.0 for unit in units)
        for unit in units:
            unit["p_mw"] = (unit["p_mw"] or 0.0) * wanted / given if given else wanted / len(units)


def whole_system(seed: int) -> CaseDocument:
    """A system with the data of every analysis; the same for the same ``seed``."""
    draw = random.Random(10_000 + seed)
    made = network(seed, costs=True).model_dump(mode="json", by_alias=True)
    base = made["base_mva"]
    made["freq_hz"] = draw.choice([50.0, 60.0])
    if seed % 2 == 0:
        gone = {bus["number"] for bus in made["buses"][-3:]}
        made["buses"] = made["buses"][:-3]
        for name in ("lines", "transformers"):
            made[name] = [one for one in made[name] if not {one["from"], one["to"]} & gone]
        for name in ("generators", "loads", "shunts"):
            made[name] = [one for one in made[name] if one["bus"] not in gone]
    for place, bus in enumerate(made["buses"]):
        bus |= {"v_min_pu": 0.9, "v_max_pu": 1.1, "area": 1 + place % 2}
    for branch in (*made["lines"], *made["transformers"]):
        branch["rate_a_mva"] = branch["rate_a_mva"] or 2.0 * base
    _share_the_load(made)
    devices: list[dict[str, Any]] = []
    for place, unit in enumerate(made["generators"]):
        if place % 2 == 0:
            unit["rated_power_factor"] = 0.8 + 0.05 * (place % 4)
        holds = unit.get("v_set_pu") is not None
        if not unit.get("in_service", True) or not (holds or seed % 3 == 0):
            continue
        devices.append(_machine(draw, unit["key"], unit, base))
        if devices[-1]["kind"] != "GENCLS":
            devices += _controls(draw, unit["key"])
    return validate_case_document({**made, "name": f"whole {seed}", "devices": devices})
