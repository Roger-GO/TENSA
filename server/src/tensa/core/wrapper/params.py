"""The models and parameters a client may add, edit or see, and the dynamic
models the topology snapshot lists apart."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Literal

from tensa.core.andes_models import ANDES_MODELS, models_of
from tensa.core.unit_data import UNIT_PARAMS
from tensa.engines.language import kinds, unit_text

# The buckets of a topology and the models each holds, so that every device of a case is
# listed in one. A model goes by its ANDES group: what hangs on a generating unit is a
# controller, which the diagram draws with its unit, and what has no place on the diagram
# is in ``others`` (motors, meters, the DC network, areas).
_GENERATOR_MODEL_NAMES: tuple[str, ...] = ("PV", "Slack", "GENROU", "GENCLS")
# The dynamic loads take over a static load (``pq``) and stand beside it.
_LOAD_MODEL_NAMES: tuple[str, ...] = (*models_of("StaticLoad"), *models_of("DynLoad"))
_SHUNT_MODEL_NAMES: tuple[str, ...] = models_of("StaticShunt")

# Unit-8 dynamic-model class names surfaced as a separate ``controllers``
# bucket on the topology snapshot (Unit 8.1). Order is the canonical
# rendering order: exciters → governors → PSS → renewable-interface.
# Each name must match the ANDES System attribute name 1:1
# (``ss.IEEEX1``, ``ss.IEEEG1``, etc.). Models with no instances on a given
# case are simply absent from the bucket — ``_collect_models`` skips empty
# / missing model attrs.
_FIRST_CONTROLLERS: tuple[str, ...] = (
    "IEEEX1",
    "ESDC2A",
    "SEXS",
    "IEEEG1",
    "TGOV1",
    # TGOV1N is TGOV1 with the reference and the auxiliary signal summed after
    # the droop; the IEEE 39 case a first workspace is seeded with has one on
    # each of its machines.
    "TGOV1N",
    "IEEEST",
    "REGCA1",
    # Unit 15 (v3.1): the R15 dynamic-model expansion — nine more
    # controller classes researchers attach to machines / renewable
    # plants. Exciters first (EXST1, ESST1A), then governors (GAST,
    # HYGOV, IEESGO), then the dual-input PSS (ST2CUT), then the
    # renewable interface stack (REGCP1 grid-following converter,
    # REECA1 electrical control, REPCA1 plant control).
    #
    # NOTE ON NAMES: the v3.1 plan named this set using PSS/E
    # identifiers (``ST6BU``, ``PSS2A``). ANDES 2.0.0 ships no model
    # class under those names — ``_PARAMS_BY_MODEL`` / this tuple key
    # on the ANDES System attribute name 1:1, so guessed names would
    # silently never match a loaded device. The two PSS/E-only names
    # are mapped to their nearest ANDES-native equivalents in the same
    # device family: ST6BU (a static ST-family exciter) → ``ESST1A``;
    # PSS2A (a dual-input stabilizer) → ``ST2CUT`` (the only ANDES PSS
    # besides the already-whitelisted ``IEEEST``). All param metadata
    # below is introspected from the real ANDES model classes.
    "EXST1",
    "ESST1A",
    # Exciters the example cases use: EXDC2 (Kundur's four), ESST3A (four each on
    # IEEE 14 and WECC 179). A model the topology does not list is a machine
    # control that its Governors and Exciters tabs and its badges leave out.
    "EXDC2",
    "ESST3A",
    # TG2, the type 2 governor of Milano's book, which the four machines of the PJM
    # 5-bus case have.
    "TG2",
    "GAST",
    "HYGOV",
    "IEESGO",
    "ST2CUT",
    "REGCP1",
    "REECA1",
    "REPCA1",
    # Drive train, aerodynamics, pitch and torque control of a type-3 wind turbine, which the
    # IEEE 14-bus wind example case has on top of its converter stack.
    "WTDTA1",
    "WTARA1",
    "WTPTA1",
    "WTTQA1",
    # ESD1, ANDES's distributed energy storage: a converter with a state of
    # charge that takes over a static generator on its bus, as REGCA1 does.
    # ``tensa.core.esd1`` holds what an add or an edit of one is checked for.
    "ESD1",
    # Unit 14: PMU instances (PhasorMeasurement group) appear in the
    # controllers bucket so the SLD/topology view can surface their
    # placement alongside exciters/governors. PMU has ``flags.tds=True``
    # only — it contributes nothing to PFlow but tracks bus voltage
    # phasor (am, vm) state during TDS for post-run CSV export.
    "PMU",
    # Unit 15: TimeSeries profiles (DataSeries group) ship in the same
    # bucket so the topology view can surface scheduled profile drivers
    # alongside other auxiliary devices. ``flags.tds=True`` only — the
    # model has no PFlow contribution.
    "TimeSeries",
)

# ANDES's groups of models that hang on a generating unit: on its machine, on its exciter,
# on its converter, or in place of its static generator.
_UNIT_GROUPS: tuple[str, ...] = (
    "Exciter",
    "TurbineGov",
    "PSS",
    "VoltComp",
    "DynShaft",
    "RenGen",
    "RenExciter",
    "RenPlant",
    "RenGovernor",
    "RenAerodynamics",
    "RenPitch",
    "RenTorque",
    "DG",
    "DGProtection",
)
# ``PLBVFU1`` is in ANDES's group of machines and is none: it plays back a voltage and a
# frequency behind an impedance, and has no inertia, no reactances and no controllers.
_CONTROLLER_MODEL_NAMES: tuple[str, ...] = (
    *_FIRST_CONTROLLERS,
    *(name for name in models_of(*_UNIT_GROUPS) if name not in _FIRST_CONTROLLERS),
    "PLBVFU1",
)

_OTHER_MODEL_NAMES: tuple[str, ...] = tuple(
    name
    for name in ANDES_MODELS
    if name
    not in {
        "Bus",
        "Line",
        *_GENERATOR_MODEL_NAMES,
        *_LOAD_MODEL_NAMES,
        *_SHUNT_MODEL_NAMES,
        *_CONTROLLER_MODEL_NAMES,
    }
)


# Per-model ConstService sources that ANDES accepts as an ``Alter`` ``src`` but
# which are NOT NumParams (so ``alterable_params``' NumParam scan misses them).
# A PQ load's time-domain power lives in ``Ppf``/``Qpf``; altering ``p0``/``q0``
# only changes power flow and is a silent no-op in TDS — so a "load increase"
# disturbance MUST target these services to move the simulation. Conservative
# whitelist; extend per model as needed.
_ALTERABLE_SERVICES: dict[str, tuple[str, ...]] = {
    "PQ": ("Ppf", "Qpf"),
    # A battery's power in a run is its set-point ``pref0`` (taken from the
    # static generator at the start) plus the external signal ``Pext0``, both
    # per unit of the system base. Altering either steps what it delivers; its
    # NumParams only move the limits on that.
    "ESD1": ("pref0", "Pext0"),
}


# Per-model parameter metadata. Drives three things:
#
# 1. The Inspector Properties tab read-back (legacy path; idx + name are
#    handled separately in ``_collect_models`` and skipped during extract).
# 2. The Add / Edit form schema published to the web client at
#    ``GET /api/topology/schema`` — consumed by Unit 6's polymorphic form
#    generator. ``kind``, ``required``, and ``unit`` flow through to form
#    rendering (input type, required asterisk, inline unit suffix).
# 3. The whitelist check in ``add_element`` / ``edit_element`` — any param
#    key absent from this table for a given model is rejected with 422
#    ``ElementValidationError`` BEFORE any ANDES call.
#
# Required vs. optional reflects ANDES's own contract: parameters without
# a sensible default (e.g., the bus a generator attaches to) are required.
# Defaulted params (limits, area / zone, etc.) are optional.
#
# Trafo (2W) note: ANDES 2.0 has no separate ``Trafo`` model class —
# transformers live in the ``Line`` model with non-default ``tap`` (and
# optionally ``phi``). The Add panel's "Transformer 2W" form maps to
# ``model='Line'`` with ``tap`` required; downstream ``_topology_snapshot``
# splits them by ``tap``, ``phi``, ANDES's ``trans`` flag and the rated voltages of
# the two ends (``trans``, ``Vn1`` and ``Vn2`` are read from the System, not listed here).
ParamKind = Literal["string", "number", "bus_idx", "gen_idx", "syn_idx", "bool"]


@dataclass(frozen=True)
class ParamMeta:
    """One parameter row in ``_PARAMS_BY_MODEL`` — name + form metadata."""

    name: str
    kind: ParamKind
    required: bool = False
    unit: str | None = None
    #: What to call it, for a parameter that is TENSA's and so has no name to look up.
    label: str | None = None
    #: ``operation`` for what a unit costs and how it may move: a device can have none of it.
    group: Literal["operation"] | None = None
    #: What ANDES says of it, and the value it takes when it is left out.
    info: str | None = None
    default: float | str | None = None
    #: The group or the model of ANDES whose devices a reference can name.
    refers_to: str | None = None
    #: Not among the ones a form or a table shows first.
    more: bool = False


# What a unit costs and how it may move. ANDES has none of these: TENSA keeps them beside
# the System (``tensa.core.unit_data``).
_UNIT_TEXTS = {
    "cost_c1": ("Energy cost", "$/MWh"),
    "cost_c2": ("Quadratic cost", "$/MW²h"),
    "cost_c0": ("Running cost", "$/h"),
    "cost_startup": ("Start-up cost", "$"),
    "cost_shutdown": ("Shut-down cost", "$"),
    "ramp_up": ("Ramp-up rate", "MW/min"),
    "ramp_down": ("Ramp-down rate", "MW/min"),
    "min_up": ("Minimum up time", "h"),
    "min_down": ("Minimum down time", "h"),
}
assert set(_UNIT_TEXTS) == set(UNIT_PARAMS)
_UNIT_PARAMS = tuple(
    ParamMeta(name, "number", unit=unit, label=label, group="operation")
    for name, (label, unit) in _UNIT_TEXTS.items()
)


# The parameters of the common models that are shown first, in the order they are shown.
# ``_with_andes`` adds what is not here from ANDES's own definitions, for these models
# and for every other, and the unit of each from the catalogue. A unit is written here only
# for a parameter that is TENSA's own.
_SHOWN_FIRST: dict[str, tuple[ParamMeta, ...]] = {
    "Bus": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("Vn", "number", required=True),
        ParamMeta("vmax", "number"),
        ParamMeta("vmin", "number"),
        ParamMeta("area", "number"),
        ParamMeta("zone", "number"),
    ),
    "Line": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("bus1", "bus_idx", required=True),
        ParamMeta("bus2", "bus_idx", required=True),
        ParamMeta("r", "number", required=True),
        ParamMeta("x", "number", required=True),
        ParamMeta("b", "number"),
        ParamMeta("g", "number"),
        ParamMeta("tap", "number"),
        ParamMeta("phi", "number"),
        # Long-term flow limit. The power flow does not use it: it is the
        # rating a line's loading is read against (0 means the case sets none).
        ParamMeta("rate_a", "number"),
        # Connection status (1 = in service, 0 = out of service). Editable so
        # contingency studies can outage a branch through the API / inspector
        # and re-run PF, instead of faking an open line with huge impedance.
        ParamMeta("u", "number"),
    ),
    "PV": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("bus", "bus_idx", required=True),
        ParamMeta("Sn", "number", required=True),
        ParamMeta("Vn", "number", required=True),
        ParamMeta("p0", "number", required=True),
        ParamMeta("v0", "number", required=True),
        ParamMeta("pmax", "number"),
        ParamMeta("pmin", "number"),
        ParamMeta("qmax", "number"),
        ParamMeta("qmin", "number"),
        *_UNIT_PARAMS,
    ),
    "Slack": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("bus", "bus_idx", required=True),
        ParamMeta("Sn", "number", required=True),
        ParamMeta("Vn", "number", required=True),
        ParamMeta("p0", "number"),
        ParamMeta("v0", "number", required=True),
        ParamMeta("a0", "number"),
        ParamMeta("pmax", "number"),
        ParamMeta("pmin", "number"),
        ParamMeta("qmax", "number"),
        ParamMeta("qmin", "number"),
        *_UNIT_PARAMS,
    ),
    "GENROU": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("bus", "bus_idx", required=True),
        # ``gen`` links the dynamic machine to its static generator (PV/Slack);
        # ANDES marks it mandatory. Without it the form produced a malformed
        # GENROU (rejected by ANDES + corrupting xlsx save).
        ParamMeta("gen", "gen_idx", required=True),
        ParamMeta("Sn", "number", required=True),
        ParamMeta("Vn", "number", required=True),
        ParamMeta("H", "number", required=True, unit="s, machine base"),
        ParamMeta("D", "number"),
        ParamMeta("M", "number"),
        ParamMeta("ra", "number"),
        ParamMeta("xl", "number"),
        ParamMeta("xd", "number"),
        ParamMeta("xq", "number"),
        ParamMeta("xd1", "number"),
        ParamMeta("xq1", "number"),
        # Subtransient reactances + open-circuit time constants (full
        # standard GENROU parameter set; names verified against ANDES
        # ``System().GENROU.params``). Optional — ANDES carries defaults —
        # but ``add_element`` validates the merged reactance ordering
        # (xd > xd1 > xd2 > xl and xq > xq1 > xq2 > xl) so a textbook
        # transient set doesn't silently conflict with subtransient
        # defaults and destabilise the TDS.
        ParamMeta("xd2", "number"),
        ParamMeta("xq2", "number"),
        ParamMeta("Td10", "number"),
        ParamMeta("Td20", "number"),
        ParamMeta("Tq10", "number"),
        ParamMeta("Tq20", "number"),
    ),
    "GENCLS": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("bus", "bus_idx", required=True),
        # See GENROU above — ``gen`` is the mandatory static-generator link.
        ParamMeta("gen", "gen_idx", required=True),
        ParamMeta("Sn", "number", required=True),
        ParamMeta("Vn", "number", required=True),
        # Asked for as ``H`` like the GENROU's. ANDES holds ``M`` (= 2H), which
        # ``in_model_terms`` writes. Required, so the machine gets a real inertia
        # instead of a default.
        ParamMeta("H", "number", required=True, unit="s, machine base"),
        ParamMeta("D", "number"),
        ParamMeta("M", "number"),
        ParamMeta("ra", "number"),
        ParamMeta("xl", "number"),
        ParamMeta("xd1", "number"),
    ),
    "PQ": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("bus", "bus_idx", required=True),
        ParamMeta("Vn", "number", required=True),
        ParamMeta("p0", "number", required=True),
        ParamMeta("q0", "number", required=True),
    ),
    # ANDES's ZIP is a dynamic load, not a load on a bus of its own: when a
    # time-domain run starts it takes over the static load ``pq`` names and
    # splits that load's active and its reactive power into shares of constant
    # power, current and impedance, in percent (each three add up to 100). The
    # bus and the powers are the static load's.
    "ZIP": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("pq", "string", required=True),
        ParamMeta("kpp", "number", required=True),
        ParamMeta("kpi", "number", required=True),
        ParamMeta("kpz", "number", required=True),
        ParamMeta("kqp", "number", required=True),
        ParamMeta("kqi", "number", required=True),
        ParamMeta("kqz", "number", required=True),
        ParamMeta("u", "number"),
    ),
    "Shunt": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("bus", "bus_idx", required=True),
        ParamMeta("Vn", "number", required=True),
        ParamMeta("g", "number"),
        ParamMeta("b", "number"),
    ),
    # ----- Dynamic models (Unit 8) -----
    # These extend the topology-edit surface to the 7 highest-priority dynamic
    # device classes researchers attach to synchronous machines: two type-1
    # exciters (IEEEX1, ESDC2A), the simplified SEXS exciter, two governors
    # (IEEEG1 multi-stage steam, TGOV1 single-lag), the IEEEST PSS, and the
    # REGCA1 grid-following converter for renewables. Each entry mirrors the
    # NumParam declarations on the corresponding ANDES model class (excluding
    # ExtParam, which is sourced from a referenced model and not editable).
    #
    # IdxParam refs to non-Bus models (syn → SynGen, syn2 → SynGen optional,
    # avr → Exciter, gen → StaticGen, busr → Bus optional remote, busf →
    # BusFreq optional) carry kind="string" because the substrate has no
    # picker for these device classes today; the form falls back to a plain
    # text input. The mandatory `bus` ref on REGCA1 reuses kind="bus_idx" so
    # the existing Bus picker drives it.
    "IEEEX1": (
        # idx + name from ModelData; syn from ExcBaseData (excbase.py:23,
        # mandatory=True). NumParams from EXDC2Data (exdc2.py:16-93).
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("syn", "syn_idx", required=True),
        ParamMeta("TR", "number"),
        ParamMeta("TA", "number"),
        ParamMeta("TC", "number"),
        ParamMeta("TB", "number"),
        ParamMeta("TE", "number"),
        ParamMeta("TF1", "number"),
        ParamMeta("KF1", "number"),
        ParamMeta("KA", "number"),
        ParamMeta("KE", "number"),
        ParamMeta("VRMAX", "number"),
        ParamMeta("VRMIN", "number"),
        ParamMeta("E1", "number"),
        ParamMeta("SE1", "number"),
        ParamMeta("E2", "number"),
        ParamMeta("SE2", "number"),
    ),
    "ESDC2A": (
        # idx + name from ModelData; syn from ExcBaseData (excbase.py:23).
        # NumParams from ESDC2AData (esdc2a.py:14-92). `Switch` is a numeric
        # mode flag that PSS/E doesn't implement but ANDES exposes.
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("syn", "syn_idx", required=True),
        ParamMeta("TR", "number"),
        ParamMeta("KA", "number"),
        ParamMeta("TA", "number"),
        ParamMeta("TB", "number"),
        ParamMeta("TC", "number"),
        ParamMeta("VRMAX", "number"),
        ParamMeta("VRMIN", "number"),
        ParamMeta("KE", "number"),
        ParamMeta("TE", "number"),
        ParamMeta("KF", "number"),
        ParamMeta("TF1", "number"),
        ParamMeta("Switch", "number"),
        ParamMeta("E1", "number"),
        ParamMeta("SE1", "number"),
        ParamMeta("E2", "number"),
        ParamMeta("SE2", "number"),
    ),
    "SEXS": (
        # idx + name from ModelData; syn from ExcBaseData (excbase.py:23).
        # NumParams from SEXSData (sexs.py:13-43).
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("syn", "syn_idx", required=True),
        ParamMeta("TATB", "number"),
        ParamMeta("TB", "number"),
        ParamMeta("K", "number"),
        ParamMeta("TE", "number"),
        ParamMeta("EMIN", "number"),
        ParamMeta("EMAX", "number"),
    ),
    "IEEEG1": (
        # idx + name from ModelData; syn (mandatory) + Tn + wref0 from
        # TGBaseData (tgbase.py:17-32). syn2 (optional) plus the K, T*, U*,
        # PMAX/PMIN, K1-K8 NumParams from IEEEG1Data (ieeeg1.py:16-104).
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("syn", "syn_idx", required=True),
        ParamMeta("syn2", "string"),
        ParamMeta("Tn", "number"),
        ParamMeta("wref0", "number"),
        ParamMeta("K", "number"),
        ParamMeta("T1", "number"),
        ParamMeta("T2", "number"),
        ParamMeta("T3", "number"),
        ParamMeta("UO", "number"),
        ParamMeta("UC", "number"),
        ParamMeta("PMAX", "number"),
        ParamMeta("PMIN", "number"),
        ParamMeta("T4", "number"),
        ParamMeta("K1", "number"),
        ParamMeta("K2", "number"),
        ParamMeta("T5", "number"),
        ParamMeta("K3", "number"),
        ParamMeta("K4", "number"),
        ParamMeta("T6", "number"),
        ParamMeta("K5", "number"),
        ParamMeta("K6", "number"),
        ParamMeta("T7", "number"),
        ParamMeta("K7", "number"),
        ParamMeta("K8", "number"),
    ),
    "TGOV1": (
        # idx + name from ModelData; syn + Tn + wref0 from TGBaseData
        # (tgbase.py:17-32). NumParams from TGOV1Data (tgov1.py:10-42).
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("syn", "syn_idx", required=True),
        ParamMeta("Tn", "number"),
        ParamMeta("wref0", "number"),
        ParamMeta("R", "number"),
        ParamMeta("VMAX", "number"),
        ParamMeta("VMIN", "number"),
        ParamMeta("T1", "number"),
        ParamMeta("T2", "number"),
        ParamMeta("T3", "number"),
        ParamMeta("Dt", "number"),
    ),
    "TGOV1N": (
        # Same inputs as TGOV1 (TGOV1Data, tgov1.py:10-42); TGOV1NModel only
        # sums pref and paux after the droop (tgov1.py:103-113).
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("syn", "syn_idx", required=True),
        ParamMeta("Tn", "number"),
        ParamMeta("wref0", "number"),
        ParamMeta("R", "number"),
        ParamMeta("VMAX", "number"),
        ParamMeta("VMIN", "number"),
        ParamMeta("T1", "number"),
        ParamMeta("T2", "number"),
        ParamMeta("T3", "number"),
        ParamMeta("Dt", "number"),
    ),
    "IEEEST": (
        # idx + name from ModelData; avr (mandatory) from PSSBaseData
        # (pssbase.py:19-20). MODE (mandatory), busr/busf (optional refs),
        # and A1-A6, T1-T6, KS, LSMAX/LSMIN, VCU/VCL from IEEESTData
        # (ieeest.py:15-41).
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("avr", "string", required=True),
        ParamMeta("MODE", "number", required=True),
        ParamMeta("busr", "string"),
        ParamMeta("busf", "string"),
        ParamMeta("A1", "number"),
        ParamMeta("A2", "number"),
        ParamMeta("A3", "number"),
        ParamMeta("A4", "number"),
        ParamMeta("A5", "number"),
        ParamMeta("A6", "number"),
        ParamMeta("T1", "number"),
        ParamMeta("T2", "number"),
        ParamMeta("T3", "number"),
        ParamMeta("T4", "number"),
        ParamMeta("T5", "number"),
        ParamMeta("T6", "number"),
        ParamMeta("KS", "number"),
        ParamMeta("LSMAX", "number"),
        ParamMeta("LSMIN", "number"),
        ParamMeta("VCU", "number"),
        ParamMeta("VCL", "number"),
    ),
    "REGCA1": (
        # idx + name from ModelData; bus (mandatory ACNode → Bus) and gen
        # (mandatory StaticGen) from REGCA1Data (regca1.py:22-31). NumParams
        # Sn, Tg, Rrpwr, Brkpt, Zerox, Lvplsw, Lvpl1, Volim, Lvpnt0/1,
        # Iolim, Tfltr, Khv, Iqrmax/min, Accel, gammap, gammaq from
        # REGCA1Data (regca1.py:32-108).
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("bus", "bus_idx", required=True),
        ParamMeta("gen", "string", required=True),
        ParamMeta("Sn", "number"),
        ParamMeta("Tg", "number"),
        ParamMeta("Rrpwr", "number"),
        ParamMeta("Brkpt", "number"),
        ParamMeta("Zerox", "number"),
        ParamMeta("Lvplsw", "number"),
        ParamMeta("Lvpl1", "number"),
        ParamMeta("Volim", "number"),
        ParamMeta("Lvpnt1", "number"),
        ParamMeta("Lvpnt0", "number"),
        ParamMeta("Iolim", "number"),
        ParamMeta("Tfltr", "number"),
        ParamMeta("Khv", "number"),
        ParamMeta("Iqrmax", "number"),
        ParamMeta("Iqrmin", "number"),
        ParamMeta("Accel", "number"),
        ParamMeta("gammap", "number"),
        ParamMeta("gammaq", "number"),
    ),
    # Unit 15 (v3.1): R15 dynamic-model whitelist expansion. Param names,
    # kinds and units are introspected from the real ANDES 2.0 model classes
    # (see _gen_params provenance). PSS/E names ST6BU / PSS2A have NO ANDES
    # class, so they map to the nearest ANDES-native siblings ESST1A / ST2CUT.
    # Selection mirrors the existing controller entries: idx + name + reference
    # IdxParams + NumParams; the ``u`` flag and ExtParams are excluded.
    "EXST1": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("syn", "syn_idx", required=True),
        ParamMeta("TR", "number"),
        ParamMeta("VIMAX", "number"),
        ParamMeta("VIMIN", "number"),
        ParamMeta("TC", "number"),
        ParamMeta("TB", "number"),
        ParamMeta("KA", "number"),
        ParamMeta("TA", "number"),
        ParamMeta("VRMAX", "number"),
        ParamMeta("VRMIN", "number"),
        ParamMeta("KC", "number"),
        ParamMeta("KF", "number"),
        ParamMeta("TF", "number"),
    ),
    "ESST1A": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("syn", "syn_idx", required=True),
        ParamMeta("TR", "number"),
        ParamMeta("VIMAX", "number"),
        ParamMeta("VIMIN", "number"),
        ParamMeta("TB", "number"),
        ParamMeta("TC", "number"),
        ParamMeta("TB1", "number"),
        ParamMeta("TC1", "number"),
        ParamMeta("VAMAX", "number"),
        ParamMeta("VAMIN", "number"),
        ParamMeta("KA", "number"),
        ParamMeta("TA", "number"),
        ParamMeta("ILR", "number"),
        ParamMeta("KLR", "number"),
        ParamMeta("VRMAX", "number"),
        ParamMeta("VRMIN", "number"),
        ParamMeta("KF", "number"),
        ParamMeta("TF", "number"),
        ParamMeta("KC", "number"),
        ParamMeta("UELc", "number"),
        ParamMeta("VOSc", "number"),
    ),
    "EXDC2": (
        # The IEEE type DC2 exciter that IEEEX1 is derived from by its limiter
        # bounds: the same inputs (EXDC2Data, exdc2.py:13-93), listed so a case
        # that names it (Kundur) shows its exciters.
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("syn", "syn_idx", required=True),
        ParamMeta("TR", "number"),
        ParamMeta("TA", "number"),
        ParamMeta("TC", "number"),
        ParamMeta("TB", "number"),
        ParamMeta("TE", "number"),
        ParamMeta("TF1", "number"),
        ParamMeta("KF1", "number"),
        ParamMeta("KA", "number"),
        ParamMeta("KE", "number"),
        ParamMeta("VRMAX", "number"),
        ParamMeta("VRMIN", "number"),
        ParamMeta("E1", "number"),
        ParamMeta("SE1", "number"),
        ParamMeta("E2", "number"),
        ParamMeta("SE2", "number"),
    ),
    "ESST3A": (
        # idx + name from ModelData; syn from ExcBaseData (excbase.py:23).
        # NumParams from ESST3AData (esst3a.py), in its order.
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("syn", "syn_idx", required=True),
        ParamMeta("TR", "number"),
        ParamMeta("VIMAX", "number"),
        ParamMeta("VIMIN", "number"),
        ParamMeta("KM", "number"),
        ParamMeta("TC", "number"),
        ParamMeta("TB", "number"),
        ParamMeta("KA", "number"),
        ParamMeta("TA", "number"),
        ParamMeta("VRMAX", "number"),
        ParamMeta("VRMIN", "number"),
        ParamMeta("KG", "number"),
        ParamMeta("KP", "number"),
        ParamMeta("KI", "number"),
        ParamMeta("VBMAX", "number"),
        ParamMeta("KC", "number"),
        ParamMeta("XL", "number"),
        ParamMeta("VGMAX", "number"),
        ParamMeta("THETAP", "number"),
        ParamMeta("TM", "number"),
        ParamMeta("VMMAX", "number"),
        ParamMeta("VMMIN", "number"),
    ),
    "TG2": (
        # idx + name from ModelData; syn + Tn + wref0 from TGBaseData
        # (tgbase.py:17-32). NumParams from TG2Data (tg2.py). The dead band that
        # the governor reads its speed through is a config option of the model
        # (TG2.config.deadband, off), not a parameter.
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("syn", "syn_idx", required=True),
        ParamMeta("Tn", "number"),
        ParamMeta("wref0", "number"),
        ParamMeta("R", "number"),
        ParamMeta("pmax", "number"),
        ParamMeta("pmin", "number"),
        ParamMeta("dbl", "number"),
        ParamMeta("dbu", "number"),
        ParamMeta("dbc", "number"),
        ParamMeta("T1", "number"),
        ParamMeta("T2", "number"),
    ),
    "GAST": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("syn", "syn_idx", required=True),
        ParamMeta("Tn", "number"),
        ParamMeta("wref0", "number"),
        ParamMeta("R", "number"),
        ParamMeta("VMAX", "number"),
        ParamMeta("VMIN", "number"),
        ParamMeta("KT", "number"),
        ParamMeta("AT", "number"),
        ParamMeta("T1", "number"),
        ParamMeta("T2", "number"),
        ParamMeta("T3", "number"),
        ParamMeta("Dt", "number"),
    ),
    "HYGOV": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("syn", "syn_idx", required=True),
        ParamMeta("Tn", "number"),
        ParamMeta("wref0", "number"),
        ParamMeta("R", "number"),
        ParamMeta("r", "number"),
        ParamMeta("GMAX", "number"),
        ParamMeta("GMIN", "number"),
        ParamMeta("VELM", "number"),
        ParamMeta("Tf", "number"),
        ParamMeta("Tr", "number"),
        ParamMeta("Tg", "number"),
        ParamMeta("Dt", "number"),
        ParamMeta("qNL", "number"),
        ParamMeta("Tw", "number"),
        ParamMeta("At", "number"),
    ),
    "IEESGO": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("syn", "syn_idx", required=True),
        ParamMeta("Tn", "number"),
        ParamMeta("wref0", "number"),
        ParamMeta("T1", "number"),
        ParamMeta("T2", "number"),
        ParamMeta("T3", "number"),
        ParamMeta("T4", "number"),
        ParamMeta("T5", "number"),
        ParamMeta("T6", "number"),
        ParamMeta("K1", "number"),
        ParamMeta("K2", "number"),
        ParamMeta("K3", "number"),
        ParamMeta("PMAX", "number"),
        ParamMeta("PMIN", "number"),
    ),
    "ST2CUT": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("avr", "string", required=True),
        ParamMeta("MODE", "number", required=True),
        ParamMeta("busr", "string"),
        ParamMeta("busf", "string"),
        ParamMeta("MODE2", "number", required=True),
        ParamMeta("busr2", "string"),
        ParamMeta("busf2", "string"),
        ParamMeta("K1", "number"),
        ParamMeta("K2", "number"),
        ParamMeta("T1", "number"),
        ParamMeta("T2", "number"),
        ParamMeta("T3", "number"),
        ParamMeta("T4", "number"),
        ParamMeta("T5", "number"),
        ParamMeta("T6", "number"),
        ParamMeta("T7", "number"),
        ParamMeta("T8", "number"),
        ParamMeta("T9", "number"),
        ParamMeta("T10", "number"),
        ParamMeta("LSMAX", "number"),
        ParamMeta("LSMIN", "number"),
        ParamMeta("VCU", "number"),
        ParamMeta("VCL", "number"),
    ),
    "REGCP1": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("bus", "bus_idx", required=True),
        ParamMeta("gen", "string", required=True),
        ParamMeta("Sn", "number"),
        ParamMeta("Tg", "number"),
        ParamMeta("Rrpwr", "number"),
        ParamMeta("Brkpt", "number"),
        ParamMeta("Zerox", "number"),
        ParamMeta("Lvplsw", "number"),
        ParamMeta("Lvpl1", "number"),
        ParamMeta("Volim", "number"),
        ParamMeta("Lvpnt1", "number"),
        ParamMeta("Lvpnt0", "number"),
        ParamMeta("Iolim", "number"),
        ParamMeta("Tfltr", "number"),
        ParamMeta("Khv", "number"),
        ParamMeta("Iqrmax", "number"),
        ParamMeta("Iqrmin", "number"),
        ParamMeta("Accel", "number"),
        ParamMeta("gammap", "number"),
        ParamMeta("gammaq", "number"),
        ParamMeta("pll", "string"),
    ),
    "REECA1": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("reg", "string", required=True),
        ParamMeta("busr", "string"),
        ParamMeta("PFFLAG", "number", required=True),
        ParamMeta("VFLAG", "number", required=True),
        ParamMeta("QFLAG", "number", required=True),
        ParamMeta("PFLAG", "number", required=True),
        ParamMeta("PQFLAG", "number", required=True),
        ParamMeta("Vdip", "number"),
        ParamMeta("Vup", "number"),
        ParamMeta("Trv", "number"),
        ParamMeta("dbd1", "number"),
        ParamMeta("dbd2", "number"),
        ParamMeta("Kqv", "number"),
        ParamMeta("Iqh1", "number"),
        ParamMeta("Iql1", "number"),
        ParamMeta("Vref0", "number"),
        ParamMeta("Iqfrz", "number"),
        ParamMeta("Thld", "number"),
        ParamMeta("Thld2", "number"),
        ParamMeta("Tp", "number"),
        ParamMeta("QMax", "number"),
        ParamMeta("QMin", "number"),
        ParamMeta("VMAX", "number"),
        ParamMeta("VMIN", "number"),
        ParamMeta("Kqp", "number"),
        ParamMeta("Kqi", "number"),
        ParamMeta("Kvp", "number"),
        ParamMeta("Kvi", "number"),
        ParamMeta("Vref1", "number"),
        ParamMeta("Tiq", "number"),
        ParamMeta("dPmax", "number"),
        ParamMeta("dPmin", "number"),
        ParamMeta("PMAX", "number"),
        ParamMeta("PMIN", "number"),
        ParamMeta("Imax", "number"),
        ParamMeta("Tpord", "number"),
        ParamMeta("Vq1", "number"),
        ParamMeta("Iq1", "number"),
        ParamMeta("Vq2", "number"),
        ParamMeta("Iq2", "number"),
        ParamMeta("Vq3", "number"),
        ParamMeta("Iq3", "number"),
        ParamMeta("Vq4", "number"),
        ParamMeta("Iq4", "number"),
        ParamMeta("Vp1", "number"),
        ParamMeta("Ip1", "number"),
        ParamMeta("Vp2", "number"),
        ParamMeta("Ip2", "number"),
        ParamMeta("Vp3", "number"),
        ParamMeta("Ip3", "number"),
        ParamMeta("Vp4", "number"),
        ParamMeta("Ip4", "number"),
    ),
    "REPCA1": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("ree", "string", required=True),
        ParamMeta("line", "string"),
        ParamMeta("busr", "string"),
        ParamMeta("busf", "string"),
        ParamMeta("VCFlag", "number", required=True),
        ParamMeta("RefFlag", "number", required=True),
        ParamMeta("Fflag", "number", required=True),
        ParamMeta("PLflag", "number"),
        ParamMeta("Tfltr", "number"),
        ParamMeta("Kp", "number"),
        ParamMeta("Ki", "number"),
        ParamMeta("Tft", "number"),
        ParamMeta("Tfv", "number"),
        ParamMeta("Vfrz", "number"),
        ParamMeta("Rc", "number", required=True),
        ParamMeta("Xc", "number", required=True),
        ParamMeta("Kc", "number"),
        ParamMeta("emax", "number"),
        ParamMeta("emin", "number"),
        ParamMeta("dbd1", "number"),
        ParamMeta("dbd2", "number"),
        ParamMeta("Qmax", "number"),
        ParamMeta("Qmin", "number"),
        ParamMeta("Kpg", "number"),
        ParamMeta("Kig", "number"),
        ParamMeta("Tp", "number"),
        ParamMeta("fdbd1", "number"),
        ParamMeta("fdbd2", "number"),
        ParamMeta("femax", "number"),
        ParamMeta("femin", "number"),
        ParamMeta("Pmax", "number"),
        ParamMeta("Pmin", "number"),
        ParamMeta("Tg", "number"),
        ParamMeta("Ddn", "number"),
        ParamMeta("Dup", "number"),
    ),
    # The four models a type-3 wind turbine has beyond the converter stack above (the
    # example case ieee14_wt3 has one): drive train (WTDTA1), aerodynamics (WTARA1), pitch
    # control (WTPTA1) and torque control (WTTQA1). Each names the one before it, down to
    # the REECA1 that the drive train names in ``ree``. Parameters from the ANDES models
    # (wtdta1.py, wtara1.py, wtpta1.py, wttqa1.py).
    "WTDTA1": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("ree", "string", required=True),
        ParamMeta("H", "number"),
        ParamMeta("DAMP", "number"),
        ParamMeta("Htfrac", "number"),
        ParamMeta("Freq1", "number"),
        ParamMeta("Dshaft", "number"),
        ParamMeta("w0", "number"),
    ),
    "WTARA1": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("rego", "string", required=True),
        ParamMeta("Ka", "number"),
        ParamMeta("theta0", "number"),
    ),
    "WTPTA1": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("rea", "string", required=True),
        ParamMeta("Kiw", "number"),
        ParamMeta("Kpw", "number"),
        ParamMeta("Kic", "number"),
        ParamMeta("Kpc", "number"),
        ParamMeta("Kcc", "number"),
        ParamMeta("Tp", "number"),
        ParamMeta("thmax", "number"),
        ParamMeta("thmin", "number"),
        ParamMeta("dthmax", "number"),
        ParamMeta("dthmin", "number"),
    ),
    "WTTQA1": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("rep", "string", required=True),
        ParamMeta("Kip", "number"),
        ParamMeta("Kpp", "number"),
        ParamMeta("Tp", "number"),
        ParamMeta("Twref", "number"),
        ParamMeta("Temax", "number"),
        ParamMeta("Temin", "number"),
        ParamMeta("Tflag", "number", required=True),
        ParamMeta("p1", "number"),
        ParamMeta("sp1", "number"),
        ParamMeta("p2", "number"),
        ParamMeta("sp2", "number"),
        ParamMeta("p3", "number"),
        ParamMeta("sp3", "number"),
        ParamMeta("p4", "number"),
        ParamMeta("sp4", "number"),
        ParamMeta("Tn", "number", required=True),
    ),
    # ESD1, the distributed energy storage model: PVD1's converter params
    # (pvd1.py, PVD1Data) followed by the state-of-charge ones (esd1.py,
    # ESD1Data), in ANDES's order and with its units. ``gen`` is the static
    # generator the battery takes over, picked like a machine's. Required here
    # are the two links, ``pqflag`` (ANDES has no default for it) and what
    # sizes the battery: ANDES's defaults for ``pmx`` (9999, no limit) and
    # ``En`` (100 MWh) describe no real device. ``Sn`` is required in the form
    # and filled with the system base by ``add_element`` when a request leaves
    # it out; ``tensa.core.esd1`` says why that is the value to keep.
    "ESD1": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("bus", "bus_idx", required=True),
        ParamMeta("gen", "gen_idx", required=True),
        ParamMeta("Sn", "number", required=True),
        ParamMeta("fn", "number"),
        ParamMeta("busf", "string"),
        ParamMeta("xc", "number"),
        ParamMeta("pqflag", "number", required=True),
        ParamMeta("igreg", "string"),
        ParamMeta("qmx", "number"),
        ParamMeta("qmn", "number"),
        ParamMeta("pmx", "number", required=True),
        ParamMeta("v0", "number"),
        ParamMeta("v1", "number"),
        ParamMeta("dqdv", "number"),
        ParamMeta("fdbd", "number"),
        ParamMeta("ddn", "number"),
        ParamMeta("ialim", "number"),
        ParamMeta("vt0", "number"),
        ParamMeta("vt1", "number"),
        ParamMeta("vt2", "number"),
        ParamMeta("vt3", "number"),
        ParamMeta("vrflag", "number"),
        ParamMeta("ft0", "number"),
        ParamMeta("ft1", "number"),
        ParamMeta("ft2", "number"),
        ParamMeta("ft3", "number"),
        ParamMeta("frflag", "number"),
        ParamMeta("tip", "number"),
        ParamMeta("tiq", "number"),
        ParamMeta("gammap", "number"),
        ParamMeta("gammaq", "number"),
        ParamMeta("recflag", "number"),
        ParamMeta("Tf", "number"),
        ParamMeta("SOCmin", "number"),
        ParamMeta("SOCmax", "number"),
        ParamMeta("SOCinit", "number"),
        ParamMeta("En", "number", required=True),
        ParamMeta("EtaC", "number"),
        ParamMeta("EtaD", "number"),
    ),
    # Unit 14: PMU (PhasorMeasurement). Tracks bus voltage magnitude
    # (vm) + angle (am) via low-pass filters during TDS. Mirrors
    # ``andes/models/measurement/pmu.py:13-19``: ``bus`` (mandatory
    # ACNode → Bus), ``Ta`` (angle filter time constant, default 0.1),
    # ``Tv`` (voltage filter time constant, default 0.1). The defaults
    # the substrate ships through ``add_pmu`` are 0.05 / 0.05 (Unit 14
    # spike) — researchers can edit per-instance via ``edit_element``
    # because PMU is a known model class on the substrate.
    "PMU": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("bus", "bus_idx", required=True),
        ParamMeta("Ta", "number"),
        ParamMeta("Tv", "number"),
    ),
    # Unit 15: TimeSeries profile. Imports an xlsx hourly profile and
    # applies its values to a target device's parameters at exact step
    # times. Mirrors ``andes/models/timeseries.py:38-72``: ``mode``
    # (1=exact, 2=interpolated; 2 raises NotImplementedError at line 230,
    # the substrate accepts only mode=1), ``path`` (xlsx file path,
    # mandatory and must exist before setup), ``sheet``, ``fields``
    # (comma-separated source columns), ``tkey`` (timestamp column),
    # ``model`` (target ANDES model class), ``dev`` (target device idx),
    # ``dests`` (comma-separated target device fields). Listed here so
    # ``delete_element('TimeSeries', idx)`` shares the cascade /
    # reload-and-replay machinery with the rest of the topology.
    "TimeSeries": (
        ParamMeta("idx", "string", required=True),
        ParamMeta("name", "string", required=True),
        ParamMeta("mode", "number", required=True),
        ParamMeta("path", "string", required=True),
        ParamMeta("sheet", "string", required=True),
        ParamMeta("fields", "string", required=True),
        ParamMeta("tkey", "string"),
        ParamMeta("model", "string", required=True),
        ParamMeta("dev", "string", required=True),
        ParamMeta("dests", "string", required=True),
    ),
}


# Parameters a form or a table shows at once although ``_SHOWN_FIRST`` has them not: whether
# a device is in service, and the base the impedances of a line or a transformer are on.
_NEVER_MORE: frozenset[tuple[str, str]] = frozenset(
    {("Line", "Sn"), ("Line", "Vn1"), ("Line", "Vn2")}
)


def _with_andes(model: str, shown: tuple[ParamMeta, ...]) -> tuple[ParamMeta, ...]:
    """``shown`` with what ANDES says of each parameter, and the parameters it lacks after them."""
    declared: dict[str, dict[str, Any]] = {
        param["name"]: param for param in ANDES_MODELS[model].params
    }
    told: list[ParamMeta] = []
    for meta in shown:
        found = declared.pop(meta.name, None)
        if found is None:
            told.append(meta)
            continue
        told.append(
            replace(
                meta,
                unit=found.get("unit"),
                info=found.get("info"),
                default=found.get("default"),
                refers_to=found.get("refers_to"),
            )
        )
    for name, found in declared.items():
        told.append(
            ParamMeta(
                name,
                found["kind"],
                required=bool(found.get("required")),
                unit=found.get("unit"),
                info=found.get("info"),
                default=found.get("default"),
                refers_to=found.get("refers_to"),
                more=bool(shown) and name != "u" and (model, name) not in _NEVER_MORE,
            )
        )
    return tuple(told)


#: How a reference to a group is given in a form.
_KIND_OF_TARGET: dict[str, ParamKind] = {
    "ACNode": "bus_idx",
    "Bus": "bus_idx",
    "StaticGen": "gen_idx",
    "SynGen": "syn_idx",
}


def _of_the_catalogue(kind: str) -> tuple[ParamMeta, ...]:
    """The parameters of a kind ANDES has no model for. A constant with no usual value has to be
    given."""
    told = [ParamMeta("idx", "string"), ParamMeta("name", "string")]
    told.append(ParamMeta("u", "number", default=1.0, info="In service (1) or not (0)."))
    for name, item in kinds()[kind]["params"].items():
        default = item.get("default")
        reference = item["type"] == "reference"
        told.append(
            ParamMeta(
                name,
                _KIND_OF_TARGET.get(str(item.get("to")), "string") if reference else "number",
                required=bool(item.get("required")) or (not reference and default is None),
                unit=unit_text(item, "pu"),
                info=item.get("help"),
                default=default,
                refers_to=item.get("to"),
            )
        )
    return tuple(told)


def _can_be_added(kind: str) -> bool:
    """Whether TENSA has names for the constants of ``kind``: some it only keeps as a file has them."""
    return any(item["type"] != "reference" for item in kinds()[kind]["params"].values())


_PARAMS_BY_MODEL: dict[str, tuple[ParamMeta, ...]] = {
    model: _with_andes(model, _SHOWN_FIRST.get(model, ()))
    for model in (*_SHOWN_FIRST, *(name for name in ANDES_MODELS if name not in _SHOWN_FIRST))
} | {name: _of_the_catalogue(name) for name, kind in kinds().items() if kind["engines"].get("andes") is None and _can_be_added(name)}


def allowed_param_names(model: str) -> tuple[str, ...]:
    """Return the param names allowed for a kind of element.

    Used by the wrapper-side whitelist check before any ANDES call. Returns
    an empty tuple for unknown models — callers should treat that as
    'unknown model' and reject the request.
    """
    return tuple(p.name for p in _PARAMS_BY_MODEL.get(model, ()))


def param_metadata_for_form(model: str) -> tuple[ParamMeta, ...]:
    """Return the form-renderable param metadata for an ANDES model.

    Includes idx + name (the form's identifier inputs). Used by the
    ``GET /api/topology/schema`` endpoint that drives the web client's
    polymorphic form generator (Unit 6).
    """
    return _PARAMS_BY_MODEL.get(model, ())
