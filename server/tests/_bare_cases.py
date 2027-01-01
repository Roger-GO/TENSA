"""A small system that says nothing an analysis could do without, for the tests of the needs.

It is a network and no more: four buses with names that are not numbers, two circuits side by
side, a line and a generator out of service, a transformer to a lower voltage and a system base
that is not 100 MVA. It has no cost, no limit, no rating, no area and no machine, so what a test
wants to be missing is missing, and what it does not is given with :func:`with_values`.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from tensa.engines.case_doc import (
    BusRecord,
    CaseDocument,
    CaseSource,
    CostCurveRecord,
    DeviceRecord,
    GeneratorOp,
    GeneratorRecord,
    LineRecord,
    LoadRecord,
    TransformerRecord,
)

BASE_MVA = 50.0


def _line(from_bus: int, to_bus: int, ckt: str, r: float, x: float, **more: Any) -> LineRecord:
    return LineRecord.model_validate(
        {
            "key": f"branch:{from_bus}-{to_bus}-{ckt}", "from": from_bus, "to": to_bus, "ckt": ckt,
            "r_pu": r, "x_pu": x, "b_pu": 0.01, **more,
        }
    )  # fmt: skip


def bare_case() -> CaseDocument:
    """The system. Its power flow has a solution, and nothing beyond it can be worked out."""
    return CaseDocument(
        name="bare",
        base_mva=BASE_MVA,
        freq_hz=50.0,
        source=CaseSource(files=["bare.xlsx"], format="xlsx"),
        buses=[
            BusRecord(key="bus:1", number=1, name="North", vn_kv=110.0, type="ref", v_pu=1.02, angle_deg=0.0),
            BusRecord(key="bus:2", number=2, name="Harbour", vn_kv=110.0, type="pv", v_pu=1.01),
            BusRecord(key="bus:3", number=3, name="Mill", vn_kv=110.0, type="pq"),
            BusRecord(key="bus:4", number=4, name="Town", vn_kv=20.0, type="pq"),
        ],
        lines=[
            _line(1, 2, "1", 0.01, 0.06),
            _line(1, 2, "2", 0.012, 0.07),
            _line(1, 3, "1", 0.02, 0.09),
            _line(2, 3, "1", 0.015, 0.08),
            _line(2, 3, "2", 0.015, 0.08, in_service=False),
        ],
        transformers=[
            TransformerRecord.model_validate(
                {
                    "key": "branch:3-4-1", "from": 3, "to": 4, "ckt": "1", "r_pu": 0.005, "x_pu": 0.1,
                    "rate_mva": 40.0, "vn_from_kv": 110.0, "vn_to_kv": 20.0, "tap": 1.0,
                }
            )
        ],
        generators=[
            GeneratorRecord(key="gen:1-1", bus=1, id="1", p_mw=20.0, v_set_pu=1.02, mbase_mva=80.0),
            GeneratorRecord(key="gen:2-1", bus=2, id="1", p_mw=25.0, v_set_pu=1.01, mbase_mva=60.0),
            GeneratorRecord(
                key="gen:2-2", bus=2, id="2", p_mw=0.0, v_set_pu=1.01, mbase_mva=30.0, in_service=False
            ),
        ],
        loads=[
            LoadRecord(key="load:3-1", bus=3, id="1", p_mw=30.0, q_mvar=8.0),
            LoadRecord(key="load:4-1", bus=4, id="1", p_mw=12.0, q_mvar=4.0),
        ],
    )  # fmt: skip


def with_values(document: CaseDocument, values: Mapping[str, Mapping[str, Any]]) -> CaseDocument:
    """``document`` with fields of its records set, by key, ``None`` to take one away."""
    lists: dict[str, Any] = {}
    known: set[str] = set()
    for name in ("buses", "lines", "transformers", "generators", "loads"):
        records = getattr(document, name)
        known |= {record.key for record in records}
        lists[name] = [
            record.model_copy(update=dict(values[record.key])) if record.key in values else record
            for record in records
        ]
    assert set(values) <= known, "a test names an element the system does not have"
    return document.model_copy(update=lists)


def _op(low: float, high: float, cost: float) -> GeneratorOp:
    return GeneratorOp(
        p_min_mw=low, p_max_mw=high, ramp_up_mw_per_min=2.0, ramp_down_mw_per_min=2.0, min_up_h=1.0,
        min_down_h=1.0,
        cost=CostCurveRecord(kind="polynomial", coefficients=[cost, 0.0], startup_usd=50.0, shutdown_usd=0.0),
    )  # fmt: skip


def whole_case(*, machines: bool = False) -> CaseDocument:
    """The same system with all that the analyses ask for, so that a test takes away one thing.

    With ``machines`` the reactances are those of classical machines, and without them they are
    the generators' own.
    """
    document = with_values(
        bare_case(),
        {
            "bus:1": {"v_min_pu": 0.93, "v_max_pu": 1.07, "area": 1},
            "bus:2": {"v_min_pu": 0.93, "v_max_pu": 1.07, "area": 2},
            "bus:3": {"v_min_pu": 0.92, "v_max_pu": 1.07, "area": 2},
            "bus:4": {"v_min_pu": 0.92, "v_max_pu": 1.07, "area": 2},
            "branch:1-2-1": {"rate_a_mva": 60.0},
            "branch:1-2-2": {"rate_a_mva": 60.0},
            "branch:1-3-1": {"rate_a_mva": 45.0},
            "branch:2-3-1": {"rate_a_mva": 45.0},
            "branch:3-4-1": {"rate_a_mva": 40.0},
            "gen:1-1": {"op": _op(5.0, 70.0, 22.0), "x_subtransient_pu": 0.22, "q_min_mvar": -30.0,
                        "q_max_mvar": 40.0},
            "gen:2-1": {"op": _op(5.0, 50.0, 31.0), "x_subtransient_pu": 0.19, "q_min_mvar": -20.0,
                        "q_max_mvar": 30.0},
            "gen:2-2": {"op": _op(0.0, 25.0, 40.0), "x_subtransient_pu": 0.2, "q_min_mvar": -9.0,
                        "q_max_mvar": 12.0},
        },
    )  # fmt: skip
    if not machines:
        return document
    return document.model_copy(
        update={
            "devices": [
                DeviceRecord(
                    key=f"{unit.key}/machine", kind="GENCLS", refs={"gen": unit.key, "bus": f"bus:{unit.bus}"},
                    params={"Sn": unit.mbase_mva, "Vn": 110.0, "M": inertia, "D": 1.0, "xd1": x},
                    in_service=unit.in_service,
                )
                for unit, inertia, x in zip(document.generators, (7.0, 5.5, 5.0), (0.28, 0.25, 0.3), strict=True)
            ]
        }
    )  # fmt: skip


def without_machine(document: CaseDocument, *units: str) -> CaseDocument:
    """``document`` with the machines of ``units`` taken out, and their reactances with them."""
    kept = [device for device in document.devices if device.refs.get("gen") not in units]
    return with_values(
        document.model_copy(update={"devices": kept}), {unit: {"x_subtransient_pu": None} for unit in units}
    )


def without_cost(document: CaseDocument, *units: str) -> CaseDocument:
    """``document`` with no cost of ``units``."""
    return with_values(
        document,
        {
            unit.key: {"op": unit.op.model_copy(update={"cost": None})}
            for unit in document.generators
            if unit.key in units and unit.op is not None
        },
    )


def with_operation_of(document: CaseDocument, unit: str, **changes: Any) -> CaseDocument:
    """``document`` with fields of the operation of one generator set, ``None`` to take one away."""
    op = next(one.op for one in document.generators if one.key == unit)
    assert op is not None
    return with_values(document, {unit: {"op": op.model_copy(update=changes)}})
