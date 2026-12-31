"""Turn the power flow a Sienna session solves in Julia into the ``PflowResult`` every engine
answers, and read the rows of a JSON answer of Julia.

Nothing here starts Julia: every function takes plain mappings (the parsed JSON) and the book
of the names the elements have in the System.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping
from typing import Any

from tensa.core.wrapper.results import (
    GeneratorOutput,
    LineFlow,
    LoadConsumption,
    PflowResult,
    PflowSummary,
)
from tensa.engines.keys import KeyBook

Row = dict[str, Any]


def _rows(document: Mapping[str, Any], name: str) -> list[Row]:
    """The list of rows under ``name``, or ``[]``."""
    value = document.get(name)
    if not isinstance(value, list):
        return []
    return [dict(row) for row in value if isinstance(row, Mapping)]


def _float(value: Any, default: float = 0.0) -> float:
    """``value`` as a float, ``default`` when it is missing or not numeric."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _float_or_none(value: Any) -> float | None:
    """``value`` as a float, ``None`` when the JSON carries null.

    A DC power flow computes no reactive power, so its reactive fields are
    JSON null; an AC power flow always carries a number.
    """
    if value is None:
        return None
    return _float(value)


def _int(value: Any) -> int:
    """``value`` as an int (a float or numeric text is truncated)."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    return int(float(_text(value)))


def _text(value: Any) -> str:
    """``value`` as stripped text (``""`` for ``None``)."""
    if value is None:
        return ""
    return str(value).strip()


def _key(book: KeyBook, kind: str, idx: Any) -> str | None:
    """The entry's key from the book (``None`` where the book has none)."""
    return book.key_of(kind, idx)


