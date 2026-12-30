"""Whole case documents of ANDES's and TENSA's own cases, for the tests of the Sienna builder."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from tests._exchange import exchange_of


def whole_document(wrapper: Any) -> dict[str, Any]:
    """The case a wrapper has open as a document with every device and its parameters.

    A device the key book has no key for (a bus frequency meter, say) is given one here.
    """
    from tensa.engines.andes.build import NETWORK_KINDS, device_records, with_the_rest
    from tensa.engines.andes.case_doc import build_case_document
    from tensa.engines.keys import engine_key

    document = build_case_document(wrapper)
    system = wrapper._build_system(wrapper._edit_log)
    book = wrapper.keys()
    keys: dict[tuple[str, Any], str] = {}
    for name, model in system.models.items():
        for idx in model.idx.v if model.n else ():
            keys[(name, idx)] = book.key_of(name, idx) or engine_key("andes", name, idx)
    handles = {key: place for place, key in keys.items() if place[0] in NETWORK_KINDS}
    devices, _ = device_records(system, keys)
    whole = document.model_copy(update={"devices": devices, "dynamics": []})
    whole = with_the_rest(whole, system, handles)
    return whole.model_dump(mode="json", by_alias=True)


def case_with_files(folder: Path, *files: Path) -> dict[str, Any]:
    """An exchange of a case with its whole document beside the ``.raw``, ``.dyr`` and ``.m``."""
    from tensa.core.wrapper import Wrapper

    (folder / "in").mkdir(parents=True, exist_ok=True)
    copies = [Path(shutil.copy(path, folder / "in" / path.name)) for path in files]
    wrapper = Wrapper(workspace=folder)
    wrapper.load_case(copies[0], copies[1:] or None)
    return exchange_of(wrapper, folder) | {"document": whole_document(wrapper)}


def awkward_document() -> dict[str, Any]:
    """A case in service of nothing but the hard parts: a 50 MVA base at 50 Hz, parallel
    circuits, a phase shifter, transformers rated off their buses, elements out of service, an
    isolated bus, names that are no numbers or twice the same, and values that are not given."""
    from tensa.engines.case_doc import validate_case_document

    def bus(number: int, kind: str, vn: float, **more: Any) -> dict[str, Any]:
        return {"key": f"bus:{number}", "number": number, "type": kind, "vn_kv": vn, **more}

    def branch(ends: tuple[int, int], ckt: str, **more: Any) -> dict[str, Any]:
        first, second = ends
        key = f"branch:{first}-{second}-{ckt}"
        return {"key": key, "from": first, "to": second, "ckt": ckt, **more}

    def machine(unit: str, bus_key: str, **params: Any) -> dict[str, Any]:
        refs = {"bus": bus_key, "gen": unit}
        return {"key": f"{unit}/machine", "kind": "GENROU", "refs": refs, "params": params}

    round_rotor = {
        "D": 0.0, "M": 9.0, "xl": 0.12, "xd": 1.6, "xq": 1.5, "xd1": 0.3, "xq1": 0.5,
        "xd2": 0.21, "xq2": 0.21, "Td10": 7.0, "Td20": 0.04, "Tq10": 0.6, "Tq20": 0.06,
        "S10": 0.05, "S12": 0.3,
    }  # fmt: skip
    cost = {"kind": "polynomial", "coefficients": [0.01, 18.0, 120.0], "startup_usd": 500.0}
    pieces = {"kind": "piecewise", "points": [[5.0, 200.0], [20.0, 480.0], [60.0, 1500.0]]}
    document = {
        "name": "awkward",
        "base_mva": 50.0,
        "freq_hz": 50.0,
        "buses": [
            bus(10, "ref", 132.0, name="North", v_pu=1.03, angle_deg=5.0, area=2, zone=7),
            bus(20, "pv", 11.0, name="Plant", v_pu=1.01, angle_deg=1.0, area=2, v_max_pu=1.1),
            bus(30, "pq", 132.0, name="Mill", v_pu=1.0, angle_deg=0.0, v_min_pu=0.9, v_max_pu=1.1),
            bus(40, "pq", 33.0, name="Mill", v_pu=1.0, angle_deg=0.0, owner="City"),
            bus(50, "pq", 33.0, v_pu=0.99, angle_deg=-1.0, more={"xcoord": 3.5}),
            bus(60, "isolated", 33.0, name="Old", in_service=False),
        ],
        "lines": [
            branch((10, 30), "1", r_pu=0.01, x_pu=0.08, b_pu=0.03, rate_a_mva=80.0, rate_b_mva=95.0),
            branch((10, 30), "2", r_pu=0.012, x_pu=0.09, b_pu=0.02, rate_a_mva=0.0),
            branch((30, 10), "A", x_pu=0.2, r_pu=0.02, angle_min_deg=-25.0, name="spare circuit"),
            branch((40, 50), "1", r_pu=0.03, x_pu=0.11, in_service=False),
            branch((50, 60), "1", r_pu=0.03, x_pu=0.11, b_pu=0.01),
        ],
        "transformers": [
            branch(
                (20, 30), "T1", r_pu=0.004, x_pu=0.12, b_pu=0.02, rate_mva=75.0, vn_from_kv=11.5,
                vn_to_kv=138.0, tap=1.02, shift_deg=0.0, rate_a_mva=75.0,
            ),
            branch((30, 40), "1", r_pu=0.005, x_pu=0.1, rate_mva=60.0, vn_from_kv=132.0,
                   vn_to_kv=33.0, tap=1.0, shift_deg=0.0),
            branch((30, 50), "PS", r_pu=0.003, x_pu=0.09, b_pu=0.01, rate_mva=40.0,
                   vn_from_kv=132.0, vn_to_kv=33.0, tap=0.98, shift_deg=-7.5, angle_max_deg=30.0),
            branch((40, 50), "2", r_pu=0.001, x_pu=0.05, tap=1.01, shift_deg=0.0),
        ],
        "generators": [
            {
                "key": "gen:10-G1", "bus": 10, "id": "G1", "name": "Grid", "p_mw": 20.0,
                "q_mvar": 5.0, "v_set_pu": 1.03, "angle_set_deg": 5.0, "q_min_mvar": -80.0,
                "q_max_mvar": 90.0, "mbase_mva": 120.0, "r_source_pu": 0.003, "x_source_pu": 0.21,
                "op": {"p_min_mw": 0.0, "p_max_mw": 100.0, "cost": cost, "ramp_up_mw_per_min": 5.0},
            },
            {
                "key": "gen:20-1", "bus": 20, "id": "1", "p_mw": 35.0, "v_set_pu": 1.02,
                "q_min_mvar": -30.0, "mbase_mva": 75.0, "r_source_pu": 0.002, "x_source_pu": 0.21,
                "op": {
                    "p_min_mw": 5.0, "p_max_mw": 60.0, "cost": pieces, "min_up_h": 4.0,
                    "initial_p_mw": 30.0, "initial_status": "on", "ramp_up_mw_per_min": 2.0,
                    "ramp_down_mw_per_min": 3.0,
                },
            },
            {"key": "gen:20-2", "bus": 20, "id": "2", "p_mw": 10.0, "in_service": False},
        ],
        "loads": [
            {
                "key": "load:40-1", "bus": 40, "id": "1", "p_mw": 30.0, "q_mvar": 8.0,
                "zip": {"p": [0.4, 0.1, 0.5], "q": [0.7, 0.0, 0.3]},
            },
            {"key": "load:50-1", "bus": 50, "id": "1", "p_mw": 12.0, "q_mvar": 0.0},
            {"key": "load:50-B", "bus": 50, "id": "B", "p_mw": 6.0, "q_mvar": 1.0, "name": "pump"},
            {"key": "load:30-1", "bus": 30, "id": "1", "p_mw": 9.0, "in_service": False},
        ],
        "shunts": [
            {"key": "shunt:40-1", "bus": 40, "id": "1", "g_mw": 0.2, "b_mvar": 6.0},
            {"key": "shunt:40-2", "bus": 40, "id": "2", "b_mvar": -3.0, "in_service": False},
        ],
        "devices": [
            machine("gen:10-G1", "bus:10", **round_rotor, ra=0.003, Sn=120.0, Vn=132.0),
            machine("gen:20-1", "bus:20", **{**round_rotor, "S10": 0.0, "S12": 1.0, "xq2": 0.23},
                    ra=0.0021, Sn=90.0, Vn=11.5),
            {
                "key": "gen:20-1/governor", "kind": "TGOV1", "refs": {"syn": "gen:20-1/machine"},
                "params": {"R": 0.05, "T1": 0.4, "VMAX": 1.1, "VMIN": 0.0, "T2": 2.0, "T3": 6.0, "Tn": 80.0},
            },
            {
                "key": "gen:20-1/exciter", "kind": "SEXS", "refs": {"syn": "gen:20-1/machine"},
                "params": {"TATB": 0.4, "TB": 5.0, "K": 20.0, "TE": 0.05, "EMIN": -4.0, "EMAX": 5.0},
            },
            {"key": "busfreq:10-1", "kind": "BusFreq", "refs": {"bus": "bus:10"}, "params": {"Tf": 0.02}},
        ],
        "series": {
            "start": "2026-03-01T00:00:00",
            "load": [
                {"applies_to": "*", "resolution_s": 3600.0, "factors": [0.7, 0.9, 1.0, 0.8]},
                {"applies_to": "load:50-1", "resolution_s": 3600.0, "factors": [1.0, 1.1, 0.5, 0.4]},
            ],
        },
        "ext": {"pandapower": {"network": {"note": "kept"}}},
    }  # fmt: skip
    return validate_case_document(document).model_dump(mode="json", by_alias=True)
