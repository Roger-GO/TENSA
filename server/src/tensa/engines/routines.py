"""The studies an engine answers in one shared shape, whichever engine it is.

Each study is a row of :data:`ROUTINES`: what it asks (its options), what it needs of a
case, and what it answers (a summary, tables and curves, with their columns and units).
An engine that has the study fills that shape in ``engines/<engine>/routines/<routine>.py``,
a module with one function ``run(state, options) -> dict``. Nothing else of an engine
knows about the study, so two engines that have it can stand in for each other, one
screen shows every study, and one comparison (:func:`compare_answers`) serves them all.

An option without a default that the case cannot supply is ``required``: the study asks for
it. No engine makes a value up for one.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, field, replace
from importlib import import_module
from typing import Any, Literal

from tensa.core.errors import AndesAppError, ElementValidationError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.compare import ONE_PLAN_TWO_PRICES
from tensa.engines.covered import Covered, covered_steps, covered_time
from tensa.engines.zero_sequence import IEC_60909_FAULT, POWER_FLOW_FAULT, without_power_factor

ColumnKind = Literal["key", "text", "number", "flag"]
OptionKind = Literal["number", "integer", "flag", "choice", "text", "key", "keys", "numbers", "rows"]
#: The kinds of element a key can name, as ``GET /sessions/{id}/keys`` calls them.
ElementKind = Literal["bus", "line", "transformer", "generator", "load", "shunt"]


@dataclass(frozen=True)
class Column:
    """A column of an answer's table, or a value of its summary.

    ``alarm`` marks what a reader has to see: a number above zero, a flag that is false.
    ``none`` is what an empty value of the column says, where it says something."""

    name: str
    label: str
    kind: ColumnKind = "number"
    unit: str = ""
    alarm: bool = field(default=False, kw_only=True)
    none: str = field(default="", kw_only=True)


@dataclass(frozen=True)
class LimitColumn(Column):
    """The column that says at which of its limits a unit or a branch stands. No engine answers
    it: :mod:`tensa.engines.at_limits` reads it off the answer and the case."""


#: Of a table of units with their output, or of branches with their loading.
AT_LIMIT = LimitColumn("at_limit", "At a limit", "text", none="No")


@dataclass(frozen=True)
class Cell(Column):
    """A column of the rows an option takes: what a client writes in it.

    A ``required`` cell is in every row. One that only some rows need says so in ``help``,
    and the engine refuses a row that lacks it. ``typical`` is a usual value to begin from,
    which is offered and never filled in by itself.
    """

    required: bool = True
    choices: tuple[str, ...] = ()
    elements: tuple[ElementKind, ...] = ()
    help: str = ""
    typical: Any = None


@dataclass(frozen=True)
class Table:
    """A table of an answer. ``by`` names the columns that tell its rows apart.

    An ``optional`` table is one that only some engines, or some methods, have rows for: an
    answer that leaves it out has it empty. ``empty`` is what it means that a table which lists
    what was found has no rows, which the page says in its place.
    """

    name: str
    label: str
    by: tuple[str, ...]
    columns: tuple[Column, ...]
    optional: bool = False
    empty: str | None = None


@dataclass(frozen=True)
class Curves:
    """Curves over one common axis, a line for each key (or name)."""

    name: str
    label: str
    x: str
    x_unit: str
    unit: str


@dataclass(frozen=True)
class Option:
    """One thing a study can be asked. ``columns`` are those of a ``rows`` option, and
    ``elements`` the kinds of element a ``key`` or ``keys`` option names.

    ``typical`` is a usual
    value for an option without a default: it is offered to whoever fills the form in, and no
    engine takes it by itself. ``from_case`` says in a sentence what rows the case can be
    asked for (:mod:`tensa.engines.case_rows`), and is empty where it has none to give.

    An option can be required some of the time: ``required_with`` names a choice option and
    the values of it that need this one, and ``required_for`` answers whether an open case
    does, being without what the engine would have taken from it. With both, both have to hold.

    ``step_minutes`` is for a list of numbers that is one day of steps that long, neither more
    nor fewer.

    ``case_help`` says what the open case means for the option, in a sentence that comes before
    ``help``, or nothing.
    """

    name: str
    label: str
    kind: OptionKind
    unit: str = ""
    default: Any = None
    required: bool = False
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] = ()
    help: str = ""
    columns: tuple[Cell, ...] = ()
    elements: tuple[ElementKind, ...] = ()
    typical: Any = None
    from_case: str = ""
    required_with: tuple[str, tuple[str, ...]] | None = None
    required_for: Callable[[CaseDocument], bool] | None = None
    case_help: Callable[[CaseDocument], str] | None = None
    step_minutes: int | None = None


@dataclass(frozen=True)
class Routine:
    """One study: its engines, needs, options and the answer they all give."""

    routine: str
    label: str
    group: str
    engines: tuple[str, ...]
    needs: tuple[str, ...]
    description: str
    options: tuple[Option, ...] = ()
    summary: tuple[Column, ...] = ()
    tables: tuple[Table, ...] = ()
    curves: tuple[Curves, ...] = ()
    #: What the study needs on the machine beside the engine's own package, by engine: a
    #: name ``registry.routine_unavailable_reason`` can check. An engine left out needs nothing.
    requires: Mapping[str, str] = field(default_factory=dict)

    @property
    def comparable(self) -> bool:
        """Whether more than one engine answers it."""
        return len(self.engines) > 1

    def as_dict(self) -> dict[str, Any]:
        """The row as the API lists it."""
        return {**asdict(self), "comparable": self.comparable}


#: With the one unit of a reference bus out, each engine lets another take over in its own way.
_BALANCE_OUT = "depends on the engine"


def _key(label: str = "Element") -> Column:
    return Column("key", label, "key")


_LOAD_SHARES = (
    Cell("key", "Load", "key", elements=("load",)),
    Cell("a", "Phase a", unit="1", typical=0.4),
    Cell("b", "Phase b", unit="1", typical=0.35),
    Cell("c", "Phase c", unit="1", typical=0.25),
)


def _candidate_lines(*needed: str) -> tuple[Cell, ...]:
    """The columns of a line that could be built; ``needed`` are those its study cannot leave out."""
    return (
        Cell("name", "Name", "text"),
        Cell("from_key", "From bus", "key", elements=("bus",)),
        Cell("to_key", "To bus", "key", elements=("bus",)),
        Cell("r_pu", "R", unit="pu", required="r_pu" in needed, help="On the system base."),
        Cell("x_pu", "X", unit="pu", help="On the system base."),
        Cell("b_pu", "B", unit="pu", required="b_pu" in needed, help="On the system base."),
        Cell("rate_mva", "Rating", unit="MVA", required="rate_mva" in needed),
        Cell("capex", "Cost", unit="M$", typical=10.0),
    )


_SECOND_CIRCUITS = "A second circuit beside a line, with the impedance and the rating of the first."
_STORAGE = (
    Cell("name", "Name", "text"),
    Cell("bus", "Bus", "key", elements=("bus",)),
    Cell("p_max_mw", "Power", unit="MW", typical=20.0),
    Cell("energy_mwh", "Energy", unit="MWh", typical=80.0),
    Cell("start_pct", "Charge at the start", unit="%", typical=50.0),
    Cell("efficiency_pct", "Efficiency each way", unit="%", typical=95.0),
)
_STORAGE_AT = "A battery at a bus, of a tenth of the load for four hours."
_RELAY_AT = "A relay at the from end of a branch, which picks up at 1.25 times the branch's rating."
#: The time curves a relay of the study of protection operations can have, by VeraGrid's names.
#: The one that is drawn point by point is left out: a row has no place for the points.
SEQUENCE_CURVES = (
    "Definite time", "IEC standard inverse", "IEC very inverse", "IEC extremely inverse",
    "IEC long-time inverse", "IEC short-time inverse", "IEEE moderately inverse",
    "IEEE very inverse", "IEEE extremely inverse",
)
BRANCH: tuple[ElementKind, ...] = ("line", "transformer")
UNIT_OR_BRANCH: tuple[ElementKind, ...] = (*BRANCH, "generator")

#: The names of the choices whose own word does not read as one. The others are read from
#: their word (``choice_name``).
_CHOICE_NAMES = {
    "ac": "AC",
    "dc": "DC",
    "ptdf": "PTDF",
    "lodf": "LODF",
    "otdf": "OTDF",
    "ybus": "Bus admittance (Ybus)",
    "yf": "From-end admittance (Yf)",
    "yt": "To-end admittance (Yt)",
    "bbus": "Bus susceptance (Bbus)",
    "bf": "From-end susceptance (Bf)",
    # The words of a load model are those of ``web/src/lib/loadModel.ts``.
    "as-case": "As the case says",
    "impedance": "Constant impedance",
    "power": "Constant power",
    "level1": "Level 1",
    "rated_rise": "Rise at the rating",
    "dishonest_newton": "Dishonest Newton",
    "truncated_newton": "Truncated Newton",
    "backward_forward_sweep": "Backward/forward sweep",
    "YNyn": "YNyn: star, earthed on both sides",
    "Dyn": "Dyn: delta on the from side, earthed star on the to side",
    "YNd": "YNd: earthed star on the from side, delta on the to side",
    "Yy": "Yy: star, earthed on neither side",
    "standard": "IEC standard inverse",
    "very": "IEC very inverse",
    "extremely": "IEC extremely inverse",
    "v": "Voltage magnitude (pu)",
    "angle": "Voltage angle (deg)",
    "p_inj": "Active power injected at a bus (MW)",
    "q_inj": "Reactive power injected at a bus (MVAr)",
    "p_flow": "Active power flow (MW)",
    "q_flow": "Reactive power flow (MVAr)",
    "i_flow": "Current (kA)",
    "iec_max": "IEC 60909, largest current",
    "iec_min": "IEC 60909, smallest current",
    "power_flow": "From the voltages of the power flow",
    "copper_plate": "Copper plate (no network)",
    "as_in_case": "As in the case",
    "no_limits": "DC without branch limits",
    "ac_polar": "AC, polar",
    "ac_rectangular": "AC, rectangular",
    "dc_losses": "DC with losses",
    "lpac": "LPAC approximation",
    "soc": "SOC relaxation",
    "qc": "QC relaxation",
    "di_shi": "Di-Shi",
    "ptdf_projected": "PTDF, projected",
    "dpr": "Padé restarts",
    "gauss_newton": "Gauss-Newton",
    "gauss_seidel": "Gauss-Seidel",
    "levenberg_marquardt": "Levenberg-Marquardt",
    "newton_krylov": "Newton-Krylov",
    "newton_cg": "Newton-CG",
    "l_bfgs_b": "L-BFGS-B",
    "powell_dog_leg": "Powell's dog leg",
    "fast_decoupled_bx": "Fast decoupled, BX",
    "fast_decoupled_xb": "Fast decoupled, XB",
    "linear_ac": "Linear AC",
    "monte_carlo": "Monte Carlo",
    "latin_hypercube": "Latin hypercube",
    "huber": "Schweppe-Huber",
}


def choice_name(choice: str) -> str:
    """A choice as a person reads it; the wire takes ``choice`` itself."""
    words = choice.replace("_", " ")
    return _CHOICE_NAMES.get(choice, words[:1].upper() + words[1:])


_AREA_OPTIONS = (
    Option("from_area", "From area", "integer", required=True),
    Option("to_area", "To area", "integer", required=True),
)
#: The options that take the number of an area of the case.
AREA_OPTIONS = frozenset(option.name for option in _AREA_OPTIONS)
#: The options whose buses the reference buses of the case have to be among.
REFERENCE_OPTIONS = frozenset({"keep"})
_SEQUENCE_OPTIONS = (
    Option("line_r0_r1", "Lines, R0/R1", "number", typical=3.0, required=True, minimum=0.0,
           help="Zero-sequence over positive-sequence resistance of the lines."),
    Option("line_x0_x1", "Lines, X0/X1", "number", typical=3.0, required=True, minimum=0.0,
           help="Zero-sequence over positive-sequence reactance of the lines."),
    Option("line_b0_b1", "Lines, B0/B1", "number", typical=0.6, required=True, minimum=0.0,
           help="Zero-sequence over positive-sequence charging of the lines."),
    Option("transformer_connection", "Transformer connection", "choice", typical="YNyn", required=True,
           choices=("YNyn", "Dyn", "YNd", "Yy"),
           help="The winding connection of every transformer, from side first."),
    Option("transformer_x0_x1", "Transformers, X0/X1", "number", typical=0.9, required=True, minimum=0.0,
           help="Zero-sequence over positive-sequence impedance of the transformers."),
    Option("machine_x2_x1", "Machines, X2/X''d", "number", typical=1.0, required=True, minimum=0.0,
           help="Negative-sequence over subtransient reactance of the machines."),
    Option("machine_x0_x1", "Machines, X0/X''d", "number", typical=0.5, required=True, minimum=0.0,
           help="Zero-sequence over subtransient reactance of the machines."),
)
_PROFILE_OPTIONS = (
    Option("load_profile", "Load profile", "numbers", "pu", required=True, minimum=0.0,
           help="What every load is multiplied by at each step: 1 is the load of the case."),
    Option("step_min", "Step length", "number", "min", default=60.0, minimum=0.01),
)
_UNITS_BEFORE = Option(
    "units_before", "Units before the first step", "choice", default="as_in_case",
    choices=("as_in_case", "all_off"),
    help="As in the case, a unit in service runs, at its output there, and pays no start-up to go "
         "on. All off, every unit pays one when it comes on.",
)
# pandapower gives these studies to PowerModels, a Julia package.
_PANDAPOWER_IN_JULIA = {"pandapower": "julia"}
_VOLTAGE_LIMITS = (
    Option("v_min_pu", "Lowest voltage", "number", "pu", typical=0.95, minimum=0.0,
           help="For the buses the case gives no limit. Left out, they are not checked."),
    Option("v_max_pu", "Highest voltage", "number", "pu", typical=1.05, minimum=0.0,
           help="For the buses the case gives no limit. Left out, they are not checked."),
)
_AC_VOLTAGE_LIMITS = (
    Option("v_min_pu", "Lowest voltage", "number", "pu", typical=0.95, minimum=0.0,
           help="For the buses the case gives no limit, with the AC network model."),
    Option("v_max_pu", "Highest voltage", "number", "pu", typical=1.05, minimum=0.0,
           help="For the buses the case gives no limit, with the AC network model."),
)

ROUTINES: tuple[Routine, ...] = (
    Routine(
        "cpf", "Continuation power flow", "Voltage stability", ("andes", "veragrid"), ("network",),
        "Raises the loads until the power flow has no solution and traces the voltages.",
        options=(
            Option("direction", "What rises", "choice", default="load",
                   choices=("load", "load_and_generation"),
                   help="The loads alone, met by the reference bus, or the generators with them."),
            Option("enforce_q_limits", "Hold reactive limits", "flag", default=False),
        ),
        summary=(
            Column("max_loading", "Highest loading factor", unit="1"),
            Column("nose_found", "Nose found", "flag"),
            Column("load_margin_mw", "Load margin", unit="MW"),
        ),
        tables=(Table("buses", "Buses at the nose", ("key",), (
            _key("Bus"), Column("v_pu", "Voltage", unit="pu"), Column("v_base_pu", "Voltage before", unit="pu"))),),
        curves=(Curves("voltage", "Voltage against loading", "Loading factor", "1", "pu"),),
    ),
    Routine(
        "se", "State estimation", "Operation", ("andes", "pandapower", "veragrid"), ("network",),
        "Finds the voltages that fit a set of measurements best and tests them for bad data.",
        options=(
            Option("measurements", "Measurements", "rows",
                   help="Left out, they are made from the power flow of the case with the noise below.",
                   columns=(
                       Cell("type", "Quantity", "text",
                             choices=("v", "angle", "p_inj", "q_inj", "p_flow", "q_flow", "i_flow"),
                             help="The first four are of a bus, the others of a branch end."),
                       Cell("key", "Bus or branch", "key", elements=("bus", *BRANCH)),
                       Cell("end", "Branch end", "text", choices=("from", "to"),
                             help="Of a branch. Left out for a bus.", required=False),
                       Cell("value", "Value", help="In pu for v, degrees for angle, MW and MVAr for power and kA for i_flow."),
                       Cell("sigma", "Standard deviation",
                             help="How far off the meter is, in the unit of the quantity."),
                   )),
            Option("sigma_v_pu", "Voltage noise", "number", "pu", default=0.004, minimum=1e-9),
            Option("sigma_power_mw", "Power noise", "number", "MW", default=1.0, minimum=1e-9),
            Option("noise", "Add noise", "flag", default=True),
            Option("seed", "Random seed", "integer", default=1, minimum=0),
            Option("remove_bad_data", "Take bad data out", "flag", default=False,
                   help="Takes out the measurement with the largest normalised residual and "
                        "estimates again, until none is over the limit."),
            Option("residual_limit", "Largest normalised residual", "number", "1", default=3.0,
                   minimum=0.1),
            Option("tolerance", "Tolerance", "number", "pu", minimum=1e-12, maximum=1.0,
                   help="Left out, the engine's own."),
            Option("max_iterations", "Most iterations", "integer", minimum=1, maximum=10000,
                   help="Left out, the engine's own."),
        ),
        summary=(
            Column("objective", "Weighted sum of squares", unit="1"),
            Column("degrees_of_freedom", "Degrees of freedom", unit="1"),
            Column("chi2_limit", "Chi-square limit at 95 %", unit="1"),
            Column("bad_data", "Bad data suspected", "flag"),
            Column("removed", "Measurements taken out", unit="1"),
        ),
        tables=(
            Table("buses", "Estimated voltages", ("key",), (
                _key("Bus"), Column("v_pu", "Voltage", unit="pu"), Column("angle_deg", "Angle", unit="deg"))),
            Table("measurements", "Measurements", ("type", "key", "end"), (
                Column("type", "Quantity", "text"), _key(), Column("end", "End", "text"),
                Column("value", "Measured"), Column("sigma", "Standard deviation"),
                Column("estimate", "Estimated"),
                Column("weighted_residual", "Difference over the standard deviation", unit="1"),
                Column("normalised_residual", "Normalised residual", unit="1"),
                Column("used", "Used", "flag"))),
        ),
    ),
    Routine(
        "contingency", "Contingency analysis", "Security", ("sienna", "pandapower", "veragrid"),
        ("network", "ratings"),
        "Takes the elements out one at a time and lists what goes past a limit.",
        options=(
            Option("outages", "Elements to take out", "keys", elements=UNIT_OR_BRANCH,
                   help="Branches and generators. Left out, every branch in service."),
            Option("method", "Network model", "choice", default="dc", choices=("dc", "ac")),
            Option("loading_limit_pct", "Loading limit", "number", "%", default=100.0, minimum=1.0),
            *_VOLTAGE_LIMITS,
        ),
        summary=(
            Column("studied", "Outages studied", unit="1"),
            Column("with_violations", "Outages past a limit", unit="1", alarm=True),
            Column("not_solved", "Outages with no solution", unit="1", alarm=True),
            Column("with_load_lost", "Outages that leave load without supply", unit="1", alarm=True),
        ),
        tables=(
            Table("outages", "Outages", ("key",), (
                _key("Taken out"), Column("solved", "Solved", "flag", alarm=True),
                Column("load_lost_mw", "Load without supply", unit="MW", alarm=True, none=_BALANCE_OUT),
                Column("buses_without_supply", "Buses without supply", unit="1", alarm=True, none=_BALANCE_OUT),
                Column("max_loading_pct", "Highest loading", unit="%"),
                Column("max_loading_key", "On", "key"),
                Column("v_min_pu", "Lowest voltage", unit="pu"), Column("v_min_key", "At", "key"),
                Column("v_max_pu", "Highest voltage", unit="pu"), Column("v_max_key", "At", "key"),
                Column("violations", "Violations", unit="1", alarm=True))),
            Table("violations", "Violations", ("outage", "key", "quantity"), (
                Column("outage", "Taken out", "key"), _key(),
                Column("quantity", "Quantity (loading, v_min, v_max)", "text"),
                Column("value", "Value"), Column("limit", "Limit")),
                empty="None of the outages that were solved takes a branch past its loading limit or a bus out of its voltage limits."),
        ),
    ),
    Routine(
        "unbalanced_fault", "Unbalanced short circuit", "Faults", ("pandapower", "veragrid"),
        ("network", "machine-impedance"),
        "The current of a fault to ground or between phases at each bus.",
        options=(
            Option("fault_type", "Fault", "choice", default="line_to_ground",
                   choices=("line_to_ground", "line_to_line", "double_line_to_ground")),
            Option("buses", "Buses", "keys", elements=("bus",), help="Left out, every bus."),
            Option("r_fault_pu", "Fault resistance", "number", "pu", default=0.0, minimum=0.0,
                   help="From each faulted phase to earth, or between the two phases of a line-to-line "
                        "fault. On the system base."),
            Option("x_fault_pu", "Fault reactance", "number", "pu", default=0.0, minimum=0.0,
                   help="As the fault resistance."),
            *_SEQUENCE_OPTIONS,
        ),
        tables=(Table("buses", "Fault currents", ("key",), (
            _key("Bus"), Column("ik_ka", "Current of the faulted phase", unit="kA"))),),
    ),
    Routine(
        "pflow_3ph", "Three-phase power flow", "Power flow", ("pandapower", "veragrid"),
        ("network", "machine-impedance"),
        "The power flow of each phase, for loads that are not the same on all three.",
        options=(
            Option("load_shares", "Load by phase", "rows", required=True,
                   help="The part of a load on each phase, which add up to 1. A load not listed is balanced.",
                   from_case="Every load, split evenly. Change the shares of the ones that are not.",
                   columns=_LOAD_SHARES),
            *_SEQUENCE_OPTIONS,
        ),
        summary=(Column("max_unbalance_pct", "Highest voltage unbalance (V2/V1)", unit="%"),
                 Column("loss_mw", "Losses", unit="MW")),
        tables=(
            Table("buses", "Voltages", ("key",), (
                _key("Bus"), Column("va_pu", "Phase a", unit="pu"), Column("vb_pu", "Phase b", unit="pu"),
                Column("vc_pu", "Phase c", unit="pu"), Column("unbalance_pct", "V2/V1", unit="%"))),
            Table("branches", "Flows at the from end", ("key",), (
                _key("Branch"), Column("pa_mw", "P, phase a", unit="MW"), Column("pb_mw", "P, phase b", unit="MW"),
                Column("pc_mw", "P, phase c", unit="MW"), Column("qa_mvar", "Q, phase a", unit="MVAr"),
                Column("qb_mvar", "Q, phase b", unit="MVAr"), Column("qc_mvar", "Q, phase c", unit="MVAr"))),
        ),
    ),
    Routine(
        "pflow_series", "Power flow over time", "Power flow", ("sienna", "pandapower", "veragrid"), ("network",),
        "A power flow at every step of a load profile.",
        options=(
            *_PROFILE_OPTIONS,
            Option("generation_follows", "Generators follow the load", "flag", default=True,
                   help="Off, the reference bus alone meets the change."),
        ),
        summary=(Column("steps", "Steps", unit="1"), Column("not_solved", "Steps with no solution", unit="1"),
                 Column("energy_loss_mwh", "Energy lost", unit="MWh")),
        tables=(Table("steps", "Steps", ("step",), (
            Column("step", "Step", unit="1"), Column("solved", "Solved", "flag"),
            Column("load_mw", "Load", unit="MW"), Column("loss_mw", "Losses", unit="MW"),
            Column("v_min_pu", "Lowest voltage", unit="pu"), Column("v_min_key", "At", "key"),
            Column("max_loading_pct", "Highest loading", unit="%"), Column("max_loading_key", "On", "key"))),),
        curves=(Curves("voltage", "Bus voltages", "Time", "h", "pu"),
                Curves("flow", "Active power at the from end", "Time", "h", "MW")),
    ),
    Routine(
        "uc", "Unit commitment", "Operation", ("sienna", "veragrid"), ("network", "costs"),
        "Which units run at each step of a load profile, and at what output, at least cost.",
        options=(
            *_PROFILE_OPTIONS,
            Option("network_model", "Network model", "choice", default="dc", choices=("copper_plate", "dc")),
            _UNITS_BEFORE,
        ),
        summary=(Column("cost_usd", "Cost", unit="$"), Column("unserved_mwh", "Load not served", unit="MWh", alarm=True)),
        tables=(Table("units", "Units", ("key", "step"), (
            _key("Generator"), Column("step", "Step", unit="1"), Column("on", "On", "flag"),
            Column("p_mw", "Output", unit="MW"), AT_LIMIT)),),
        curves=(Curves("dispatch", "Output of the units", "Time", "h", "MW"),),
    ),
    Routine(
        "sim", "Day-ahead and real-time operation", "Operation", ("sienna",), ("network", "costs"),
        "A day-ahead unit commitment, then a dispatch every 15 minutes that is held to it.",
        options=(
            Option("load_profile", "Load profile", "numbers", "pu", required=True, minimum=0.0,
                   help="96 values, one for each 15 minutes of the day.", step_minutes=15),
            Option("network_model", "Network model", "choice", default="copper_plate",
                   choices=("copper_plate", "dc", "ptdf")),
            _UNITS_BEFORE,
        ),
        summary=(Column("day_ahead_cost_usd", "Day-ahead cost", unit="$"),
                 Column("real_time_cost_usd", "Real-time cost", unit="$"),
                 Column("unserved_mwh", "Load not served", unit="MWh", alarm=True)),
        tables=(Table("commitment", "Day-ahead commitment", ("key", "hour"), (
            _key("Generator"), Column("hour", "Hour", unit="1"), Column("on", "On", "flag"),
            Column("p_mw", "Output", unit="MW"), AT_LIMIT)),),
        curves=(Curves("real_time", "Real-time output of the units", "Time", "h", "MW"),),
    ),
    Routine(
        "transfer_capacity", "Available transfer capacity", "Security", ("veragrid",),
        ("network", "ratings", "areas"),
        "How much more one area can send to another before a branch is full.",
        options=(
            *_AREA_OPTIONS,
            Option("consider_contingencies", "With one branch out", "flag", default=True),
        ),
        summary=(Column("base_exchange_mw", "Exchange now", unit="MW"),
                 Column("capacity_mw", "Capacity left", unit="MW"),
                 Column("limiting_key", "Limiting branch", "key"),
                 Column("contingency_key", "With this one out", "key")),
        tables=(Table("limits", "Limiting branches", ("key", "contingency"), (
            _key("Branch"), Column("contingency", "Taken out", "key"),
            Column("alpha", "Sensitivity", unit="1"), Column("capacity_mw", "Capacity left", unit="MW"))),),
    ),
    Routine(
        "optimal_transfer_capacity", "Optimal transfer capacity", "Security", ("veragrid",),
        ("network", "ratings", "areas"),
        "The most one area can send to another when the generators are dispatched for it.",
        options=(
            *_AREA_OPTIONS,
            Option("consider_contingencies", "With one branch out", "flag", default=False),
        ),
        summary=(Column("exchange_mw", "Highest exchange", unit="MW"),
                 Column("limiting_key", "Limiting branch", "key")),
        tables=(
            Table("branches", "Flows", ("key",), (
                _key("Branch"), Column("p_mw", "Active power", unit="MW"),
                Column("loading_pct", "Loading", unit="%"), AT_LIMIT)),
            Table("generators", "Dispatch", ("key",), (
                _key("Generator"), Column("p_mw", "Output", unit="MW"),
                Column("change_mw", "Change", unit="MW"), AT_LIMIT)),
        ),
    ),
    Routine(
        "stochastic_pflow", "Probabilistic power flow", "Power flow", ("veragrid",), ("network",),
        "The spread of the voltages and flows when the loads are not known exactly.",
        options=(
            Option("method", "Sampling", "choice", default="latin_hypercube",
                   choices=("latin_hypercube", "monte_carlo")),
            Option("samples", "Samples", "integer", default=500, minimum=10, maximum=100000),
            Option("load_sigma_pct", "Standard deviation of every load", "number", "%", typical=5.0, required=True, minimum=0.0),
            Option("seed", "Random seed", "integer", default=1, minimum=0),
        ),
        summary=(Column("samples", "Samples solved", unit="1"),),
        tables=(
            Table("buses", "Voltages", ("key",), (
                _key("Bus"), Column("v_mean_pu", "Mean", unit="pu"), Column("v_std_pu", "Deviation", unit="pu"),
                Column("v_p05_pu", "5 % below", unit="pu"), Column("v_p95_pu", "95 % below", unit="pu"))),
            Table("branches", "Flows", ("key",), (
                _key("Branch"), Column("p_mean_mw", "Mean", unit="MW"), Column("p_std_mw", "Deviation", unit="MW"),
                Column("p_p05_mw", "5 % below", unit="MW"), Column("p_p95_mw", "95 % below", unit="MW"),
                Column("overload_probability", "Chance of overload", unit="1"))),
        ),
    ),
    Routine(
        "reliability", "Reliability", "Security", ("veragrid",), ("network",),
        "How often and how long load is not served, from the failure rates of the elements.",
        options=(
            Option("mode", "Study", "choice", default="generation_adequacy",
                   choices=("generation_adequacy", "grid")),
            Option("generator_mttf_h", "Generators, mean time to failure", "number", "h", typical=1200.0, required=True, minimum=0.001),
            Option("generator_mttr_h", "Generators, mean time to repair", "number", "h", typical=50.0, required=True, minimum=0.001),
            Option("branch_mttf_h", "Branches, mean time to failure", "number", "h", typical=20000.0, required=True, minimum=0.001),
            Option("branch_mttr_h", "Branches, mean time to repair", "number", "h", typical=10.0, required=True, minimum=0.001),
            Option("samples", "Simulations", "integer", default=10000, minimum=100),
            Option("seed", "Random seed", "integer", default=1, minimum=0),
        ),
        summary=(Column("lole_h", "Expected hours of loss of load in a year", unit="h"),
                 Column("ens_mwh", "Expected energy not served in a year", unit="MWh"),
                 Column("lolf", "Expected losses of load in a year", unit="1")),
        curves=(Curves("convergence", "The estimate as the simulations go on", "Simulation", "1", "MWh"),),
    ),
    Routine(
        "cascade", "Cascading outages", "Security", ("veragrid",), ("network", "ratings"),
        "Trips what is overloaded after an outage, again and again, until nothing is.",
        options=(
            Option("outages", "First elements out", "keys", elements=UNIT_OR_BRANCH, required=True),
            Option("trip_loading_pct", "A branch trips at", "number", "%", default=100.0, minimum=1.0),
        ),
        summary=(Column("stages", "Stages", unit="1"), Column("load_lost_mw", "Load lost", unit="MW", alarm=True),
                 Column("islands", "Islands at the end", unit="1")),
        tables=(Table("trips", "What tripped", ("key",), (
            _key("Branch"), Column("stage", "Stage", unit="1"), Column("loading_pct", "Loading before", unit="%")),
            empty="The outage takes no branch to the loading it trips at."),),
    ),
    Routine(
        "nodal_capacity", "Hosting capacity", "Planning", ("veragrid",), ("network", "ratings"),
        "How much more generation or load each bus can take before a limit is met.",
        options=(
            Option("kind", "What is added", "choice", default="generation", choices=("generation", "load")),
            Option("buses", "Buses", "keys", elements=("bus",),
                   help="Left out, every bus. Each is an optimization of its own, so name some in a large network."),
            Option("together", "Add at all the buses together", "flag", default=False,
                   help="Off, each bus is taken by itself with nothing added at the others."),
        ),
        tables=(Table("buses", "Capacity", ("key",), (
            _key("Bus"), Column("capacity_mw", "Capacity", unit="MW"))),),
    ),
    Routine(
        "sigma", "Sigma analysis", "Voltage stability", ("veragrid",), ("network",),
        "How near each bus is to voltage collapse, from the holomorphic embedding.",
        summary=(Column("critical_key", "Nearest to collapse", "key"),),
        tables=(Table("buses", "Sigma", ("key",), (
            _key("Bus"), Column("sigma_re", "Sigma, real part", unit="1"),
            Column("sigma_im", "Sigma, imaginary part", unit="1"),
            Column("distance", "Distance to the limit", unit="1"))),),
    ),
    Routine(
        "harmonics", "Harmonic power flow", "Power quality", ("veragrid",),
        ("network", "machine-impedance"),
        "The harmonic voltages the given harmonic currents cause.",
        options=(
            Option("sources", "Harmonic currents", "rows", required=True,
                   from_case="A load that draws a fifth harmonic of 20 % of its current. Add a row for each other order.",
                   columns=(Cell("key", "Load", "key", elements=("load",)),
                            Cell("order", "Order", unit="1", typical=5.0,
                                  help="Above 1. 5, 7, 11 and 13 for a six-pulse converter."),
                            Cell("percent", "Percent of its fundamental current", unit="%",
                                  typical=20.0),
                            Cell("angle_deg", "Angle", unit="deg", typical=0.0,
                                  help="From the angle of the load's own current times the order, "
                                       "which is where a waveform of the same shape at every load "
                                       "has it."))),
            *_SEQUENCE_OPTIONS,
        ),
        tables=(
            Table("distortion", "Distortion", ("key",), (
                _key("Bus"), Column("thd_a_pct", "THD, phase a", unit="%"),
                Column("thd_b_pct", "THD, phase b", unit="%"), Column("thd_c_pct", "THD, phase c", unit="%"))),
            Table("voltages", "Harmonic voltages", ("key", "order"), (
                _key("Bus"), Column("order", "Order", unit="1"), Column("va_pct", "Phase a", unit="%"),
                Column("vb_pct", "Phase b", unit="%"), Column("vc_pct", "Phase c", unit="%"))),
        ),
    ),
    Routine(
        "emt", "Electromagnetic transients", "Dynamics", ("veragrid",), ("network", "every-impedance"),
        "The waveforms of the phases, at rest or through a three-phase fault. Meant for small systems: a "
        "network of a hundred buses or more takes many minutes and gigabytes of memory.",
        options=(
            Option("t_end", "End time", "number", "s", default=0.1, minimum=1e-4),
            Option("step", "Step", "number", "s", default=2e-5, minimum=1e-9),
            Option("fault_bus", "Faulted bus", "key", elements=("bus",), help="Left out, nothing acts."),
            Option("fault_start", "Fault at", "number", "s", default=0.02, minimum=0.0),
            Option("fault_end", "Cleared at", "number", "s", default=0.06, minimum=0.0),
            Option("record_buses", "Buses to record", "keys", elements=("bus",), help="Left out, every bus."),
            *_SEQUENCE_OPTIONS,
        ),
        summary=(Column("final_t", "Reached", unit="s"),),
        curves=(Curves("voltage", "Phase voltages", "Time", "s", "pu"),),
    ),
    Routine(
        "emt_eig", "Small-signal analysis of the EMT model", "Dynamics", ("veragrid",),
        ("network", "every-impedance"),
        "The modes of the network with its electromagnetic states.",
        options=_SEQUENCE_OPTIONS,
        summary=(Column("states", "States", unit="1"), Column("unstable", "Unstable modes", unit="1")),
        tables=(Table("modes", "Modes", ("mode",), (
            Column("mode", "Mode", unit="1"), Column("real", "Real part", unit="1/s"),
            Column("imag", "Imaginary part", unit="rad/s"), Column("frequency_hz", "Frequency", unit="Hz"),
            Column("damping_pct", "Damping", unit="%"))),),
    ),
    Routine(
        "inputs_analysis", "Balance of the case", "Data", ("veragrid",), ("network",),
        "Generation, load and their limits by area and zone, before anything is solved.",
        options=(Option("by", "Group by", "choice", default="area", choices=("area", "zone")),),
        tables=(Table("groups", "Groups", ("group",), (
            Column("group", "Group", "text"), Column("generation_mw", "Generation", unit="MW"),
            Column("load_mw", "Load", unit="MW"), Column("balance_mw", "Balance", unit="MW"),
            Column("p_min_mw", "Lowest generation", unit="MW"), Column("p_max_mw", "Highest generation", unit="MW"))),),
    ),
    Routine(
        "investments", "Investment evaluation", "Planning", ("veragrid",), ("network", "ratings"),
        "Which of the candidate lines are worth building, cost against overloads and losses.",
        options=(
            Option("candidates", "Candidate lines", "rows", required=True,
                   from_case=_SECOND_CIRCUITS, columns=_candidate_lines("r_pu", "b_pu")),
            Option("evaluations", "Most evaluations", "integer", default=100, minimum=1),
            *_VOLTAGE_LIMITS,
        ),
        summary=(Column("best", "Best combination", "text"),),
        tables=(Table("combinations", "Combinations", ("names",), (
            Column("names", "Built", "text"), Column("capex", "Cost", unit="M$"),
            Column("overload_score", "Overload score", unit="1"), Column("voltage_score", "Voltage score", unit="1"),
            Column("loss_mw", "Losses", unit="MW"), Column("total_score", "Total score", unit="1"))),),
    ),
    Routine(
        "sddp", "Multi-stage stochastic dispatch", "Operation", ("veragrid",), ("network", "costs"),
        "Dispatch over a horizon with storage, by stochastic dual dynamic programming.",
        options=(
            *_PROFILE_OPTIONS,
            Option("storage", "Storage", "rows", required=True,
                   from_case=_STORAGE_AT, columns=_STORAGE),
            Option("iterations", "Most iterations", "integer", default=20, minimum=1),
        ),
        summary=(Column("cost_usd", "Expected cost", unit="$"), Column("lower_bound_usd", "Lower bound", unit="$"),
                 Column("gap_pct", "Gap", unit="%"),
                 Column("cost_low_usd", "Expected cost, low end", unit="$"),
                 Column("cost_high_usd", "Expected cost, high end", unit="$"),
                 Column("not_served_mwh", "Load not served", unit="MWh")),
        curves=(Curves("dispatch", "Output of the units", "Time", "h", "MW"),
                Curves("energy", "Energy stored", "Time", "h", "MWh"),
                Curves("energy_value", "Worth of the energy stored", "Time", "h", "$/MWh")),
    ),
    Routine(
        "protection", "Overcurrent protection", "Faults", ("pandapower", "veragrid"),
        ("network", "machine-impedance"),
        "When each overcurrent relay trips for a three-phase fault at a bus.",
        options=(
            Option("relays", "Relays", "rows", required=True,
                   from_case=_RELAY_AT,
                   columns=(Cell("key", "Branch", "key", elements=BRANCH),
                            Cell("end", "Branch end", "text", choices=("from", "to"),
                                  typical="from"),
                            Cell("curve", "Curve", "text", typical="standard",
                                  choices=("standard", "very", "extremely")),
                            Cell("pickup_ka", "Pickup current", unit="kA"),
                            Cell("time_multiplier", "Time multiplier", unit="1", typical=0.1))),
            Option("fault_bus", "Faulted bus", "key", elements=("bus",), required=True),
        ),
        tables=(Table("relays", "Relays", ("key", "end"), (
            _key("Branch"), Column("end", "End", "text"), Column("current_ka", "Current", unit="kA"),
            Column("trips", "Trips", "flag"), Column("trip_time_s", "Trips after", unit="s"))),),
    ),
    Routine(
        "topology", "Network structure", "Data", ("pandapower", "veragrid"), ("network",),
        "The islands of the network, the branches that would split it and what feeds what.",
        summary=(Column("islands", "Islands", unit="1"), Column("bridges", "Branches that split it", unit="1")),
        tables=(
            Table("buses", "Buses", ("key",), (
                _key("Bus"), Column("island", "Island", unit="1"), Column("supplied", "Has a reference", "flag"),
                Column("branches", "Branches", unit="1"), Column("distance", "Branches to the reference", unit="1"))),
            Table("bridges", "Branches that split the network", ("key",), (
                _key("Branch"), Column("buses_cut_off", "Buses cut off", unit="1")),
                empty="There is no branch whose outage alone would split the network."),
        ),
    ),
    Routine(
        "diagnostic", "Case diagnosis", "Data", ("pandapower",), (),
        "What in the data is likely to be wrong or to keep the power flow from solving.",
        tables=(Table("findings", "Findings", ("check", "key"), (
            Column("check", "Check", "text"), _key(), Column("detail", "What was found", "text")),
            empty="No check of the data found anything that is likely to be wrong."),),
    ),
    Routine(
        "equivalent", "Network equivalent", "Data", ("pandapower", "veragrid"), ("network",),
        "Replaces the part of the network outside the chosen buses with a smaller one.",
        options=(
            Option("keep", "Buses to keep", "keys", elements=("bus",), required=True,
                   help="The reference buses have to be among them."),
            Option("method", "Equivalent", "choice", default="ward", choices=("ward",)),
        ),
        summary=(Column("buses_before", "Buses before", unit="1"), Column("buses_after", "Buses after", unit="1")),
        tables=(
            Table("branches", "Branches of the equivalent", ("from_key", "to_key"), (
                Column("from_key", "From", "key"), Column("to_key", "To", "key"),
                Column("r_pu", "R", unit="pu"), Column("x_pu", "X", unit="pu"))),
            Table("buses", "Kept buses", ("key",), (
                _key("Bus"), Column("p_mw", "Added load", unit="MW"), Column("q_mvar", "Added reactive load", unit="MVAr"),
                Column("v_pu", "Voltage", unit="pu"), Column("v_before_pu", "Voltage before", unit="pu"))),
            Table("generators", "Units moved to a kept bus", ("key",), (
                _key("Generator"), Column("bus", "Now at", "key"),
                Column("p_mw", "Output", unit="MW")), optional=True),
        ),
    ),
    Routine(
        "clustering", "Representative steps", "Data", ("veragrid",), ("network",),
        "Picks the steps of a load profile that stand for the rest, with their weights.",
        options=(*_PROFILE_OPTIONS, Option("points", "Steps to keep", "integer", typical=4, required=True, minimum=1)),
        tables=(Table("steps", "Steps kept", ("step",), (
            Column("step", "Step", unit="1"), Column("probability", "Weight", unit="1"),
            Column("load_mw", "Load", unit="MW"))),),
    ),
    Routine(
        "contingency_series", "Contingency analysis over time", "Security", ("pandapower", "veragrid"),
        ("network", "ratings"),
        "Takes the elements out one at a time at every step of a load profile.",
        options=(
            *_PROFILE_OPTIONS,
            Option("outages", "Elements to take out", "keys", elements=UNIT_OR_BRANCH,
                   help="Branches and generators. Left out, every branch in service."),
            Option("method", "Network model", "choice", default="dc", choices=("dc", "ac")),
            Option("loading_limit_pct", "Loading limit", "number", "%", default=100.0, minimum=1.0),
            Option("generation_follows", "Generators follow the load", "flag", default=True,
                   help="Off, the reference bus alone meets the change."),
        ),
        summary=(Column("steps", "Steps", unit="1"),
                 Column("steps_with_violations", "Steps past a limit", unit="1", alarm=True),
                 Column("not_solved", "Outages with no solution, over all steps", unit="1", alarm=True)),
        tables=(
            Table("steps", "Worst outage of each step", ("step",), (
                Column("step", "Step", unit="1"), Column("outage", "Taken out", "key"),
                Column("max_loading_pct", "Highest loading", unit="%"),
                Column("max_loading_key", "On", "key"),
                Column("violations", "Violations", unit="1", alarm=True))),
            Table("branches", "Highest loading of each branch", ("key",), (
                _key("Branch"), Column("max_loading_pct", "Highest loading", unit="%"),
                Column("outage", "With this out", "key"), Column("step", "At step", unit="1"),
                Column("times_over", "Times over the limit", unit="1"))),
        ),
        curves=(Curves("loading", "Highest loading of each branch over the outages", "Time", "h", "%"),),
    ),
    Routine(
        "opf_series", "Optimal power flow over time", "Operation", ("sienna", "pandapower", "veragrid"),
        ("network", "costs"),
        "The cheapest dispatch at every step of a load profile, with every unit running.",
        options=(
            *_PROFILE_OPTIONS,
            Option("network_model", "Network model", "choice", default="dc", choices=("dc", "ac")),
            *_AC_VOLTAGE_LIMITS,
        ),
        summary=(Column("cost_usd", "Cost", unit="$"),
                 Column("not_solved", "Steps with no solution", unit="1")),
        tables=(Table("steps", "Steps", ("step",), (
            Column("step", "Step", unit="1"), Column("solved", "Solved", "flag"),
            Column("load_mw", "Load", unit="MW"), Column("cost_usd_h", "Cost", unit="$/h"),
            Column("max_loading_pct", "Highest loading", unit="%"), Column("max_loading_key", "On", "key"))),),
        curves=(Curves("dispatch", "Output of the units", "Time", "h", "MW"),
                Curves("price", "Price at the buses", "Time", "h", "$/MWh")),
    ),
    Routine(
        "transfer_capacity_series", "Available transfer capacity over time", "Security", ("veragrid",),
        ("network", "ratings", "areas"),
        "The transfer capacity left between two areas at every step of a load profile.",
        options=(
            *_PROFILE_OPTIONS,
            *_AREA_OPTIONS,
            Option("consider_contingencies", "With one branch out", "flag", default=True),
        ),
        summary=(Column("lowest_mw", "Lowest capacity left", unit="MW"),
                 Column("lowest_step", "At step", unit="1")),
        tables=(Table("steps", "Steps", ("step",), (
            Column("step", "Step", unit="1"), Column("exchange_mw", "Exchange", unit="MW"),
            Column("capacity_mw", "Capacity left", unit="MW"),
            Column("limiting_key", "Limiting branch", "key"),
            Column("contingency_key", "With this one out", "key"))),),
        curves=(Curves("capacity", "Exchange and capacity left", "Time", "h", "MW"),),
    ),
    Routine(
        "optimal_transfer_capacity_series", "Optimal transfer capacity over time", "Security",
        ("veragrid",), ("network", "ratings", "areas"),
        "The most one area can send to another at every step of a load profile.",
        options=(
            *_PROFILE_OPTIONS,
            *_AREA_OPTIONS,
            Option("consider_contingencies", "With one branch out", "flag", default=False),
        ),
        summary=(Column("lowest_mw", "Lowest exchange", unit="MW"),
                 Column("lowest_step", "At step", unit="1"),
                 Column("not_solved", "Steps with no solution", unit="1")),
        tables=(Table("steps", "Steps", ("step",), (
            Column("step", "Step", unit="1"), Column("solved", "Solved", "flag"),
            Column("exchange_mw", "Highest exchange", unit="MW"),
            Column("limiting_key", "Limiting branch", "key"))),),
        curves=(Curves("dispatch", "Output of the units", "Time", "h", "MW"),),
    ),
    Routine(
        "pflow_3ph_series", "Three-phase power flow over time", "Power flow", ("pandapower", "veragrid"),
        ("network", "machine-impedance"),
        "A three-phase power flow at every step of a load profile.",
        options=(
            *_PROFILE_OPTIONS,
            Option("load_shares", "Load by phase", "rows", required=True,
                   help="The part of a load on each phase, which add up to 1. A load not listed is balanced.",
                   from_case="Every load, split evenly. Change the shares of the ones that are not.",
                   columns=_LOAD_SHARES),
            *_SEQUENCE_OPTIONS,
        ),
        summary=(Column("not_solved", "Steps with no solution", unit="1"),
                 Column("max_unbalance_pct", "Highest voltage unbalance (V2/V1)", unit="%"),
                 Column("energy_loss_mwh", "Energy lost", unit="MWh")),
        tables=(Table("steps", "Steps", ("step",), (
            Column("step", "Step", unit="1"), Column("solved", "Solved", "flag"),
            Column("loss_mw", "Losses", unit="MW"), Column("v_min_pu", "Lowest phase voltage", unit="pu"),
            Column("v_min_key", "At", "key"), Column("max_unbalance_pct", "V2/V1", unit="%"),
            Column("max_unbalance_key", "At", "key"))),),
        curves=(Curves("unbalance", "Voltage unbalance", "Time", "h", "%"),),
    ),
    Routine(
        "tap_control", "Power flow with tap changers", "Power flow", ("pandapower", "veragrid"),
        ("network",),
        "Moves the taps of the given transformers until each holds the voltage it is set to.",
        options=(
            Option("controls", "Tap changers", "rows", required=True,
                   from_case="A tap changer on a transformer, holding the bus on its side without a generator, or the one of lower voltage where neither has one.",
                   columns=(Cell("key", "Transformer", "key", elements=("transformer",)),
                            Cell("bus", "Bus it holds", "key", elements=("bus",)),
                            Cell("v_set_pu", "Voltage", unit="pu", typical=1.0),
                            Cell("band_pu", "Width of the band", unit="pu", typical=0.02,
                                  help="At least one step of the tap."),
                            Cell("step_pct", "Step of the ratio", unit="%", typical=1.25),
                            Cell("lowest", "Lowest position", unit="1", typical=-8,
                                  help="A whole number, 0 or less: 0 is the ratio of the case."),
                            Cell("highest", "Highest position", unit="1", typical=8,
                                  help="A whole number, 0 or more."))),
        ),
        summary=(Column("held", "Voltages held", unit="1"),
                 Column("at_limit", "Taps at their last position", unit="1")),
        tables=(
            Table("taps", "Taps", ("key",), (
                _key("Transformer"), Column("ratio_before", "Ratio before", unit="1"),
                Column("position", "Position", unit="1"), Column("ratio", "Ratio", unit="1"),
                Column("bus", "Bus", "key"), Column("v_before_pu", "Voltage before", unit="pu"),
                Column("v_pu", "Voltage", unit="pu"), Column("held", "Held", "flag"))),
            Table("buses", "Voltages", ("key",), (
                _key("Bus"), Column("v_pu", "Voltage", unit="pu"), Column("angle_deg", "Angle", unit="deg"))),
        ),
    ),
    Routine(
        "line_temperature", "Power flow with conductor temperature", "Power flow", ("pandapower",),
        ("network",),
        "The power flow with each line's resistance at the temperature its current heats it to.",
        options=(
            Option("lines", "Conductors", "rows", required=True,
                   help="With the weather model a line needs its length and the diameter of one conductor. "
                        "Conductors of a phase share its current: one where left out.",
                   from_case="A line with a length worked out from its reactance, at 0.4 ohm/km.",
                   columns=(Cell("key", "Line", "key", elements=("line",)),
                            Cell("r_ref_celsius", "R is given at", unit="°C", typical=20.0),
                            Cell("alpha", "Temperature coefficient", unit="1/K", typical=0.00403,
                                  help="0.00403 for aluminium."),
                            Cell("length_km", "Length", unit="km", help="Needed by the weather model.", required=False),
                            Cell("diameter_mm", "Conductor diameter", unit="mm", typical=28.0,
                                  help="Needed by the weather model.", required=False),
                            Cell("conductors", "Conductors of a phase", unit="1", typical=1, required=False),
                            Cell("heat_capacity_j_m_k", "Heat capacity of a conductor", unit="J/(m K)",
                                  help="Needed with a time since the current changed.", required=False),
                            Cell("start_celsius", "Temperature at the start", unit="°C",
                                  help="Needed with a time since the current changed.", required=False),
                            Cell("rated_rise_k", "Rise over the air at the rating", unit="K",
                                  help="Needed by the model of the rise at the rating.", required=False))),
            Option("air_celsius", "Air temperature", "number", "°C", typical=40.0, required=True, minimum=-80.0),
            Option("model", "Heating", "choice", default="weather", choices=("weather", "rated_rise"),
                   help="weather: the heat balance of the conductor in the wind and the sun. rated_rise: the "
                        "temperature over the air goes with the losses, from the rise at the rating."),
            Option("wind_m_s", "Wind speed", "number", "m/s", typical=0.61, minimum=0.0, help="Needed by the weather model.",
                   required_with=("model", ("weather",))),
            Option("wind_angle_deg", "Wind angle to the line", "number", "deg", typical=90.0, minimum=0.0, maximum=90.0,
                   help="Needed by the weather model.", required_with=("model", ("weather",))),
            Option("sun_w_m2", "Solar radiation", "number", "W/m2", typical=1000.0, minimum=0.0, help="Needed by the weather model.",
                   required_with=("model", ("weather",))),
            Option("absorptivity", "Part of the sunlight taken up", "number", "1", default=0.5, minimum=0.0,
                   maximum=1.0),
            Option("emissivity", "Emissivity", "number", "1", default=0.5, minimum=0.0, maximum=1.0),
            Option("after_s", "Time since the current changed", "number", "s", minimum=0.0,
                   help="Left out, the temperature a conductor settles at. It needs the heat capacity and the "
                        "temperature at the start of each line."),
        ),
        summary=(Column("loss_mw", "Losses", unit="MW"),
                 Column("loss_before_mw", "Losses at the case's resistances", unit="MW"),
                 Column("hottest_celsius", "Hottest line", unit="°C"),
                 Column("hottest_key", "Which", "key")),
        tables=(Table("lines", "Lines", ("key",), (
            _key("Line"), Column("celsius", "Temperature", unit="°C"),
            Column("r_pu", "Resistance", unit="pu"), Column("r_before_pu", "Resistance in the case", unit="pu"),
            Column("loss_mw", "Losses", unit="MW"))),),
    ),
    Routine(
        "ring_down", "Modes from a simulation", "Dynamics", ("veragrid",),
        ("network", "dynamics", "every-machine"),
        "Finds the oscillations in a simulated response by the matrix pencil method.",
        options=(
            Option("t_end", "End time", "number", "s", default=10.0, minimum=0.1),
            Option("load", "Load that steps", "key", elements=("load",), required=True),
            Option("load_step_pct", "Step of the load", "number", "%", default=2.0),
            Option("from_hz", "Lowest frequency", "number", "Hz", default=0.1, minimum=0.0),
            Option("to_hz", "Highest frequency", "number", "Hz", default=5.0, minimum=0.001),
            Option("load_model", "Loads in the simulation", "choice", default="as-case",
                   choices=("as-case", "impedance", "power")),
        ),
        summary=(Column("modes", "Modes found", unit="1"),
                 Column("least_damping_pct", "Least damping", unit="%")),
        tables=(Table("modes", "Modes", ("mode",), (
            Column("mode", "Mode", unit="1"), Column("real", "Real part", unit="1/s"),
            Column("imag", "Imaginary part", unit="rad/s"), Column("frequency_hz", "Frequency", unit="Hz"),
            Column("damping_pct", "Damping", unit="%"), Column("energy_pct", "Part of the signal", unit="%"))),),
    ),
    Routine(
        "protection_sequence", "Order of protection operations", "Faults", ("veragrid",),
        ("network", "machine-impedance"),
        "Which relays trip after a fault, when, and what the current is after each breaker opens.",
        options=(
            Option("relays", "Relays", "rows", required=True,
                   from_case=_RELAY_AT,
                   columns=(Cell("name", "Name", "text"),
                            Cell("branch", "Branch", "key", elements=BRANCH),
                            Cell("end", "Branch end", "text", choices=("from", "to"),
                                  typical="from"),
                            Cell("pickup_ka", "Pick-up current", unit="kA"),
                            Cell("time_dial", "Time dial", unit="1", typical=0.1,
                                  help="Needed by every curve but the definite time.", required=False),
                            Cell("curve", "Curve", "text", choices=SEQUENCE_CURVES,
                                  typical="IEC standard inverse"),
                            Cell("breaker_s", "Breaker time", unit="s", typical=0.06),
                            Cell("delay_s", "Delay, for a definite time", unit="s",
                                  help="Needed by the definite time, and by it alone.", required=False),
                            Cell("instantaneous_ka", "Trips at once from", unit="kA", required=False),
                            Cell("reset_s", "Disc back from full travel in", unit="s", required=False),
                            Cell("opens", "Opens another branch", "key", elements=BRANCH, required=False),
                            Cell("recloses", "Closes again, times (up to 4)", unit="1", required=False),
                            Cell("dead_time_s", "Open before it closes again", unit="s",
                                  help="Needed by a relay that closes again.", required=False),
                            Cell("reclaim_s", "Below pick-up until it counts anew", unit="s",
                                  help="Needed by a relay that closes again.", required=False)),
                   help="From the pick-up current on. What is left empty after the breaker time "
                        "the relay does not have."),
            Option("fault_bus", "Faulted bus", "key", elements=("bus",), required=True),
            Option("r_fault_pu", "Fault resistance", "number", "pu", default=0.0, minimum=0.0,
                   help="On the system base."),
            Option("x_fault_pu", "Fault reactance", "number", "pu", default=0.0, minimum=0.0,
                   help="On the system base."),
            Option("fault_clears_s", "Fault goes away at", "number", "s", minimum=0.0,
                   help="Left out, the fault stays until the breakers clear it."),
        ),
        summary=(Column("cleared", "Fault cleared", "flag"), Column("clearing_s", "Cleared at", unit="s"),
                 Column("trips", "Trips", unit="1")),
        tables=(Table("events", "Events", ("order",), (
            Column("order", "Order", unit="1"), Column("t_s", "Time", unit="s"),
            Column("relay", "Relay", "text"), Column("branch", "Branch", "key"),
            Column("event", "What happened", "text"),
            Column("current_ka", "Current of the relay", unit="kA"),
            Column("fault_ka", "Fault current after it", unit="kA"))),),
    ),
    Routine(
        "candidate_investments", "Candidates against overloads", "Planning", ("veragrid",),
        ("network", "ratings"),
        "Finds the overloads of the case and of one branch out, and what could be built to relieve them.",
        options=(
            Option("corridors", "Most branches to relieve", "integer", default=5, minimum=1),
            Option("max_injection_mw", "Largest new unit", "number", "MW", typical=100.0, required=True, minimum=0.0),
            Option("line_cost_per_mva", "New line", "number", "$/MVA", typical=100000.0, required=True, minimum=0.0),
            Option("generator_cost_per_mw", "New generation", "number", "$/MW", typical=1000000.0, required=True, minimum=0.0),
            Option("battery_cost_per_mwh", "New battery", "number", "$/MWh", typical=300000.0, required=True, minimum=0.0),
            Option("battery_hours", "Hours of a battery", "number", "h", typical=4.0, required=True, minimum=0.01),
        ),
        summary=(Column("overloads", "Overloads found", unit="1"),
                 Column("candidates", "Candidates", unit="1")),
        tables=(
            Table("overloads", "Overloads", ("key", "outage"), (
                _key("Branch"), Column("outage", "With this out", "key"),
                Column("loading_pct", "Loading", unit="%")),
                empty="No branch is over its rating, with all in service or with one branch out."),
            Table("candidates", "Candidates", ("name",), (
                Column("name", "Name", "text"), Column("kind", "What", "text"),
                Column("bus", "At bus", "key"), Column("to_bus", "To bus", "key"),
                Column("size", "Size (MW or MVA)"), Column("cost_usd", "Cost", unit="$"),
                Column("relieves", "Relieves", "key"),
                Column("overloads_left", "Overloads left", unit="1")),
                empty="There is no new line, unit or battery that would relieve an overload."),
        ),
    ),
    Routine(
        "conductor_choice", "Choice of conductors", "Planning", ("veragrid",), ("network", "ratings"),
        "Which conductor of a list each line should have, cost against overloads and losses.",
        options=(
            Option("conductors", "Conductors", "rows", required=True,
                   from_case="A light and a heavy conductor for each voltage the lines of the case have.",
                   columns=(Cell("name", "Name", "text"),
                            Cell("vn_kv", "For voltage", unit="kV"),
                            Cell("r_ohm_km", "R", unit="ohm/km", typical=0.08),
                            Cell("x_ohm_km", "X", unit="ohm/km", typical=0.4),
                            Cell("b_us_km", "B", unit="uS/km", typical=4.0),
                            Cell("rate_ka", "Rated current", unit="kA", typical=0.9),
                            Cell("cost_usd_km", "Cost", unit="$/km", typical=200000.0))),
            Option("lengths", "Line lengths", "rows", required=True,
                   from_case="A line with a length worked out from its reactance, at 0.4 ohm/km.",
                   columns=(Cell("key", "Line", "key", elements=("line",)),
                            Cell("km", "Length", unit="km"))),
            Option("loss_value_usd_mw", "Worth of losses", "number", "$/MW", default=0.0, minimum=0.0,
                   help="What a MW less of losses is worth in the cost, over the life of the line."),
            Option("evaluations", "Most evaluations", "integer", default=100, minimum=1),
        ),
        summary=(Column("capex_usd", "Cost of the best", unit="$"),
                 Column("loss_mw", "Losses of the best", unit="MW"),
                 Column("loss_before_mw", "Losses now", unit="MW")),
        tables=(
            Table("lines", "Best choice", ("key",), (
                _key("Line"), Column("conductor", "Conductor", "text"), Column("cost_usd", "Cost", unit="$"))),
            Table("choices", "Choices tried", ("choice",), (
                Column("choice", "Choice", unit="1"), Column("capex_usd", "Cost", unit="$"),
                Column("loss_mw", "Losses", unit="MW"), Column("overload_score", "Loading past the ratings, in all", unit="%"),
                Column("voltage_score", "Voltage past the limits, in all", unit="pu"))),
        ),
    ),
    Routine(
        "opf_aims", "Optimal power flow with another aim", "Operation", ("pandapower",),
        ("network", "limits"),
        "Sets the generators for the least losses, loading, voltage error or change of schedule.",
        options=(
            Option("aim", "Least", "choice", default="losses",
                   choices=("losses", "loading", "voltage_error", "redispatch", "cost")),
            Option("formulation", "Network equations", "choice", default="ac_polar",
                   choices=("ac_polar", "ac_rectangular", "dc", "dc_losses", "lpac", "soc", "qc"),
                   help="The relaxations (soc, qc) give a bound on the answer, not always a dispatch."),
            *_VOLTAGE_LIMITS,
            Option("v_target_pu", "Voltage to hold", "number", "pu", typical=1.0, minimum=0.0,
                   help="For the least voltage error. Left out, the set points of the case."),
        ),
        summary=(Column("objective", "Value of the aim"), Column("loss_mw", "Losses", unit="MW"),
                 Column("max_loading_pct", "Highest loading", unit="%")),
        tables=(
            Table("generators", "Dispatch", ("key",), (
                _key("Generator"), Column("p_mw", "Output", unit="MW"),
                Column("change_mw", "Change", unit="MW"),
                Column("q_mvar", "Reactive output", unit="MVAr"), AT_LIMIT)),
            Table("buses", "Voltages", ("key",), (
                _key("Bus"), Column("v_pu", "Voltage", unit="pu"), Column("angle_deg", "Angle", unit="deg"))),
            Table("branches", "Flows", ("key",), (
                _key("Branch"), Column("p_mw", "Active power", unit="MW"),
                Column("loading_pct", "Loading", unit="%"), AT_LIMIT)),
        ),
        requires=_PANDAPOWER_IN_JULIA,
    ),
    Routine(
        "switching", "Optimal transmission switching", "Operation", ("pandapower",),
        ("network", "ratings", "costs"),
        "Which branches to open so that the dispatch costs least.",
        options=(
            Option("switchable", "Branches that can open", "keys", elements=BRANCH, help="Left out, every branch in service."),
            Option("time_limit_s", "Longest search", "number", "s", default=60.0, minimum=1.0),
        ),
        summary=(Column("cost_usd_h", "Cost", unit="$/h"),
                 Column("cost_all_closed_usd_h", "Cost with none open", unit="$/h"),
                 Column("opened", "Branches opened", unit="1"), Column("proven", "Proven to be the best", "flag")),
        tables=(
            Table("branches", "Branches", ("key",), (
                _key("Branch"), Column("closed", "Closed", "flag"), Column("p_mw", "Active power", unit="MW"),
                Column("loading_pct", "Loading", unit="%"), AT_LIMIT)),
            Table("generators", "Dispatch", ("key",), (
                _key("Generator"), Column("p_mw", "Output", unit="MW"), AT_LIMIT)),
        ),
        requires=_PANDAPOWER_IN_JULIA,
    ),
    Routine(
        "expansion", "Transmission expansion", "Planning", ("pandapower",), ("network", "ratings", "limits"),
        "The cheapest of the candidate lines that lets the network serve its load.",
        options=(
            Option("candidates", "Candidate lines", "rows", required=True,
                   from_case=_SECOND_CIRCUITS, columns=_candidate_lines("rate_mva")),
            Option("max_angle_deg", "Largest angle across a branch", "number", "deg", default=60.0,
                   minimum=1.0, maximum=90.0,
                   help="For the candidates and for the branches the case has no such limit for."),
            Option("time_limit_s", "Longest search", "number", "s", default=60.0, minimum=1.0),
        ),
        summary=(Column("capex", "Cost", unit="M$"), Column("built", "Lines built", unit="1"),
                 Column("proven", "Proven to be the best", "flag")),
        tables=(
            Table("candidates", "Candidates", ("name",), (
                Column("name", "Name", "text"), Column("built", "Built", "flag"),
                Column("p_mw", "Active power", unit="MW"), Column("loading_pct", "Loading", unit="%"), AT_LIMIT)),
            Table("branches", "Flows", ("key",), (
                _key("Branch"), Column("p_mw", "Active power", unit="MW"),
                Column("loading_pct", "Loading", unit="%"), AT_LIMIT)),
        ),
        requires=_PANDAPOWER_IN_JULIA,
    ),
    Routine(
        "storage_dispatch", "Dispatch with storage", "Operation", ("pandapower",), ("network", "costs"),
        "The cheapest dispatch over a load profile when the given storage can move energy in time.",
        options=(
            *_PROFILE_OPTIONS,
            Option("storage", "Storage", "rows", required=True,
                   from_case=_STORAGE_AT, columns=_STORAGE),
            Option("time_limit_s", "Longest search", "number", "s", default=60.0, minimum=1.0),
        ),
        summary=(Column("cost_usd", "Cost", unit="$"),
                 Column("cost_without_usd", "Cost without the storage", unit="$")),
        tables=(Table("storage", "Storage", ("name", "step"), (
            Column("name", "Name", "text"), Column("step", "Step", unit="1"),
            Column("p_mw", "Output (negative when charging)", unit="MW"),
            Column("energy_mwh", "Energy held", unit="MWh"))),),
        curves=(Curves("dispatch", "Output of the units and the storage", "Time", "h", "MW"),),
        requires=_PANDAPOWER_IN_JULIA,
    ),
)

_BY_NAME = {item.routine: item for item in ROUTINES}


def routine(name: str) -> Routine:
    """The row of ``name``; an unknown one is refused by its name."""
    try:
        return _BY_NAME[name]
    except KeyError:
        raise ElementValidationError(f"there is no study {name!r}") from None


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _check_number(option: Option, value: Any) -> None:
    if not _finite(value) or (option.kind == "integer" and int(value) != value):
        kind = "a whole number" if option.kind == "integer" else "a number"
        raise ElementValidationError(f"{option.name} must be {kind}, got {value!r}")
    if option.minimum is not None and value < option.minimum:
        raise ElementValidationError(f"{option.name} must be {option.minimum:g} or more, got {value:g}")
    if option.maximum is not None and value > option.maximum:
        raise ElementValidationError(f"{option.name} must be {option.maximum:g} or less, got {value:g}")


def _row_text(option: Option) -> str:
    """What a row of ``option`` holds, for a refusal."""
    needed = ", ".join(column.name for column in option.columns if column.required)
    others = ", ".join(column.name for column in option.columns if not column.required)
    return f"a row holds {needed}" + (f", and can hold {others}" if others else "")


def _empty(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _check_rows(option: Option, value: Any) -> None:
    names = {column.name for column in option.columns}
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise ElementValidationError(f"{option.name} must be a list of rows; {_row_text(option)}")
    for place, row in enumerate(value, start=1):
        where = f"row {place} of {option.name}"
        unknown = sorted(set(row) - names)
        if unknown:
            raise ElementValidationError(
                f"{where} has {unknown[0]!r}, which is not a column of it; {_row_text(option)}"
            )
        for column in option.columns:
            cell = row.get(column.name)
            if _empty(cell):
                continue
            if column.kind == "number" and not _finite(cell):
                raise ElementValidationError(f"{column.name} in {where} must be a number, got {cell!r}")
            if column.kind in ("text", "key") and not isinstance(cell, str):
                raise ElementValidationError(f"{column.name} in {where} must be a text, got {cell!r}")
            if column.choices and cell not in column.choices:
                raise ElementValidationError(
                    f"{column.name} in {where} must be one of {', '.join(column.choices)}, got {cell!r}"
                )
        absent = [
            column.name for column in option.columns
            if column.required and _empty(row.get(column.name))
        ]
        if absent:
            raise ElementValidationError(f"{where} has no {', '.join(absent)}; {_row_text(option)}")


def _machines_without_power_factor(document: CaseDocument) -> str:
    missing = without_power_factor(document)
    if not missing:
        return ""
    more = f" and {len(missing) - 5} more" if len(missing) > 5 else ""
    return f"The case gives none for {', '.join(missing[:5])}{more}."


RATED_POWER_FACTOR = Option(
    "rated_power_factor",
    "Rated power factor of the machines",
    "number",
    minimum=0.01,
    maximum=1.0,
    help="IEC 60909 corrects a machine's impedance by it. Left out, each machine's largest "
    "active power over its rating, so it is needed where the case does not give both.",
    typical=0.85,
    required_for=lambda document: bool(without_power_factor(document)),
    case_help=_machines_without_power_factor,
)


def cost_pieces_option(default: int | None) -> Option:
    """How finely a linear program follows a quadratic cost; none as the default for a study that
    finds the least of the curves themselves."""
    return Option(
        "cost_pieces", "Straight pieces for each quadratic cost", "integer", default=default,
        minimum=1, maximum=1000,
        help="Where the solver is a linear one, a quadratic cost counts as so many of one width. "
        "More come closer to the least cost and take longer."
        + ("" if default else " Left out, the dispatch is that of the curves themselves."),
    )


#: What only one engine can be asked in a study, beside the options every engine of it takes.
STUDY_ENGINE_OPTIONS: dict[tuple[str, str], tuple[Option, ...]] = {
    ("pandapower", "unbalanced_fault"): (
        Option("method", "Method", "choice", default="iec_max",
               choices=("iec_max", "iec_min", "power_flow"),
               help="The largest or the smallest current of IEC 60909, or the fault on the voltages "
                    "of the power flow, with no factor of the standard."),
        replace(RATED_POWER_FACTOR, required_with=("method", ("iec_max", "iec_min"))),
        Option("conductor_end_temperature_c", "Conductors at the end of the fault", "number", "°C",
               minimum=20.0, typical=80.0, help="Needed for the smallest current.",
               required_with=("method", ("iec_min",))),
    ),
    ("pandapower", "protection"): (RATED_POWER_FACTOR,),
    ("sienna", "contingency"): (
        Option("solver", "Solver", "choice", default="newton",
               choices=("newton", "trust_region", "levenberg_marquardt", "robust_homotopy",
                        "gradient_descent"),
               help="Of the AC power flow. All of them solve the same equations."),
        Option("enforce_q_limits", "Hold generators to their reactive limits", "flag",
               default=False, help="With the AC network model."),
    ),
    ("veragrid", "equivalent"): (
        Option("reduction", "Way of reducing", "choice", default="ward",
               choices=("ward", "di_shi", "ptdf", "ptdf_projected"),
               help="ward adds branches and loads. di_shi adds them and moves the units to kept "
                    "buses. The two of ptdf keep the DC flows with injections alone."),
        Option("share_slack", "Share the imbalance", "flag", default=False,
               help="For ptdf_projected: every bus that holds a voltage takes a part of the "
                    "difference between generation and load, not the reference alone."),
    ),
    ("andes", "se"): (
        Option("estimator", "Estimator", "choice", default="least_squares",
               choices=("least_squares", "least_absolute"),
               help="least_absolute gives a bad measurement less of a say."),
        Option("flat_start", "Start from 1 pu", "flag", default=False,
               help="Off, it starts from the power flow of the case."),
    ),
    ("pandapower", "se"): (
        Option("estimator", "Estimator", "choice", default="least_squares",
               choices=("least_squares", "least_absolute", "huber", "quadratic_constant",
                        "quadratic_linear"),
               help="All but least_squares give a bad measurement less of a say. huber is the "
                    "Schweppe-Huber generalised M estimator, which goes through the measurements "
                    "three at a time and is slow past a few hundred of them."),
        Option("optimiser", "Optimiser", "choice", default="truncated_newton",
               choices=("truncated_newton", "newton_cg", "l_bfgs_b"),
               help="For the two quadratic estimators."),
        Option("break_point", "Break point of the estimator", "number", "1", default=3.0, minimum=0.01,
               help="For the last three estimators: the standard deviations from which a "
                    "difference counts for less."),
        Option("zero_injection", "Buses without a unit or a load", "choice", default="none",
               choices=("none", "measured", "exact"),
               help="measured adds an injection of zero with a deviation of 0.001 pu where the "
                    "injection is not measured; exact holds it at zero."),
        Option("flat_start", "Start from 1 pu", "flag", default=False,
               help="Off, it starts from the power flow of the case."),
    ),
    ("veragrid", "se"): (
        Option("solver", "Solver", "choice", default="newton",
               choices=("newton", "gauss_newton", "levenberg_marquardt"),
               help="Each ends at the same voltages. The last two take smaller steps, which "
                    "helps from a start far from the answer. No solver of VeraGrid takes "
                    "i_flow here: it reads the derivative of a current without its sign."),
        Option("hold_reference_voltage", "Hold the voltage of the reference buses", "flag",
               default=False, help="Off, it is estimated like any other; the angle is held "
                                   "either way."),
        Option("flat_start", "Start from 1 pu", "flag", default=False,
               help="Off, it starts from the power flow of the case."),
    ),
    ("veragrid", "opf_series"): (
        cost_pieces_option(None),
        Option("ramps", "Hold the ramp limits", "flag", default=False,
               help="Of the units, between the steps. For the DC network."),
        Option("losses", "Approximate the losses", "flag", default=False,
               help="For the DC network. A branch loses its flow times its resistance times its "
                    "rating: the loss at its rating, and too much below it."),
        Option("tolerance", "Tolerance", "number", "pu", minimum=1e-12, maximum=1e-2,
               help="For the AC network. Left out, the solver goes as near as it can "
                    "to the least cost."),
        Option("max_iterations", "Most iterations", "integer", default=200, minimum=1, maximum=10000,
               help="For the AC network."),
    ),
    ("sienna", "uc"): (cost_pieces_option(10),),
    ("sienna", "sim"): (cost_pieces_option(10),),
    ("veragrid", "uc"): (
        cost_pieces_option(10),
        Option("reserve_pct", "Spinning reserve", "number", "%", default=0.0, minimum=0.0,
               help="Of the load of a step, held by the running units below their limits."),
        Option("losses", "With losses", "flag", default=False,
               help="A DC branch loses its flow times its resistance times its rating: the loss "
                    "at its rating, and too much below it. A branch without a rating loses nothing."),
        Option("unserved_usd_mwh", "Price of load not served", "number", "$/MWh", minimum=0.0,
               help="Left out, it is ten times the dearest unit, and at least 1200."),
    ),
    ("veragrid", "sigma"): (
        Option("embedding", "Embedding", "choice", default="dpr", choices=("dpr", "classical"),
               help="dpr starts the series again on its way and follows remote voltage control; "
                    "classical is one series from the start."),
        Option("enforce_q_limits", "Hold generators to their reactive limits", "flag",
               default=False),
    ),
    ("veragrid", "sddp"): (
        cost_pieces_option(10),
        Option("scenarios", "Scenarios", "rows",
               help="What the load can turn out to be in a stage. Left out, it is the profile.",
               columns=(Cell("name", "Name", "text"),
                        Cell("probability", "Probability", unit="1", help="Those of all add up to 1."),
                        Cell("load_factor", "Load, times the profile", unit="pu", typical=1.0))),
        Option("scenario_steps", "Values of a scenario at a step", "rows",
               help="Multiplies one load, or the largest output of one unit, at one step of one "
                    "scenario, steps counted from 0. An empty key is every load.",
               columns=(Cell("scenario", "Scenario", "text"),
                        Cell("key", "Load or unit", "key", elements=("load", "generator"), required=False),
                        Cell("step", "Step", unit="1"),
                        Cell("factor", "Times", unit="pu"))),
        Option("transitions", "Chances from one stage to the next", "rows",
               help="Left out, a stage does not depend on the one before.",
               columns=(Cell("from_scenario", "From", "text"),
                        Cell("to_scenario", "To", "text"),
                        Cell("probability", "Probability", unit="1",
                              help="Those that lead on from one scenario add up to 1."))),
        Option("steps_per_stage", "Steps in a stage", "integer", "1", default=1, minimum=1,
               help="The scenario is known for a whole stage and unknown beyond it."),
        Option("network", "Network", "choice", default="dc", choices=("dc", "no_limits")),
        Option("ramps", "Hold the ramp rates", "flag", default=False,
               help="Between the steps of one stage; VeraGrid does not hold them from stage to stage."),
        Option("end_value_usd_mwh", "Worth of energy left at the end", "number", "$/MWh", minimum=0.0),
        Option("cyclic", "The horizon repeats", "flag", default=False,
               help="Energy left at the end is worth what it saves at the start."),
        Option("discount_factor", "Discount from stage to stage", "number", "pu", default=1.0, minimum=0.0,
               maximum=1.0),
        Option("risk_weight", "Weight of the worst cases", "number", "pu", default=0.0, minimum=0.0, maximum=1.0,
               help="0 is the expected cost, 1 the mean cost of the worst cases alone."),
        Option("risk_tail_pct", "Share taken as the worst cases", "number", "%", default=15.0,
               minimum=0.0001, maximum=100.0),
        Option("not_served_usd_mwh", "Cost of load not served", "number", "$/MWh", minimum=0.0,
               help="Left out, ten times what the dearest unit costs, and 1200 $/MWh at the least."),
        Option("overload_usd_mwh", "Cost of flow over a rating", "number", "$/MWh", minimum=0.0,
               help="Left out, a hundred times the cost of load not served, so that a rating is the last to give way."),
        Option("tolerance_pct", "Tolerance", "number", "%", default=0.1, minimum=0.0),
        Option("training_paths", "Paths in an iteration", "integer", "1", default=5, minimum=1),
        Option("policy_paths", "Paths the policy is tried on", "integer", "1", default=30, minimum=1),
        Option("cuts", "Cuts to keep", "choice", default="dominance", choices=("dominance", "level1")),
        Option("cuts_per_stage", "Cuts of a stage before some go", "integer", "1", default=100, minimum=1),
        Option("seed", "Seed of the draws", "integer", "1", default=42, minimum=0),
    ),
}


def check_options(
    item: Routine, given: Mapping[str, Any], engine: str | None = None
) -> dict[str, Any]:
    """``given`` checked against the study's options, and those ``engine`` alone takes,
    with the defaults filled in."""
    own = STUDY_ENGINE_OPTIONS.get((engine, item.routine), ()) if engine is not None else ()
    return check_values(item.label, (*item.options, *own), given)


def kinds_text(elements: tuple[ElementKind, ...]) -> str:
    """The kinds of element a key can name: ``a line or a transformer``."""
    return " or ".join(f"a {name}" for name in elements) or "an element"


_KIND_TEXT: dict[OptionKind, str] = {
    "number": "a number",
    "integer": "a whole number",
    "flag": "true or false",
    "text": "a text",
    "numbers": "a list of numbers",
}


def _needed_text(option: Option) -> str:
    """An option that was left out, with what it is, for a refusal."""
    if option.kind == "choice":
        what = f"one of {', '.join(option.choices)}"
    elif option.kind == "rows":
        what = f"a list of rows; {_row_text(option)}"
    elif option.kind == "key":
        what = f"the key of {kinds_text(option.elements)}"
    elif option.kind == "keys":
        what = f"a list of keys, each of {kinds_text(option.elements)}"
    else:
        what = _KIND_TEXT[option.kind]
    unit = f" in {option.unit}" if option.unit not in ("", "1") else ""
    return f"{option.name} ({option.label}: {what}{unit})"


def _is_required(option: Option, answer: Mapping[str, Any]) -> bool:
    """Whether a request has to give the option, whatever the case is.

    What only a case can settle (``required_for``) is the engine's to refuse, which has it.
    """
    if option.required or option.required_with is None or option.required_for is not None:
        return option.required
    other, values = option.required_with
    return answer.get(other) in values


def check_values(
    label: str, options: tuple[Option, ...], given: Mapping[str, Any]
) -> dict[str, Any]:
    """``given`` checked against ``options``, with the defaults filled in and null for what
    was left out. ``label`` is what the options belong to, for the refusal."""
    known = {option.name for option in options}
    unknown = sorted(set(given) - known)
    if unknown:
        raise ElementValidationError(
            f"{label} has no option {unknown[0]!r}; "
            + (f"its options are {', '.join(option.name for option in options)}" if options else "it takes none")
        )
    answer: dict[str, Any] = {}
    for option in options:
        value = given.get(option.name)
        if value is None:
            value = option.default
        if value is None:
            answer[option.name] = None
            continue
        if option.kind in ("number", "integer"):
            _check_number(option, value)
            value = int(value) if option.kind == "integer" else float(value)
        elif option.kind == "flag" and not isinstance(value, bool):
            raise ElementValidationError(f"{option.name} must be true or false, got {value!r}")
        elif option.kind == "choice" and value not in option.choices:
            raise ElementValidationError(f"{option.name} must be one of {', '.join(option.choices)}, got {value!r}")
        elif option.kind in ("text", "key") and not isinstance(value, str):
            raise ElementValidationError(f"{option.name} must be a text, got {value!r}")
        elif option.kind == "keys" and not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
            raise ElementValidationError(f"{option.name} must be a list of keys, got {value!r}")
        elif option.kind == "numbers":
            if not isinstance(value, list):
                raise ElementValidationError(f"{option.name} must be a list of numbers")
            steps = 24 * 60 // option.step_minutes if option.step_minutes else None
            if value and steps not in (None, len(value)):
                raise ElementValidationError(
                    f"{option.name} must hold {steps} values, one for each {option.step_minutes} "
                    f"minutes of the day, got {len(value)}"
                )
            for number in value:
                _check_number(option, number)
            value = [float(number) for number in value]
        elif option.kind == "rows":
            _check_rows(option, value)
            value = [
                {c.name: None if _empty(row.get(c.name)) else row[c.name] for c in option.columns}
                for row in value
            ]
        answer[option.name] = value
    absent = [
        option for option in options
        if _is_required(option, answer) and option.default is None and answer[option.name] in (None, [])
    ]
    if absent:
        raise ElementValidationError(
            f"{label} needs {'; '.join(_needed_text(option) for option in absent)}. "
            f"The case does not hold {'it' if len(absent) == 1 else 'them'}, so the request has to."
        )
    return answer


@dataclass
class Answer:
    """What a study answers, being filled in by an engine."""

    method: str
    converged: bool = True
    status: str = "solved"
    summary: dict[str, Any] = field(default_factory=dict)
    tables: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    curves: dict[str, dict[str, Any]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


#: Of the ``cpf`` study, where an engine goes along the curve in steps.
NOSE_NOTE = (
    "The curve ends at the last point the continuation found before the nose. The voltages fall "
    "ever faster towards it, so a loading that is right to 0.01 % can have a voltage 1 % off."
)


def _cell(column: Column, value: Any, where: str) -> Any:
    """A value as JSON has it. A number that is not finite is a value the study lacks."""
    if value is None:
        return None
    if hasattr(value, "item"):
        value = value.item()
    if column.kind == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise AndesAppError(f"{where} must be a number, got {value!r}")
        return value if math.isfinite(value) else None
    if column.kind == "flag":
        if not isinstance(value, bool):
            raise AndesAppError(f"{where} must be true or false, got {value!r}")
        return value
    if not isinstance(value, str):
        raise AndesAppError(f"{where} must be a text, got {value!r}")
    return value


def _cells(columns: Iterable[Column], row: Mapping[str, Any], where: str) -> dict[str, Any]:
    columns = tuple(columns)
    names = {column.name for column in columns if not isinstance(column, LimitColumn)}
    if set(row) != names:
        odd = sorted(set(row) ^ names)
        raise AndesAppError(f"{where} differs from its columns in {', '.join(odd)}")
    return {column.name: _cell(column, row.get(column.name), f"{where}.{column.name}") for column in columns}


def finish(item: Routine, answer: Answer) -> dict[str, Any]:
    """``answer`` held to the study's shape, ready for the wire.

    A study that did not converge has empty tables; one that did has all of them.
    """
    if set(answer.tables) - {table.name for table in item.tables}:
        raise AndesAppError(f"{item.routine} answered a table it does not declare")
    if set(answer.curves) - {curves.name for curves in item.curves}:
        raise AndesAppError(f"{item.routine} answered curves it does not declare")
    summary = {
        column.name: _cell(column, answer.summary.get(column.name), f"summary.{column.name}")
        for column in item.summary
    }
    tables: dict[str, list[dict[str, Any]]] = {}
    for table in item.tables:
        if answer.converged and table.name not in answer.tables and not table.optional:
            raise AndesAppError(f"{item.routine} left out its table {table.name}")
        rows = [_cells(table.columns, row, table.name) for row in answer.tables.get(table.name, [])]
        marks = [tuple(row[name] for name in table.by) for row in rows]
        if len(set(marks)) != len(marks):
            raise AndesAppError(f"{item.routine} has two rows of {table.name} for the same element")
        tables[table.name] = rows
    curves: dict[str, dict[str, Any]] = {}
    for declared in item.curves:
        if declared.name not in answer.curves:
            if answer.converged:
                raise AndesAppError(f"{item.routine} left out its curves {declared.name}")
            curves[declared.name] = {"x": [], "lines": {}}
            continue
        given = answer.curves[declared.name]
        number = Column(declared.name, declared.label)
        x = [_cell(number, value, f"{declared.name}.x") for value in given["x"]]
        lines = {
            str(name): [_cell(number, value, f"{declared.name}.{name}") for value in values]
            for name, values in given["lines"].items()
        }
        if any(len(values) != len(x) for values in lines.values()):
            raise AndesAppError(f"a curve of {declared.name} is not as long as its axis")
        curves[declared.name] = {"x": x, "lines": lines}
    return {
        "routine": item.routine,
        "method": answer.method,
        "converged": answer.converged,
        "status": answer.status,
        "summary": summary,
        "tables": tables,
        "curves": curves,
        "notes": list(dict.fromkeys(answer.notes)),
    }


def run_routine(engine: str, state: Any, args: Mapping[str, Any]) -> dict[str, Any]:
    """The worker op of every engine: ``{"routine", "options"}`` to a finished answer."""
    item = routine(str(args.get("routine")))
    if engine not in item.engines:
        raise ElementValidationError(f"{item.label} is not a study of {engine}")
    options = check_options(item, args.get("options") or {}, engine)
    module = import_module(f"tensa.engines.{engine}.routines.{item.routine}")
    answer = module.run(state, options)
    if not isinstance(answer, Answer):
        raise AndesAppError(f"{engine} answered {item.routine} in another shape")
    return finish(item, answer)


def _difference(
    rows: list[dict[str, Any]], label: str, unit: str, scale: float
) -> dict[str, Any] | None:
    """The largest and the RMS difference. ``scale`` is the largest value either answer has of
    the quantity, which says whether a difference is a rounding or a different answer."""
    compared = [row for row in rows if row["difference"] is not None]
    if not compared:
        return None
    worst = max(compared, key=lambda row: abs(row["difference"]))
    rms = math.sqrt(sum(row["difference"] ** 2 for row in compared) / len(compared))
    return {"label": label, "unit": unit, "largest": worst["difference"], "at": worst["at"],
            "rms": rms, "compared": len(compared), "scale": scale}


def _place(mark: tuple[Any, ...]) -> str:
    """The values that tell a row apart, without those it leaves empty (the end of a bus)."""
    return ", ".join(str(part) for part in mark if part not in (None, ""))


def _covered(
    item: Routine, reference: Mapping[str, Any], other: Mapping[str, Any], asked: float | None
) -> dict[str, Any] | None:
    """The least any curves over time cover of what was asked; ``None`` when all of it."""
    found: list[Covered] = []
    for declared in item.curves:
        if declared.x != "Time":
            continue
        left, right = reference["curves"][declared.name], other["curves"][declared.name]
        if declared.x_unit == "s":
            pairs = [
                ((left["x"], line), (right["x"], right["lines"][name]))
                for name, line in left["lines"].items() if name in right["lines"]
            ]
            part = covered_time(pairs, asked, declared.x_unit)
        else:
            part = covered_steps(left, right, declared.x_unit)
        if part is not None:
            found.append(part)
    return asdict(min(found, key=lambda part: part.until)) if found else None


#: Two costs this near each other, as a part of them, are the same least cost.
_ONE_COST = 1e-3
_OUTPUTS = ("units.p_mw", "curves.dispatch")
_PRICES = ("curves.price",)


def _before_the_numbers(
    reference: Mapping[str, Any], other: Mapping[str, Any], quantities: list[dict[str, Any]]
) -> list[str]:
    """Why two answers that are both right differ, for whoever reads how much they do."""
    notes = []
    faults = {IEC_60909_FAULT, POWER_FLOW_FAULT}
    mine, theirs = (faults & set(answer.get("notes") or ()) for answer in (reference, other))
    if mine and theirs and mine != theirs:
        notes.append(
            "The two follow different methods, so their currents are not meant to be equal. One has "
            "the voltage factor and the corrected impedances of IEC 60909, and the other puts the "
            "fault on the voltages of the power flow."
        )
    found = {row["quantity"]: row for row in quantities}
    cost = found.get("summary.cost_usd")

    def moved(names: tuple[str, ...]) -> bool:
        return any(abs(found[name]["largest"]) > _ONE_COST * found[name]["scale"] for name in names if name in found)

    if cost is not None and abs(cost["largest"]) <= _ONE_COST * cost["scale"]:
        if moved(_OUTPUTS):
            notes.append(
                "The two cost about the same, so the case has more than one plan at about the least cost "
                "and each engine gives one of them: units of one cost can stand in for each other."
            )
        elif moved(_PRICES):
            notes.append(ONE_PLAN_TWO_PRICES)
    return notes


def compare_answers(
    reference: Mapping[str, Any], other: Mapping[str, Any], asked_until: float | None = None
) -> dict[str, Any]:
    """``other`` minus ``reference``, value by value, for two answers of one study.

    Rows are matched by the columns that tell them apart. A row only one of them has, and
    a flag or a name the two give differently, is listed and never passed over. ``covered``
    says over how much of the run or of the profile the two were compared, when that is not
    all of it; ``asked_until`` is the end time that was asked for. ``notes`` is what to read
    before the numbers.
    """
    if reference["routine"] != other["routine"]:
        raise ElementValidationError("two answers of different studies cannot be compared")
    item = routine(str(reference["routine"]))
    quantities: list[dict[str, Any]] = []
    only: dict[str, list[str]] = {"reference": [], "other": []}
    disagreements: list[dict[str, Any]] = []

    def pair(name: str, column: Column, sides: list[tuple[str, Any, Any]]) -> None:
        if column.kind != "number":
            disagreements.extend(
                {"quantity": name, "at": at, "reference": a, "other": b} for at, a, b in sides if a != b
            )
            return
        disagreements.extend(
            {"quantity": name, "at": at, "reference": a, "other": b}
            for at, a, b in sides if (a is None) != (b is None)
        )
        found = _difference(
            [{"at": at, "difference": None if a is None or b is None else b - a} for at, a, b in sides],
            column.label, column.unit,
            max((abs(value) for _at, a, b in sides for value in (a, b) if value is not None), default=0.0),
        )
        if found is not None:
            quantities.append({"quantity": name, **found})

    for column in item.summary:
        pair(f"summary.{column.name}", column,
             [("", reference["summary"][column.name], other["summary"][column.name])])
    for table in item.tables:
        sides = [
            {tuple(row[name] for name in table.by): row for row in answer["tables"][table.name]}
            for answer in (reference, other)
        ]
        for side, mine, theirs in (("reference", sides[0], sides[1]), ("other", sides[1], sides[0])):
            only[side].extend(
                f"{table.name}: {_place(mark)}" for mark in mine if mark not in theirs
            )
        common = [mark for mark in sides[0] if mark in sides[1]]
        for column in table.columns:
            # Two outputs a rounding apart can lie on either side of what counts as at a limit.
            if column.name not in table.by and not isinstance(column, LimitColumn):
                pair(f"{table.name}.{column.name}", column, [
                    (_place(mark), sides[0][mark][column.name], sides[1][mark][column.name])
                    for mark in common
                ])
    for declared in item.curves:
        left, right = reference["curves"][declared.name], other["curves"][declared.name]
        for side, mine, theirs in (("reference", left, right), ("other", right, left)):
            only[side].extend(f"{declared.name}: {name}" for name in mine["lines"] if name not in theirs["lines"])
        pair(f"curves.{declared.name}", Column(declared.name, declared.label, unit=declared.unit), [
            (f"{name} at {x:g} {'' if declared.x_unit == '1' else declared.x_unit}".rstrip(), a, b)
            for name, line in left["lines"].items() if name in right["lines"]
            for x, a, b in _on_common_axis(left["x"], line, right["x"], right["lines"][name])
        ])
    return {
        "routine": item.routine, "quantities": quantities, "only": only, "disagreements": disagreements,
        "covered": _covered(item, reference, other, asked_until),
        "notes": _before_the_numbers(reference, other, quantities),
    }


def _on_common_axis(
    x: list[float], line: list[float | None], other_x: list[float], other: list[float | None]
) -> list[tuple[float, float | None, float | None]]:
    """The points of ``line`` with ``other`` read at the same place, where both have values.

    An axis that turns back (the lower half of a nose curve) is read up to where it turns.
    """
    points: list[tuple[float, float]] = []
    for place, value in zip(other_x, other, strict=True):
        if points and place <= points[-1][0]:
            break
        if value is not None:
            points.append((place, value))
    answer: list[tuple[float, float | None, float | None]] = []
    last = -math.inf
    index = 0
    for place, value in zip(x, line, strict=True):
        if place <= last:
            break
        last = place
        while index + 1 < len(points) and points[index + 1][0] < place:
            index += 1
        if value is None or not points or place < points[0][0] or place > points[-1][0]:
            continue
        if len(points) == 1 or place == points[index][0]:
            answer.append((place, value, points[index][1]))
            continue
        (x0, y0), (x1, y1) = points[index], points[index + 1]
        answer.append((place, value, y0 + (y1 - y0) * (place - x0) / (x1 - x0)))
    return answer


__all__ = [
    "ROUTINES",
    "Answer",
    "Column",
    "Curves",
    "LimitColumn",
    "Option",
    "Routine",
    "Table",
    "check_options",
    "check_values",
    "compare_answers",
    "finish",
    "routine",
    "run_routine",
]