def pflow_result(
    pflow: Mapping[str, Any],
    topology: Mapping[str, Any],
    book: KeyBook,
    ratings: Mapping[str, float] | None = None,
    holding: Collection[str] | None = None,
) -> PflowResult:
    """The ``PflowResult`` of the Sienna ``pflow`` JSON.

    A run that did not converge has every map empty, ``summary`` ``None`` and
    ``keys`` ``{}``. The maps are keyed as the ANDES result keys them: a bus
    by its number, a branch, generator or load by its name (its idx), with
    ``keys`` going from that idx to the element's key. A bus that is off has no
    voltage and is not among them.

    With ``ratings`` given, a branch's ``rate_a`` is the rating of the case for its key,
    ``None`` when that is 0, and ``loading_pct`` is computed from it, as the
    ANDES result has them; a branch whose key is not in ``ratings`` keeps the
    JSON's ``rate_mva``. With ``ratings`` ``None`` the JSON's value is used.

    ``holding`` has the keys of the units that hold the voltage of their bus. The totals of the
    reference are of those: another unit on its bus gives what it is set to.
    """
    # PowerFlows reports neither an iteration count nor a final mismatch, so
    # both are 0 here; no number is made up for them.
    converged = bool(pflow.get("converged", False))
    if not converged:
        return PflowResult(
            converged=False,
            iterations=0,
            mismatch=0.0,
            bus_voltages={},
            bus_angles={},
            line_flows={},
            generator_outputs={},
            load_consumption={},
            settings=None,
            summary=None,
            keys={},
        )

    bus_voltages: dict[int | str, float] = {}
    bus_angles: dict[int | str, float] = {}
    bus_keys: dict[str, str] = {}
    off = {_int(row["number"]) for row in _rows(topology, "buses") if row.get("available") is False}
    for row in _rows(pflow, "buses"):
        number = _int(row["number"])
        if number in off:
            continue
        bus_voltages[number] = _float(row.get("v_pu"))
        bus_angles[number] = _float(row.get("angle_rad"))
        key = book.key_of("Bus", number)
        if key is not None:
            bus_keys[str(number)] = key

    rate_of: dict[str, float | None] = {}
    for row in _rows(topology, "branches"):
        name = _text(row.get("name"))
        key = book.key_of("Line", name)
        if ratings is not None and key is not None and key in ratings:
            value = ratings[key]
        else:
            rate = row.get("rate_mva")
            value = _float(rate) if rate is not None else 0.0
        rate_of[name] = value if value != 0.0 else None

    line_flows: dict[str, LineFlow] = {}
    line_keys: dict[str, str] = {}
    for row in _rows(pflow, "branches"):
        name = _text(row.get("name"))
        p_from = _float(row.get("p_from_mw"))
        q_from = _float_or_none(row.get("q_from_mvar"))
        p_to = _float(row.get("p_to_mw"))
        q_to = _float_or_none(row.get("q_to_mvar"))
        rate_a = rate_of.get(name)
        loading = None
        if rate_a is not None:
            # A null q (a DC power flow) counts as 0 in the apparent power:
            # the loading is then the active power over the rating, which is
            # the honest DC loading.
            loading = (
                100.0
                * max(
                    math.hypot(p_from, q_from or 0.0),
                    math.hypot(p_to, q_to or 0.0),
                )
                / rate_a
            )
        line_flows[name] = LineFlow(
            p=p_from,
            q=q_from,
            from_idx=_int(row["from"]),
            to_idx=_int(row["to"]),
            p_to=p_to,
            q_to=q_to,
            loss=p_from + p_to,
            rate_a=rate_a,
            loading_pct=loading,
        )
        key = book.key_of("Line", name)
        if key is not None:
            line_keys[name] = key

    topo_generators: dict[str, Row] = {
        _text(row.get("name")): row for row in _rows(topology, "generators")
    }
    generator_outputs: dict[str, GeneratorOutput] = {}
    generator_keys: dict[str, str] = {}
    for row in _rows(pflow, "generators"):
        name = _text(row.get("name"))
        bus = _int(row["bus"])
        topo_row = topo_generators.get(name, {})
        available = bool(topo_row.get("available", True))
        generator_outputs[name] = GeneratorOutput(
            p=_float(row.get("p_mw")),
            q=_float_or_none(row.get("q_mvar")),
            v=bus_voltages.get(bus, 0.0),
            bus=bus,
            q_min=_float(topo_row.get("q_min_mvar")) if available else None,
            q_max=_float(topo_row.get("q_max_mvar")) if available else None,
        )
        kind = _text(topo_row.get("kind")) or "PV"
        key = book.key_of(kind, name)
        if key is not None:
            generator_keys[name] = key

    load_consumption: dict[str, LoadConsumption] = {}
    load_keys: dict[str, str] = {}
    for row in _rows(pflow, "loads"):
        name = _text(row.get("name"))
        bus = _int(row["bus"])
        load_consumption[name] = LoadConsumption(
            p=_float(row.get("p_mw")),
            q=_float_or_none(row.get("q_mvar")),
            bus=bus,
        )
        key = book.key_of("PQ", name)
        if key is not None:
            load_keys[name] = key

    generation_p = sum(output.p for output in generator_outputs.values())
    load_p = sum(load.p for load in load_consumption.values())
    # A DC power flow names its method in the answer; it computes no reactive
    # power, so its reactive totals are null, never zero. The active totals
    # are computed as for an AC result.
    is_dc = pflow.get("method") in ("dc", "ptdf-dc")
    shunt_p = 0.0
    shunt_q_value = 0.0
    for row in _rows(topology, "shunts"):
        if not row.get("available", True):
            continue
        v = bus_voltages.get(_int(row["bus"]))
        if v is None:
            continue
        shunt_p += _float(row.get("g_mw")) * v * v
        shunt_q_value -= _float(row.get("b_mvar")) * v * v
    loss_p = sum(flow.p + flow.p_to for flow in line_flows.values())
    slack_names = [
        name
        for name, row in topo_generators.items()
        if _text(row.get("kind")) == "Slack"
        and (holding is None or generator_keys.get(name) in holding)
    ]
    slack_p: float | None = None
    if slack_names:
        slack_p = sum(generator_outputs[name].p for name in slack_names if name in generator_outputs)
    if is_dc:
        generation_q: float | None = None
        load_q: float | None = None
        shunt_q: float | None = None
        loss_q: float | None = None
        slack_q: float | None = None
    else:
        generation_q = sum(
            output.q for output in generator_outputs.values() if output.q is not None
        )
        load_q = sum(
            load.q for load in load_consumption.values() if load.q is not None
        )
        shunt_q = shunt_q_value
        loss_q = sum(
            flow.q + flow.q_to
            for flow in line_flows.values()
            if flow.q is not None and flow.q_to is not None
        )
        slack_q = None
        if slack_names:
            slack_qs = [
                generator_outputs[name].q for name in slack_names if name in generator_outputs
            ]
            slack_q = sum(q for q in slack_qs if q is not None)

    summary = PflowSummary(
        generation_p=generation_p,
        generation_q=generation_q,
        load_p=load_p,
        load_q=load_q,
        shunt_p=shunt_p,
        shunt_q=shunt_q,
        loss_p=loss_p,
        loss_q=loss_q,
        slack_p=slack_p,
        slack_q=slack_q,
    )

    return PflowResult(
        converged=True,
        iterations=0,
        mismatch=0.0,
        bus_voltages=bus_voltages,
        bus_angles=bus_angles,
        line_flows=line_flows,
        generator_outputs=generator_outputs,
        load_consumption=load_consumption,
        settings=None,
        summary=summary,
        keys={
            "bus": bus_keys,
            "line": line_keys,
            "generator": generator_keys,
            "load": load_keys,
        },
    )
