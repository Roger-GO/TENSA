"""The analyses each engine can run, and what a case needs for each one.

This is the table of section 5 of ``design/multiengine/analyses.md`` as data.
Readiness reads only the neutral case document, so it imports no engine and can
be answered by the server process without starting a worker.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field

from tensa.core.errors import ElementValidationError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.matrix_answer import KINDS, check_kind, kinds_of
from tensa.engines.routines import (
    AREA_OPTIONS,
    RATED_POWER_FACTOR,
    ROUTINES,
    STUDY_ENGINE_OPTIONS,
    ElementKind,
    Option,
    cost_pieces_option,
    kinds_text,
)
from tensa.engines.sienna.dyr_models import lacking_models
from tensa.engines.zero_sequence import has_reactance


@dataclass(frozen=True)
class Analysis:
    """One analysis routine, its engines and the case data it needs."""

    routine: str
    label: str
    engines: tuple[str, ...]
    needs: tuple[str, ...]
    comparable: bool
    group: str = ""
    description: str = ""
    options: tuple[Option, ...] = ()
    #: What a request can give it apart from its options: ``load_model``, ``disturbances``.
    takes: tuple[str, ...] = ()
    #: Where in an outcome's document the answer is.
    result: str = "tables.study: summary, tables and curves, by the names listed here."
    #: Whether it is a study of ``engines/routines.py``, which the op ``run_routine`` runs.
    study: bool = False
    #: What the analysis needs on the machine beside an engine's own package, by engine
    #: (``registry.routine_unavailable_reason`` checks it).
    requires: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Missing:
    """One unmet case requirement, with a sentence explaining how to meet it."""

    need: str
    detail: str


@dataclass(frozen=True)
class Readiness:
    """Whether one analysis can run on a case, and what it still lacks."""

    routine: str
    label: str
    ready: bool
    missing: tuple[Missing, ...]
    comparable: bool


_FLOW_RESULT = "tables.pflow: buses, branches, generators and loads, one row for each key."

_BUILT_IN: tuple[Analysis, ...] = (
    Analysis(
        "pflow",
        "Power flow",
        ("andes", "sienna", "pandapower", "veragrid"),
        ("network",),
        True,
        "Power flow",
        "The voltage of every bus and the flow of every branch.",
        (
            Option("enforce_q_limits", "Hold generators to their reactive limits", "flag", default=False),
            Option("tolerance", "Tolerance", "number", "pu", minimum=1e-12, maximum=1e-2,
                   help="Left out, the engine's own."),
            Option("max_iterations", "Most iterations", "integer", minimum=1, maximum=10000,
                   help="Left out, the engine's own."),
        ),
        result=_FLOW_RESULT,
    ),
    Analysis(
        "dcpf",
        "DC power flow",
        ("sienna", "pandapower", "veragrid"),
        ("network",),
        True,
        "Power flow",
        "Angles and active power alone, with every voltage at 1 per unit.",
        result=_FLOW_RESULT,
    ),
    Analysis(
        "eig",
        "Eigenvalues",
        ("andes", "sienna", "veragrid"),
        ("network", "dynamics"),
        True,
        "Dynamics",
        "The modes of the system around its power flow, with their damping.",
        takes=("load_model",),
        result="tables.eig: one row for each mode.",
    ),
    Analysis(
        "tds",
        "Time domain",
        ("andes", "sienna", "veragrid"),
        ("network", "dynamics"),
        True,
        "Dynamics",
        "How the machines and voltages move through a disturbance.",
        (
            Option("t_end", "End time", "number", "s", default=10.0, minimum=1e-3),
            Option("step", "Step", "number", "s", default=1 / 120, minimum=1e-6),
        ),
        takes=("load_model", "disturbances"),
        result="series: one for each quantity and element, with its times t and values y.",
    ),
    Analysis(
        "opf",
        "Optimal power flow",
        ("sienna", "pandapower", "veragrid"),
        ("network", "costs"),
        True,
        "Operation",
        "The cheapest output of the generators that the network allows.",
        (
            Option("network_model", "Network model", "choice", default="dc", choices=("dc", "ac")),
            Option("v_min_pu", "Lowest voltage where the case gives none", "number", "pu",
                   minimum=0.0, help="For an AC network. The case's own limits come first."),
            Option("v_max_pu", "Highest voltage where the case gives none", "number", "pu",
                   minimum=0.0, help="For an AC network. The case's own limits come first."),
        ),
        result="tables.opf: the cost, and generators, buses and branches, one row for each key.",
    ),
    Analysis(
        "short_circuit",
        "Short circuit",
        ("pandapower", "veragrid"),
        ("network", "machine-impedance"),
        True,
        "Faults",
        "The initial current of a three-phase fault at each bus.",
        (
            Option("buses", "Buses", "keys", elements=("bus",), help="Left out, every bus."),
            Option("r_fault_pu", "Fault resistance", "number", "pu", default=0.0, minimum=0.0),
            Option("x_fault_pu", "Fault reactance", "number", "pu", default=0.0, minimum=0.0),
        ),
        result="tables.short_circuit: the current and power at each bus.",
    ),
    Analysis(
        "matrices",
        "Network matrices",
        ("sienna", "pandapower", "veragrid"),
        ("network",),
        True,
        "Data",
        "How a transfer or an outage moves the flows, and the matrices the network is solved by.",
        (
            Option(
                "kind", "Matrix", "choice", default="ptdf", choices=tuple(KINDS),
                help=". ".join(f"{name}: {kind.text}" for name, kind in KINDS.items()) + ".",
            ),
        ),
        result="tables.matrix: its values, and the keys of its rows and columns.",
    ),
)

ANALYSES: tuple[Analysis, ...] = _BUILT_IN + tuple(
    Analysis(
        item.routine,
        item.label,
        item.engines,
        item.needs,
        item.comparable,
        item.group,
        item.description,
        item.options,
        study=True,
        requires=item.requires,
    )
    for item in ROUTINES
)

#: What only one engine can be asked, beside the options every engine of a routine takes.
def _models_sienna_lacks(document: CaseDocument) -> str:
    named = lacking_models(record.model for record in document.dynamics)
    return f"Sienna does not have {', '.join(named)}, which this case has." if named else ""


ENGINE_OPTIONS: dict[tuple[str, str], tuple[Option, ...]] = {
    (engine, "pflow"): (
        Option("method", "Solution method", "choice", default=methods[0], choices=methods),
    )
    for engine, methods in {
        "andes": ("newton", "dishonest_newton", "newton_krylov"),
        "sienna": (
            "newton",
            "trust_region",
            "levenberg_marquardt",
            "robust_homotopy",
            "gradient_descent",
        ),
        "pandapower": (
            "newton",
            "iwamoto",
            "backward_forward_sweep",
            "gauss_seidel",
            "fast_decoupled_bx",
            "fast_decoupled_xb",
        ),
        "veragrid": (
            "newton",
            "iwamoto",
            "levenberg_marquardt",
            "powell_dog_leg",
            "fast_decoupled",
            "gauss_seidel",
            "holomorphic_embedding",
            "linear_ac",
        ),
    }.items()
}

for _engine in ("pandapower", "veragrid"):
    ENGINE_OPTIONS[(_engine, "pflow")] += (
        Option(
            "distributed_slack",
            "Share the slack among the generators",
            "flag",
            default=False,
            help="Every generator in service covers a part of the losses, not the reference alone.",
        ),
    )
ENGINE_OPTIONS[("pandapower", "short_circuit")] = (RATED_POWER_FACTOR,)
ENGINE_OPTIONS[("pandapower", "matrices")] = (
    Option("outage", "Branch out of service", "key", elements=("line", "transformer"),
           help="For the otdf matrix, which needs it."),
)
ENGINE_OPTIONS[("veragrid", "opf")] = (
    Option("quadratic_costs", "Count the quadratic part of a cost", "flag", default=True,
           help="For a DC network. Off, only the linear part of each cost counts."),
    cost_pieces_option(100),
    Option("losses", "Approximate the losses", "flag", default=False, help="For a DC network."),
    Option("tolerance", "Tolerance", "number", "pu", minimum=1e-12, maximum=1e-2,
           help="For an AC network. Left out, the solver goes as near as it can "
                "to the least cost."),
    Option("max_iterations", "Most iterations", "integer", default=200, minimum=1, maximum=10000,
           help="For an AC network."),
)
ENGINE_OPTIONS.update(STUDY_ENGINE_OPTIONS)
ENGINE_OPTIONS.update(
    {
        ("sienna", routine): (
            Option(
                "leave_out_unsupported",
                "Leave out models Sienna lacks",
                "flag",
                default=False,
                help="Off, a case with a dynamic model Sienna does not have is refused by name.",
                case_help=_models_sienna_lacks,
            ),
        )
        for routine in ("eig", "tds")
    }
)

_BY_ROUTINE = {item.routine: item for item in ANALYSES}


#: The options every engine of an analysis takes, but not every choice of: the choices an
#: engine has, and the check that refuses another by name.
_CHOICES: dict[tuple[str, str], tuple[Callable[[str], tuple[str, ...]], Callable[..., str]]] = {
    ("matrices", "kind"): (kinds_of, check_kind),
}


def engine_choices(engine: str, routine: str) -> dict[str, tuple[str, ...]]:
    """What ``engine`` has of the choices of an option all engines share, by option.

    An option that is not there is one the engine has every choice of.
    """
    return {
        option: has(engine) for (name, option), (has, _) in _CHOICES.items() if name == routine
    }


def check_engine_choices(engine: str, routine: str, options: Mapping[str, object]) -> None:
    """Refuse, by name, a choice that ``engine`` does not have."""
    for (name, option), (_, check) in _CHOICES.items():
        if name == routine:
            check(options[option], engine)


def analysis(routine: str) -> Analysis:
    """The table row for ``routine``; an unknown routine raises ``KeyError``."""
    return _BY_ROUTINE[routine]


def elements_of(document: CaseDocument) -> dict[ElementKind, list[str]]:
    """The keys of the case by the kind of element, in the case's order."""
    return {
        "bus": [record.key for record in document.buses],
        "line": [record.key for record in document.lines],
        "transformer": [record.key for record in document.transformers],
        "generator": [record.key for record in document.generators],
        "load": [record.key for record in document.loads],
        "shunt": [record.key for record in document.shunts],
    }


