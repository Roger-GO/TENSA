"""Small cases for the studies of the pandapower engine that PowerModels solves."""

from __future__ import annotations

from typing import Any

from tensa.engines.pandapower.runtime import pandapower_runtime
from tensa.engines.routines import run_routine


def bus(number: int, kind: str = "pq", **more: Any) -> dict[str, Any]:
    return {"key": f"bus:{number}", "number": number, "vn_kv": 110.0, "type": kind, **more}


def line(one: int, other: int, rating: float | None = None, ckt: str = "1", **more: Any) -> dict[str, Any]:
    return {
        "key": f"branch:{one}-{other}-{ckt}", "from": one, "to": other, "ckt": ckt,
        "r_pu": 0.0, "x_pu": 0.1, "b_pu": 0.0, "rate_a_mva": rating, **more,
    }


def unit(
    number: int, p_max: float, price: float | None = None, name: str = "1", **more: Any
) -> dict[str, Any]:
    op: dict[str, Any] = {"p_min_mw": 0.0, "p_max_mw": p_max}
    if price is not None:
        op["cost"] = {"kind": "polynomial", "coefficients": [price, 0.0]}
    return {
        "key": f"gen:{number}-{name}", "bus": number, "id": name, "p_mw": 0.0, "q_mvar": 0.0,
        "v_set_pu": 1.0, "q_min_mvar": -300.0, "q_max_mvar": 300.0, "op": op, **more,
    }


def load(number: int, p_mw: float, q_mvar: float = 0.0, name: str = "1", **more: Any) -> dict[str, Any]:
    return {"key": f"load:{number}-{name}", "bus": number, "id": name, "p_mw": p_mw, "q_mvar": q_mvar, **more}


def case(
    buses: list[dict[str, Any]],
    lines: list[dict[str, Any]],
    generators: list[dict[str, Any]],
    loads: list[dict[str, Any]],
    **more: Any,
) -> dict[str, Any]:
    return {
        "tensa_case": 1, "name": "small", "base_mva": 100.0, "freq_hz": 60.0,
        "buses": buses, "lines": lines, "generators": generators, "loads": loads, **more,
    }


def open_case(document: dict[str, Any]) -> Any:
    runtime = pandapower_runtime()
    state = runtime.make_state(None, "test", None)
    runtime.dispatch(state, "load_exchange", {"document": document}, None, None, None)
    return state


def study(state: Any, routine: str, **options: Any) -> dict[str, Any]:
    return run_routine("pandapower", state, {"routine": routine, "options": options})


def table(answer: dict[str, Any], name: str, by: str = "key") -> dict[Any, dict[str, Any]]:
    return {row[by]: row for row in answer["tables"][name]}


def braess() -> dict[str, Any]:
    """A triangle whose direct line holds the cheap unit back (see the switching test)."""
    return case(
        [bus(1, "ref"), bus(2, "pv"), bus(3)],
        [line(1, 2, 100.0), line(2, 3, 100.0), line(1, 3, 50.0)],
        [unit(1, 200.0, 10.0), unit(2, 200.0, 50.0)],
        [load(3, 100.0)],
    )


def two_units(rating: float | None = 50.0, second_max: float = 100.0, **line_more: Any) -> dict[str, Any]:
    """Unit 1 (10 $/MWh) over one line, unit 2 (20 $/MWh) beside a load of 100 MW."""
    return case(
        [bus(1, "ref"), bus(2, "pv")],
        [line(1, 2, rating, **line_more)],
        [unit(1, 200.0, 10.0), unit(2, second_max, 20.0)],
        [load(2, 100.0)],
    )
