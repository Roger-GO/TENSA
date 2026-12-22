"""The analyses each engine can run, and what a case needs for each one.

This is the table of section 5 of ``design/multiengine/analyses.md`` as data.
Readiness reads only the neutral case document, so it imports no engine and can
be answered by the server process without starting a worker.
"""

from __future__ import annotations

from dataclasses import dataclass

from tensa.engines.case_doc import CaseDocument


@dataclass(frozen=True)
class Analysis:
    """One analysis routine, its engines and the case data it needs."""

    routine: str
    label: str
    engines: tuple[str, ...]
    needs: tuple[str, ...]
    comparable: bool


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


ANALYSES: tuple[Analysis, ...] = (
    Analysis(
        "pflow",
        "Power flow",
        ("andes", "sienna", "pandapower", "veragrid"),
        ("network",),
        True,
    ),
    Analysis(
        "dcpf",
        "DC power flow",
        ("sienna", "pandapower", "veragrid"),
        ("network",),
        True,
    ),
    Analysis(
        "eig",
        "Eigenvalues",
        ("andes", "sienna", "veragrid"),
        ("network", "dynamics"),
        True,
    ),
    Analysis(
        "tds",
        "Time domain",
        ("andes", "sienna", "veragrid"),
        ("network", "dynamics"),
        True,
    ),
    Analysis(
        "opf",
        "Optimal power flow",
        ("sienna", "pandapower", "veragrid"),
        ("network", "costs"),
        True,
    ),
    Analysis(
        "short_circuit",
        "Short circuit",
        ("pandapower", "veragrid"),
        ("network", "machine-impedance"),
        True,
    ),
    Analysis(
        "matrices",
        "Network matrices",
        ("sienna", "pandapower", "veragrid"),
        ("network",),
        True,
    ),
    Analysis("cpf", "Continuation power flow", ("andes",), ("network",), False),
    Analysis("se", "State estimation", ("andes",), ("network",), False),
    Analysis("uc", "Unit commitment", ("sienna",), ("network", "costs"), False),
    Analysis("sim", "Two-stage day", ("sienna",), ("network", "costs"), False),
)

_BY_ROUTINE = {item.routine: item for item in ANALYSES}


def analysis(routine: str) -> Analysis:
    """The table row for ``routine``; an unknown routine raises ``KeyError``."""
    return _BY_ROUTINE[routine]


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
    names = ", ".join(incomplete)
    return Missing(
        "costs",
        f"These generators have no cost curve or no power limits: {names}. Open the case "
        "from a MATPOWER .m file that has both.",
    )


def _impedance_missing(document: CaseDocument) -> Missing | None:
    """At least one generator in service needs a subtransient reactance."""
    if any(
        generator.in_service and generator.x_subtransient_pu is not None
        for generator in document.generators
    ):
        return None
    return Missing(
        "machine-impedance",
        "No generator in service has a machine reactance to work out a fault current from. "
        "Open the case with its .dyr file, or add a machine to a generator.",
    )


def readiness(document: CaseDocument) -> list[Readiness]:
    """The readiness of every analysis, in the table's order.

    Each unmet need is reported separately. A ready analysis always has an
    empty ``missing`` tuple.
    """
    checks = {
        "network": _network_missing,
        "dynamics": _dynamics_missing,
        "costs": _costs_missing,
        "machine-impedance": _impedance_missing,
    }
    answer: list[Readiness] = []
    for item in ANALYSES:
        missing = tuple(
            problem
            for need in item.needs
            if (problem := checks[need](document)) is not None
        )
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