def areas_of(document: CaseDocument) -> list[int]:
    """The area numbers of the case's buses, in order."""
    return sorted({bus.area for bus in document.buses if bus.area is not None})


#: What a key starts with, by the kind of element it names.
_PREFIX: dict[ElementKind, str] = {
    "bus": "bus", "line": "branch", "transformer": "branch", "generator": "gen", "load": "load",
    "shunt": "shunt",
}
_SHOWN_KEYS = 5


def check_key(
    where: str, key: str, elements: tuple[ElementKind, ...], held: Mapping[ElementKind, list[str]]
) -> None:
    """Refuse a key that names no element of the case, or one of another kind.

    The refusal names keys that would do, so that whoever sent it can send another.
    """
    kinds = elements or tuple(held)
    if any(key in held[kind] for kind in kinds):
        return
    other = next((kind for kind, keys in held.items() if key in keys), None)
    if other is not None:
        reason = f"is {kinds_text((other,))}, and it takes {kinds_text(kinds)}"
    else:
        meant = next((
            name for kind in kinds
            if (name := f"{_PREFIX[kind]}:{key}") in held[kind]
        ), None)
        reason = "is not in the case" + (f"; {meant} is" if meant is not None else "")
    can = [name for kind in kinds for name in held[kind]]
    if can:
        shown = ", ".join(can[:_SHOWN_KEYS])
        more = f" and {len(can) - _SHOWN_KEYS} more" if len(can) > _SHOWN_KEYS else ""
        choice = f"The case has {shown}{more}"
    else:
        choice = f"The case does not have {kinds_text(kinds)}"
    raise ElementValidationError(f"{where} names {key!r}, which {reason}. {choice}.")


