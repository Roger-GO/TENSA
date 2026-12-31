"""What a case holds that a file format has no place for, one plain sentence for each part.

Every writer of a file asks here with the parts its format does hold, so that a loss is said in
the same words whatever the format and a part nobody thought of is named by all of them.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Collection, Iterable, Sequence
from typing import Any, Final

from tensa.engines.case_doc import (
    CaseDocument,
    GeneratorOp,
    GeneratorRecord,
    LineRecord,
    LoadRecord,
    TransformerRecord,
)
from tensa.engines.file_numbers import device_id
from tensa.engines.keys import named
from tensa.engines.language import kinds
from tensa.engines.roles import role_of_model
from tensa.engines.to_earth import TO_EARTH, has_more_than_charging

#: Parameters of ``more`` that say how one program numbers or draws an element, or that say
#: again what a field does.
BOOKKEEPING: Final = frozenset({"subidx", "trans", "xcoord", "ycoord"})
#: The base the values of a branch are on.
_BRANCH_BASE: Final = frozenset({"Sn", "Vn1", "Vn2", "fn"})
_MODEL_OF: Final = {
    "buses": "Bus",
    "lines": "Line",
    "transformers": "Line",
    "generators": "PV",
    "loads": "PQ",
    "shunts": "Shunt",
}


def _keys(records: Iterable[Any], has: Callable[[Any], bool]) -> list[str]:
    return [record.key for record in records if has(record)]


def _branches(document: CaseDocument) -> list[LineRecord | TransformerRecord]:
    return [*document.lines, *document.transformers]


def _op(unit: GeneratorRecord) -> GeneratorOp:
    return unit.op or GeneratorOp()


def _cost(unit: GeneratorRecord) -> Any:
    return _op(unit).cost


def _has_shares_of_zero(load: LoadRecord) -> bool:
    if load.zip is None:
        return False
    parts = ((load.p_mw, load.zip.p), (load.q_mvar, load.zip.q))
    return any(not power and any(shares[:2]) for power, shares in parts)


def _switches_on_or_off_at_a_cost(unit: GeneratorRecord) -> bool:
    cost = _cost(unit)
    return cost is not None and bool(cost.startup_usd or cost.shutdown_usd)


def starts_from_another_state(unit: GeneratorRecord) -> bool:
    """Whether a commitment starts the unit from what its schedule in the case does not say."""
    op = _op(unit)
    if op.initial_status is not None and (op.initial_status == "on") != unit.in_service:
        return True
    given = op.initial_p_mw
    return given is not None and unit.in_service and abs(given - (unit.p_mw or 0.0)) > 1e-6


#: Each part: its name, what the sentence calls it, and the keys of the elements that have it.
PARTS: Final[tuple[tuple[str, str, Callable[[CaseDocument], list[str]]], ...]] = (
    (
        "frequency",
        "the frequency of the case",
        lambda d: [] if d.freq_hz is None else [f"{d.freq_hz:g} Hz"],
    ),
    ("bus_names", "the names of buses", lambda d: _keys(d.buses, lambda r: bool(r.name))),
    ("line_names", "the names of lines", lambda d: _keys(d.lines, lambda r: bool(r.name))),
    (
        "transformer_names",
        "the names of transformers",
        lambda d: _keys(d.transformers, lambda r: bool(r.name)),
    ),
    (
        "device_names",
        "the names of generators, loads and shunts",
        lambda d: _keys((*d.generators, *d.loads, *d.shunts), lambda r: bool(r.name)),
    ),
    ("areas", "the areas of buses", lambda d: _keys(d.buses, lambda r: r.area is not None)),
    ("zones", "the zones of buses", lambda d: _keys(d.buses, lambda r: r.zone is not None)),
    ("owners", "the owner of buses", lambda d: _keys(d.buses, lambda r: r.owner is not None)),
    (
        "area_slack",
        "that buses are the interchange slack of their area",
        lambda d: _keys(d.buses, lambda r: bool(r.area_slack)),
    ),
    (
        "emergency_ratings",
        "the emergency ratings of branches (rates B and C)",
        lambda d: _keys(_branches(d), lambda r: bool(r.rate_b_mva or r.rate_c_mva)),
    ),
    (
        "angle_limits",
        "the limits of the angle across branches",
        lambda d: _keys(
            _branches(d), lambda r: r.angle_min_deg is not None or r.angle_max_deg is not None
        ),
    ),
    (
        "earth",
        "the conductance to earth, and the charging at one end alone, of branches",
        lambda d: _keys(_branches(d), has_more_than_charging),
    ),
    (
        "voltage_dependence",
        "how loads follow the voltage",
        lambda d: _keys(d.loads, lambda r: r.zip is not None and not r.zip.constant_power()),
    ),
    (
        "constant_power",
        "the statement that loads are constant power in a simulation too (read back, the case says "
        "nothing of it and they are a constant impedance there)",
        lambda d: _keys(d.loads, lambda r: r.zip is not None and r.zip.constant_power()),
    ),
    (
        "shares_of_zero",
        "how loads whose power is zero follow the voltage",
        lambda d: _keys(d.loads, _has_shares_of_zero),
    ),
    (
        "remote_buses",
        "that generators control the voltage of another bus than their own",
        lambda d: _keys(d.generators, lambda r: r.regulated_bus not in (None, r.bus)),
    ),
    (
        "machine_base",
        "the MVA bases of generators",
        lambda d: _keys(d.generators, lambda r: r.mbase_mva is not None),
    ),
    (
        "source_impedance",
        "the source impedances of generators",
        lambda d: _keys(d.generators, lambda r: r.x_source_pu is not None or bool(r.r_source_pu)),
    ),
    (
        "source_reactance",
        "the source reactances of generators (the subtransient ones are held)",
        lambda d: _keys(
            d.generators, lambda r: r.x_source_pu not in (None, r.x_subtransient_pu)
        ),
    ),
    (
        "subtransient",
        "the subtransient reactances of generators",
        lambda d: _keys(
            d.generators, lambda r: r.x_subtransient_pu not in (None, r.x_source_pu)
        ),
    ),
    (
        "rated_power_factor",
        "the rated power factors of generators",
        lambda d: _keys(d.generators, lambda r: r.rated_power_factor is not None),
    ),
    (
        "unit_angle",
        "the angle generators at a reference bus hold",
        lambda d: _keys(d.generators, lambda r: bool(r.angle_set_deg)),
    ),
    (
        "state_before",
        "the state and the output a unit commitment starts generators from",
        lambda d: _keys(d.generators, starts_from_another_state),
    ),
    ("costs", "the cost curves of generators", lambda d: _keys(d.generators, lambda r: _cost(r) is not None)),
    (
        "switching_costs",
        "what starting and stopping generators costs",
        lambda d: _keys(d.generators, _switches_on_or_off_at_a_cost),
    ),
    (
        "ramps",
        "how fast generators can change their power",
        lambda d: _keys(
            d.generators,
            lambda r: (
                _op(r).ramp_up_mw_per_min is not None or _op(r).ramp_down_mw_per_min is not None
            ),
        ),
    ),
    (
        "down_ramps",
        "how fast generators can lower their power, where that is not how fast they can raise it",
        lambda d: _keys(
            d.generators,
            lambda r: _op(r).ramp_down_mw_per_min not in (None, _op(r).ramp_up_mw_per_min),
        ),
    ),
    (
        "minimum_times",
        "the shortest times generators stay on or off",
        lambda d: _keys(
            d.generators, lambda r: _op(r).min_up_h is not None or _op(r).min_down_h is not None
        ),
    ),
)


def parameters_left_out(document: CaseDocument, holds: Collection[str] = ()) -> str:
    """The parameters of ``more`` a format leaves out, with how many elements have each."""
    counted: Counter[tuple[str, str]] = Counter()
    for bucket, model in _MODEL_OF.items():
        known = kinds()[model]["params"]
        for record in getattr(document, bucket):
            for name, value in record.more.items():
                if name in BOOKKEEPING or f"{bucket}.{name}" in holds or value is None:
                    continue
                if model == "Line" and name in _BRANCH_BASE.union(TO_EARTH):
                    continue
                if name in known and value == known[name]["default"]:
                    continue
                counted[bucket, name] += 1
    return ", ".join(f"{name} of {count} {bucket}" for (bucket, name), count in counted.items())


def models_of_units(document: CaseDocument) -> dict[str, str]:
    """The kind of each model of a unit of the case, by its key.

    The view an engine gets lists in ``dynamics`` those that take part in a run. The case itself
    has them all as devices, those out of service too, and its ``dynamics`` is empty.
    """
    found = {record.key: record.model for record in document.dynamics}
    for device in document.devices:
        if role_of_model(device.kind) != "other":
            found.setdefault(device.key, device.kind)
    return found


def dynamic_kinds(document: CaseDocument) -> Counter[str]:
    """How many models of each kind the units of the case have."""
    return Counter(models_of_units(document).values())


def other_kinds(document: CaseDocument) -> Counter[str]:
    """How many devices the case has that are no model of a unit, by kind."""
    of_units = {record.key for record in document.dynamics}
    return Counter(
        device.kind
        for device in document.devices
        if device.key not in of_units and role_of_model(device.kind) == "other"
    )


def left_out_of_statics(document: CaseDocument, form: str) -> list[str]:
    """What a file of the network alone lacks: the dynamic models, the events and the series."""
    found: list[str] = []
    if models := dynamic_kinds(document):
        listed = ", ".join(f"{model} ({count})" for model, count in models.items())
        found.append(f"{form} has no dynamic models; those of the case are not in the file: {listed}.")
    if document.events:
        found.append(f"{form} has no events; those of the case are not in the file: {len(document.events)}.")
    if document.series is not None:
        found.append(f"{form} has no time series; those of the case are not in the file.")
    return found


def left_out(
    document: CaseDocument, form: str, holds: Collection[str], but: Sequence[str] = ()
) -> list[str]:
    """One sentence for each part of ``document`` that a file of the format ``form`` lacks.

    ``holds`` names the parts of :data:`PARTS` the format has, ``devices.<kind>`` for a kind of
    device and ``<bucket>.<parameter>`` for a parameter of ``more``. ``but`` are keys that are in
    the file some other way.
    """
    found: list[str] = []
    for part, what, having in PARTS:
        if part in holds:
            continue
        keys = [key for key in having(document) if key not in but]
        if keys:
            found.append(f"{form} has no place for {what}: {named(keys)}.")
    if parameters := parameters_left_out(document, holds):
        found.append(f"{form} has no place for these values of the case: {parameters}.")
    devices = {
        kind: count
        for kind, count in other_kinds(document).items()
        if f"devices.{kind}" not in holds
    }
    if devices:
        listed = ", ".join(f"{kind} ({count})" for kind, count in devices.items())
        found.append(f"{form} has no place for these devices of the case: {listed}.")
    kept = [name for name in document.ext if f"ext.{name}" not in holds]
    if kept:
        found.append(
            f"What the case keeps from another program ({', '.join(kept)}) and TENSA has no field "
            "for is not in the file."
        )
    return found


def absent_as_zero(document: CaseDocument, *others: tuple[str, list[str]]) -> list[str]:
    """What the case does not give and a file that cannot leave it out has as 0, in a sentence.

    ``others`` is what one format has as 0 besides, each with its elements.
    """
    units = document.generators
    missing = (
        ("resistance of branches", [b.key for b in _branches(document) if b.r_pu is None]),
        ("active power of loads", [item.key for item in document.loads if item.p_mw is None]),
        ("reactive power of loads", [item.key for item in document.loads if item.q_mvar is None]),
        ("active power of generators", [unit.key for unit in units if unit.p_mw is None]),
        ("reactive power of generators", [unit.key for unit in units if unit.q_mvar is None]),
        ("active power of shunts", [item.key for item in document.shunts if item.g_mw is None]),
        ("reactive power of shunts", [item.key for item in document.shunts if item.b_mvar is None]),
        *others,
    )
    listed = "; ".join(f"{what} ({named(keys)})" for what, keys in missing if keys)
    return [f"The case does not give these values, which are 0 in the file: {listed}."] if listed else []


def as_programs_read_it(
    document: CaseDocument, base_mva: float, *, branches: Collection[str], raw: bool
) -> list[str]:
    """What ANDES and VeraGrid make of a RAW (``raw``) or MATPOWER file by themselves, where that
    is another system than the one written. TENSA has readers of its own.

    The readers of both make every unit hold the voltage of its bus. Those of ANDES take the
    impedances of the branch records (``branches``, their keys) on 100 MVA and, of a RAW file, a
    load that follows the voltage as constant power and every machine at 60 Hz, whatever the file
    says, and take no machine whose id is not a number (contract 15 in
    ``server/ANDES_VERSIONS.md``).
    """
    follows = {bus.number for bus in document.buses if bus.type == "pq"}
    fixed = [unit.key for unit in document.generators if unit.in_service and unit.bus in follows]
    varying = [
        load.key
        for load in document.loads
        if load.in_service and load.zip is not None and (load.zip.p[2] != 1.0 or load.zip.q[2] != 1.0)
    ]
    units = {unit.key: unit for unit in document.generators}
    on = {str(model.unit) for model in document.dynamics}
    on |= {str(device.refs.get("gen")) for device in document.devices if device.in_service}
    running = [unit for key, unit in units.items() if key in on]
    lettered = {u.key for u in running if not device_id(u.key, u.bus, u.id).strip().isdigit()}
    holds = [f"units that give a fixed reactive power hold a voltage ({named(fixed)})"] if fixed else []
    wrong = []
    if raw and lettered:
        wrong.append(f"it cannot open the .dyr, since the id of these is not a number ({named(sorted(lettered))})")
    if branches and base_mva != 100.0:
        wrong.append(f"the impedances of lines are taken on 100 MVA and not on {base_mva:g} MVA")
    wrong += holds
    if raw and varying:
        wrong.append(f"loads that follow the voltage are constant power ({named(varying)})")
    if raw and models_of_units(document) and document.freq_hz not in (None, 60.0):
        wrong.append(f"machines are taken at 60 Hz and not at {document.freq_hz:g} Hz")
    return [
        f"{program} reads another system from this file when it opens it without TENSA: "
        f"{'; '.join(what)}. For work in {program} alone, export {own}."
        for program, what, own in (
            ("ANDES", wrong, "the ANDES workbook"), ("VeraGrid", holds, "the VeraGrid grid")
        )
        if what
    ]


__all__ = [
    "absent_as_zero",
    "as_programs_read_it",
    "dynamic_kinds",
    "left_out",
    "left_out_of_statics",
    "models_of_units",
    "other_kinds",
    "parameters_left_out",
]
