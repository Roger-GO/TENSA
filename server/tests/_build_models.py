"""A small system built element by element, and on it any model ANDES has.

``build(wrapper, model)`` adds a device of ``model`` with what the schema calls
required and nothing else, after adding what its references name: an exciter gets
its machine, a pitch control the wind turbine under it.
"""

from __future__ import annotations

from typing import Any

from tensa.core.wrapper import Wrapper
from tensa.core.wrapper.params import _PARAMS_BY_MODEL

#: Three buses on 100 MVA, a slack at 1, a generator at 2, a load at 3.
BASE: list[tuple[str, dict[str, Any]]] = [
    ("Bus", {"idx": 1, "name": "Bus 1", "Vn": 110, "area": 1}),
    ("Bus", {"idx": 2, "name": "Bus 2", "Vn": 110, "area": 1}),
    ("Bus", {"idx": 3, "name": "Bus 3", "Vn": 110, "area": 1}),
    ("Line", {"idx": "L12", "name": "L12", "bus1": 1, "bus2": 2, "r": 0.01, "x": 0.1, "b": 0.02}),
    ("Line", {"idx": "L23", "name": "L23", "bus1": 2, "bus2": 3, "r": 0.01, "x": 0.1, "b": 0.02}),
    ("Line", {"idx": "L13", "name": "L13", "bus1": 1, "bus2": 3, "r": 0.01, "x": 0.1, "b": 0.02}),
    ("Slack", {"idx": "G1", "name": "G1", "bus": 1, "Sn": 100, "Vn": 110, "v0": 1.02, "a0": 0}),
    ("PV", {"idx": "G2", "name": "G2", "bus": 2, "Sn": 100, "Vn": 110, "p0": 0.4, "v0": 1.02}),
    ("PQ", {"idx": "D3", "name": "D3", "bus": 3, "Vn": 110, "p0": 0.7, "q0": 0.2}),
]

#: The model that stands for a group where a reference may name any of it.
STANDS_FOR = {
    "SynGen": "GENROU",
    "Exciter": "SEXS",
    "RenGen": "REGCA1",
    "RenExciter": "REECA1",
    "RenPlant": "REPCA1",
    "RenGovernor": "WTDTA1",
    "RenAerodynamics": "WTARA1",
    "RenPitch": "WTPTA1",
    "DG": "PVD1",
    "PLL": "PLL1",
    "FreqMeasurement": "BusFreq",
}

#: Values for the required numbers ANDES has no default for, and for those that decide
#: whether a device means anything. The flags are 0 unless listed.
VALUES: dict[tuple[str, str], Any] = {
    ("Bus", "Vn"): 110,
    ("Line", "bus2"): 3,
    ("Line", "x"): 0.1,
    ("Jumper", "bus2"): 4,
    ("GENROU", "H"): 4.0,
    ("GENCLS", "M"): 8.0,
    ("ZIP", "kpp"): 100,
    ("ZIP", "kqp"): 100,
    ("Slack", "bus"): 3,
    ("Slack", "v0"): 1.0,
    ("PV", "bus"): 3,
    ("PV", "v0"): 1.0,
    ("ESD1", "pmx"): 1.0,
    ("ESD1", "En"): 100.0,
    ("ESD1", "Sn"): 100.0,
    ("WTTQA1", "Tn"): 100.0,
    # It holds the DC voltage, which a converter alone on its nodes has to.
    ("VSCShunt", "control"): 2,
    ("PLBVFU1", "filename"): "playback.xlsx",
    ("Fortescue", "busa"): 4,
    ("Fortescue", "busb"): 5,
    ("Fortescue", "busc"): 6,
    ("ST2CUT", "MODE"): 1,
    ("TimeSeries", "path"): "profile.xlsx",
    ("TimeSeries", "sheet"): "Sheet1",
    ("TimeSeries", "fields"): "p,q",
    ("TimeSeries", "model"): "PQ",
    ("TimeSeries", "dev"): "D3",
    ("TimeSeries", "dests"): "Ppf,Qpf",
    ("IEEEST", "MODE"): 1,
}

#: Models that stand on a bus of their own, so that the network stays whole.
EXTRA_BUSES = {"Jumper": [4], "Fortescue": [4, 5, 6]}


def base_system(wrapper: Wrapper) -> None:
    wrapper.create_blank()
    for model, params in BASE:
        wrapper.add_element(model, dict(params))


def required_params(wrapper: Wrapper, model: str, idx: str) -> dict[str, Any]:
    """What an add of ``model`` needs, with the devices its references name added first."""
    params: dict[str, Any] = {"idx": idx, "name": idx}
    for meta in _PARAMS_BY_MODEL[model]:
        if not meta.required or meta.name in params:
            continue
        given = VALUES.get((model, meta.name))
        if given is not None:
            params[meta.name] = given
        elif meta.refers_to in ("ACNode", "Bus"):
            params[meta.name] = 2
        elif meta.refers_to == "StaticGen":
            params[meta.name] = "G2"
        elif meta.refers_to is not None:
            params[meta.name] = _referred(wrapper, model, meta.name, meta.refers_to)
        elif meta.kind == "number":
            params[meta.name] = 0 if meta.default is None else meta.default
        else:
            raise AssertionError(f"no value for {model}.{meta.name}")
    return params


def _referred(wrapper: Wrapper, model: str, name: str, target: str) -> str:
    if target == "StaticLoad":
        return "D3"
    if name == "sg":
        # The machine a converter follows is not the one it stands in for.
        wrapper.add_element(
            "GENCLS", {"idx": "sg", "name": "sg", "bus": 1, "gen": "G1", "Sn": 100, "Vn": 110, "M": 8}
        )
        return "sg"
    stands = STANDS_FOR.get(target, target)
    # Two nodes for a branch between two, one of anything else.
    idx = f"{stands}_{name[-1]}" if stands == "Node" else f"{stands}_x"
    topology = wrapper.topology_snapshot()
    held = {(e.kind, str(e.idx)) for e in (*topology.generators, *topology.controllers, *topology.others)}
    if (stands, idx) not in held:
        params = required_params(wrapper, stands, idx)
        if idx == "Node_2":
            # Two DC nodes at the same voltage leave a converter between them dividing by 0.
            params["v0"] = 0
        wrapper.add_element(stands, params)
    return idx


def build(wrapper: Wrapper, model: str, idx: str = "new") -> dict[str, Any]:
    """Add a device of ``model`` to a system that ``base_system`` made; what was sent."""
    for bus in EXTRA_BUSES.get(model, []):
        wrapper.add_element("Bus", {"idx": bus, "name": f"Bus {bus}", "Vn": 110, "area": 1})
    params = required_params(wrapper, model, idx)
    if model == "VSCShunt":
        wrapper.add_element("Ground", {"idx": "gnd", "name": "gnd", "node": params["node2"]})
    wrapper.add_element(model, dict(params))
    return params