def check_keys(
    options: tuple[Option, ...], values: Mapping[str, object], document: CaseDocument
) -> None:
    """Refuse, by name, a key among checked ``values`` that the case does not have."""
    held = elements_of(document)
    areas = areas_of(document)
    for option in options:
        value = values.get(option.name)
        if option.name in AREA_OPTIONS and value not in areas:
            raise ElementValidationError(
                f"{option.name} {value} is not an area of the case. Its areas are "
                f"{', '.join(str(area) for area in areas)}."
            )
        if option.kind == "key" and isinstance(value, str):
            check_key(option.name, value, option.elements, held)
        elif option.kind == "keys" and isinstance(value, list):
            for key in value:
                check_key(option.name, key, option.elements, held)
        elif option.kind == "rows" and isinstance(value, list):
            for place, row in enumerate(value, start=1):
                for column in option.columns:
                    key = row.get(column.name)
                    if column.kind == "key" and key is not None:
                        where = f"{column.name} in row {place} of {option.name}"
                        check_key(where, key, column.elements, held)


def _network_missing(document: CaseDocument) -> Missing | None:
    """The network requirement, including its in-service generator rule."""
    if not document.buses:
        return Missing("network", "The case has no bus. Add a bus to build its network.")
    if not (document.lines or document.transformers or document.generators):
        return Missing(
            "network",
            "The case has only a bare bus. Add a branch or a generator, and put a generator in service.",
        )
    if not any(generator.in_service for generator in document.generators):
        return Missing(
            "network",
            "The case has no generator in service. Add a generator or put one in service.",
        )
    return None


def _reference_missing(document: CaseDocument) -> Missing | None:
    """No engine solves a network that nothing holds the angle and the balance of."""
    running = {unit.bus for unit in document.generators if unit.in_service}
    references = [bus for bus in document.buses if bus.type == "ref"]
    if any(bus.in_service and bus.number in running for bus in references):
        return None
    if not references:
        detail = "The case has no reference bus. Add a slack generator."
    else:
        named = ", ".join(bus.key for bus in references[:5])
        detail = (
            f"No reference bus has a generator in service ({named}). Put one in service or add "
            "a slack generator."
        )
    return Missing("network", detail)


#: The analyses that read the case and solve nothing, so they need no reference bus.
_WITHOUT_REFERENCE = frozenset({"matrices", "topology", "diagnostic", "inputs_analysis"})


def _dynamics_missing(document: CaseDocument) -> Missing | None:
    """A machine or plant record must belong to a generator in service."""
    units = {generator.key for generator in document.generators if generator.in_service}
    if any(record.unit in units and record.role in ("machine", "plant") for record in document.dynamics):
        return None
    return Missing(
        "dynamics",
        "The case has no dynamic models. Open it with its .dyr file, or add a machine to a generator.",
    )


def _costs_missing(document: CaseDocument) -> Missing | None:
    """Every generator in service needs a cost curve and active-power limits."""
    incomplete = [
        generator.key
        for generator in document.generators
        if generator.in_service
        and (
            generator.op is None
            or generator.op.cost is None
            or generator.op.p_min_mw is None
            or generator.op.p_max_mw is None
        )
    ]
    if not incomplete:
        return None
    names = ", ".join(incomplete[:5])
    if len(incomplete) > 5:
        names += f" and {len(incomplete) - 5} more"
    return Missing(
        "costs",
        f"These generators have no cost or no limits on their active power: {names}. Give "
        "each a cost (cost_c1, in $/MWh) and pmin and pmax, or open a MATPOWER .m file that has them.",
    )


def _impedance_missing(document: CaseDocument) -> Missing | None:
    """At least one generator in service needs a subtransient reactance."""
    if any(
        generator.in_service and has_reactance(generator)
        for generator in document.generators
    ):
        return None
    return Missing(
        "machine-impedance",
        "No generator in service has a subtransient reactance, which this analysis needs. "
        "Open the case with its .dyr file, or add a machine to a generator.",
    )


def _ratings_missing(document: CaseDocument) -> Missing | None:
    """A limit study needs the rating of at least one branch in service."""
    if any(line.in_service and line.rate_a_mva for line in document.lines) or any(
        transformer.in_service and transformer.rate_a_mva
        for transformer in document.transformers
    ):
        return None
    return Missing(
        "ratings",
        "No branch in service has a rating, so there is no limit to study. Give the "
        "branches their rating (rate_a).",
    )


def _areas_missing(document: CaseDocument) -> Missing | None:
    """A transfer is between areas, so the buses have to be in two of them."""
    if len({bus.area for bus in document.buses if bus.area is not None}) > 1:
        return None
    return Missing(
        "areas",
        "All buses are in one area, and a transfer is between two. Give the buses their areas.",
    )


_CHECKS = {
    "network": _network_missing,
    "dynamics": _dynamics_missing,
    "costs": _costs_missing,
    "machine-impedance": _impedance_missing,
    "ratings": _ratings_missing,
    "areas": _areas_missing,
}


def needs_met(document: CaseDocument) -> list[str]:
    """What of the needs of the analyses a case has, in one order for every case."""
    return [need for need, missing in _CHECKS.items() if missing(document) is None]


def ready_with(holds: Collection[str]) -> list[str]:
    """The labels of the analyses a case with these needs met is ready for."""
    return [item.label for item in ANALYSES if set(item.needs) <= set(holds)] if holds else []


def readiness(document: CaseDocument) -> list[Readiness]:
    """The readiness of every analysis, in the table's order.

    Each unmet need is reported separately. A ready analysis always has an
    empty ``missing`` tuple.
    """
    answer: list[Readiness] = []
    for item in ANALYSES:
        missing = tuple(
            problem
            for need in item.needs
            if (problem := _CHECKS[need](document)) is not None
        )
        if not missing and item.routine not in _WITHOUT_REFERENCE:
            unheld = _reference_missing(document)
            missing = () if unheld is None else (unheld,)
        answer.append(
            Readiness(
                routine=item.routine,
                label=item.label,
                ready=not missing,
                missing=missing,
                comparable=item.comparable,
            )
        )
    return answer
