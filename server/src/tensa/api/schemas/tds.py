"""Time-domain simulation: the request, the traces and the controllers of a run, the
variables a run can record, and the abort."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from tensa.api.schemas.engine_choice import RanInAnEngine, RunsTheDynamics
from tensa.core.dae_vars import MAX_DAE_VARS
from tensa.core.stream import MAX_TRACE_VALUES
from tensa.core.tds_controllers import (
    MAX_CONTROLLERS,
    MAX_SAMPLE_VALUES,
    ControllerSpec,
)
from tensa.core.wrapper.tds import IntegratorName
from tensa.engines.sienna.ext import SiennaExtSpec


class TdsRunRequest(RunsTheDynamics):
    """Request body for ``POST /sessions/{id}/tds`` (batch mode).

    Streaming runs use the WebSocket at ``/ws/{session_id}`` and are started
    by its ``start_tds`` frame; this schema is the batch-only surface.
    """

    model_config = ConfigDict(extra="forbid")

    tf: float = Field(
        ...,
        description="Final simulation time, in seconds. Must be > 0.",
        gt=0.0,
    )
    h: float | None = Field(
        None,
        description=(
            "Integration step size, in seconds, applied as ANDES "
            "``TDS.config.tstep``. With the default ``trapezoidal`` "
            "integrator this is the fixed step, and so it is with ``backeuler``; "
            "``None`` keeps the ANDES default (1/30 s). The ``trap_adapt`` and "
            "``qndf`` integrators pick their own steps and ignore it; bound "
            "their steps with ``tds_config_overrides.max_step`` and "
            "``min_step`` instead."
        ),
        gt=0.0,
        allow_inf_nan=False,
    )
    load_model: Literal["impedance", "power", "as-case"] | None = Field(
        default=None,
        description=(
            "How loads behave in the run: ``impedance`` (the default), "
            "``power`` or ``as-case``. ANDES does ``impedance`` and refuses the other "
            "two with 422."
        ),
    )
    vars: list[Literal["bus_v", "gen_state", "gen_power", "line_flow", "load_pq"]] | None = Field(
        None,
        description=(
            "Optional selector for which variable groups appear as columns "
            "in each per-step Arrow record batch on the streaming path. "
            "``bus_v`` covers bus voltage magnitudes and angles; "
            "``gen_state`` adds generator rotor angle ``delta`` and per-"
            "unit speed ``omega`` for every member of the ANDES ``SynGen`` "
            "group (GENROU / GENCLS / PLBVFU1); ``gen_power`` adds their "
            "electrical ``Pe`` / ``Qe``; ``line_flow`` adds active and "
            "reactive power at each line's bus1 terminal; ``load_pq`` adds "
            "each PQ load's consumption. "
            "Unknown values are rejected with 422; an empty list is "
            "rejected with 422. The batch path (``POST /tds``) ignores "
            "this field at runtime: it returns the values of ``dae_vars`` "
            "instead, and accepts this field for symmetry with the WebSocket "
            "``start_tds`` config so generated clients can share one "
            "request shape. Defaults to ``[\"bus_v\", \"gen_state\"]`` when "
            "omitted on the streaming path."
        ),
        min_length=1,
    )
    dae_vars: list[str] | None = Field(
        None,
        max_length=MAX_DAE_VARS,
        description=(
            "ANDES variables to record, by the names ``dae.x_name`` and "
            "``dae.y_name`` give them (``omega GENROU 1``, ``vf GENROU 2``); "
            "``GET /sessions/{id}/dae-variables`` lists them. A batch run returns "
            "their values in ``traces``, at every step ANDES takes, with no "
            "scaling. A name that is not a variable of the loaded case is "
            "refused with 422 before anything runs. The streaming ``start_tds`` "
            "frame takes the same field and adds one column per name, named "
            "exactly so."
        ),
    )
    names: Literal["engine", "neutral"] = Field(
        "engine",
        description=(
            "How the series are named (spec section 6.5). ``engine`` (the "
            "default) is the names as the engine gives them, byte for byte "
            "what a request without the field answers. ``neutral`` names each "
            "series ``<quantity>|<key>`` (``voltage|bus:7``, "
            "``rotor_speed|gen:1-1``, a ``dae_vars`` variable "
            "``state|<key>#<variable>``), and a streamed run adds the "
            "relative quantities: ``angle_rel|<bus key>`` for every bus "
            "against the reference bus when ``bus_v`` is streamed, and "
            "``rotor_angle_rel|<unit key>`` for every machine, against the "
            "inertia-weighted mean, when ``gen_state`` is. A variable of a "
            "device the case has no key for keeps the name it was asked by. The "
            "names of Sienna and VeraGrid are neutral already, and the field "
            "changes nothing there. The streaming ``start_tds`` "
            "frame takes the same field."
        ),
    )
    integrator: IntegratorName = Field(
        "trapezoidal",
        description=(
            "DAE integrator. ``\"trapezoidal\"`` (default) is ANDES's "
            "fixed-step Implicit Trapezoidal Method "
            "(``ss.TDS.config.method = \"trapezoid\"``), stepping at ``h``. "
            "``\"backeuler\"`` is fixed-step backward Euler "
            "(``method = \"backeuler\"``), first order and so more damped, "
            "also stepping at ``h``. ``\"trap_adapt\"`` is the trapezoidal "
            "method with a variable step (``method = \"trap_adapt\"``) chosen "
            "from an estimate of the local error, one step against two half "
            "steps, held to ``rtol`` and ``atol``. ``\"qndf\"`` is the "
            "variable-order, variable-step QNDF (NDF) method "
            "(``method = \"qndf\"``). The two variable-step integrators run "
            "with ``fixt = 0``, ignore ``h`` and take ``rtol``, ``atol``, "
            "``max_step`` and ``min_step`` from ``tds_config_overrides`` (the "
            "Auto preset is ``rtol=1e-3, atol=1e-6, max_step=0.05``). Any "
            "integrator can follow any other on the same System except "
            "``qndf``, which keeps a history: after a run with another "
            "integrator it is refused with 422 until the case is reloaded."
        ),
    )
    controllers: list[ControllerSpec] | None = Field(
        None,
        max_length=MAX_CONTROLLERS,
        description=(
            "Controllers that act while the run goes: each reads the frequency "
            "once a sample ``period`` and sets the power of a battery or another "
            "distributed generation device, on top of the device's own "
            "set-point. Two kinds, picked by ``type``: ``droop`` (power in "
            "proportion to the frequency deviation beyond a dead band) and "
            "``ffr`` (a fixed power, once, for a set time when the frequency "
            "leaves a threshold or moves too fast). Powers are in MW, positive "
            "discharging, and frequencies in Hz. "
            "``GET /sessions/{id}/tds/controllers`` lists the devices that can be "
            "named. A controller that names a device the case does not have is "
            "refused with 422 before anything runs. What each did comes back in "
            "the result's ``controllers``; when the run ends the devices' inputs "
            "are as they were. A later run that names the same controllers and "
            "goes on from where this one stopped (a larger ``tf``) keeps their "
            "state, so an ``ffr`` that has fired does not fire again. After a "
            "reload or a restored snapshot they start afresh, and it can. The "
            "streaming ``start_tds`` frame takes the same field. Sweeps do not "
            "take controllers."
        ),
    )
    ext_sienna: SiennaExtSpec | None = Field(
        None,
        description=(
            "Sienna-native dynamic components for this run (spec section 6.2): "
            "``dynamic_branches`` marks branches to simulate dynamically "
            "(PSID's DynamicBranch) and ``inverters`` attaches a PSID inverter "
            "model from a published parameter set to a generator that has no "
            "dynamic record. A run in another engine refuses the field with 422, "
            "and the streaming ``start_tds`` frame has none. ``GET /engines`` lists "
            "the parameter sets under the Sienna engine's tds routine options."
        ),
    )
    tds_config_overrides: dict[str, float] | None = Field(
        None,
        description=(
            "Optional adaptive-integrator tolerance overrides. "
            "Supported keys are ``rtol`` (→ ``ss.TDS.config.reltol``), "
            "``atol`` (→ ``ss.TDS.config.abstol``), ``max_step`` (→ "
            "``ss.TDS.config.dtmax``) and ``min_step`` (→ "
            "``ss.TDS.config.dtmin_adapt``, the smallest step a variable-step "
            "integrator may shrink to), or the name of any ``ss.TDS.config`` "
            "field. An unknown key is refused with 422. So is a value that "
            "ANDES would take and then misbehave on: ``tstep`` must be "
            "finite and greater than 0, ``max_step`` (``dtmax``) and "
            "``min_step`` (``dtmin_adapt``) finite and not negative (0 lets "
            "ANDES choose), ``fixt`` 0 or 1, and every other value a finite "
            "number. The tolerances and the two bounds apply to "
            "``trap_adapt`` and ``qndf`` only: the fixed-step integrators "
            "ignore ``reltol/abstol`` and use ``h`` for stepping."
        ),
    )


class TdsTraceSeries(BaseModel):
    """One recorded ANDES variable of a batch run."""

    name: str = Field(..., description="The variable, named as in ``dae_vars``.")
    values: list[float | None] = Field(
        ...,
        description=(
            "Its value at each time in ``traces.t``, as ANDES stores it. ``null`` "
            "for a value that is not a number (a diverged step)."
        ),
    )


class TdsTraces(BaseModel):
    """The ANDES variables a batch run was asked to record (``dae_vars``)."""

    t: list[float] = Field(
        ..., description="Simulation time of each recorded step, in seconds."
    )
    variables: list[TdsTraceSeries] = Field(
        ..., description="One series per requested variable, in the order asked."
    )
    truncated: bool = Field(
        ...,
        description=(
            "``true`` when the run took more steps than a response holds "
            f"({MAX_TRACE_VALUES} values in all) and the later steps were left "
            "out. Raise ``h`` or ask for fewer variables."
        ),
    )


class TdsControllerTrace(BaseModel):
    """What one controller read and commanded at each of its samples."""

    t: list[float] = Field(
        ...,
        description=(
            "Simulation time of each sample, in seconds: the solved instant the "
            "controller read, from which its command applies."
        ),
    )
    frequency: list[float] = Field(
        ..., description="The frequency the controller read at each sample, in Hz."
    )
    command: list[float] = Field(
        ...,
        description=(
            "The power the controller commanded from each sample on, in MW, "
            "positive discharging: what it adds to the device's own set-point."
        ),
    )
    output: list[float | None] = Field(
        ...,
        description=(
            "The active power the device was delivering at each sample, in MW, "
            "its own set-point included. Where it stays below what the command "
            "asks for, the device is at one of its limits. ``null`` where the "
            "device has no such reading."
        ),
    )
    soc: list[float | None] = Field(
        ...,
        description=(
            "The device's state of charge at each sample, 0 to 1. ``null`` for a "
            "device without one (a ``PVD1``)."
        ),
    )
    truncated: bool = Field(
        ...,
        description=(
            "``true`` when the run took more samples than a response holds "
            f"({MAX_SAMPLE_VALUES} values over all controllers) and the later "
            "ones were left out. Raise ``period``."
        ),
    )


class TdsControllerResult(BaseModel):
    """What one controller of a TDS run did."""

    type: Literal["droop", "ffr"] = Field(..., description="The kind of controller.")
    model: str = Field(..., description="ANDES model of the device it commanded.")
    idx: int | str = Field(..., description="The device's idx, as the case holds it.")
    samples: int = Field(
        ..., ge=0, description="How many times it read the frequency in this run."
    )
    first_action_t: float | None = Field(
        default=None,
        description=(
            "Simulation time, in seconds, of the first sample at which it commanded "
            "a power: for an ``ffr``, when it triggered. ``null`` if it never did."
        ),
    )
    released_t: float | None = Field(
        default=None,
        description=(
            "Simulation time, in seconds, at which an ``ffr`` let go after its "
            "hold. ``null`` for a ``droop``, and for an ``ffr`` that did not "
            "trigger or was still holding when the run ended."
        ),
    )
    peak_command: float = Field(
        ..., description="Its command of the largest magnitude, in MW, with its sign."
    )
    final_command: float = Field(
        ..., description="Its command when the run ended, in MW."
    )
    trace: TdsControllerTrace | None = Field(
        default=None,
        description=(
            "Its samples. Returned by a batch run; ``null`` in a stream's ``done`` "
            "frame, where the device's variables are streamed instead."
        ),
    )


class TdsBatchResult(RanInAnEngine):
    """Result of a batch TDS run (post-completion delivery).

    Streaming TDS uses a different code path (the WebSocket at
    ``/ws/{session_id}``) that emits Arrow IPC frames per integration step.
    Batch mode blocks until completion and returns a summary; the per-step
    state values are NOT returned in batch mode unless the request names
    ``dae_vars``, whose values come back in ``traces`` (use streaming mode for
    the five variable groups).
    """

    run_id: str = Field(
        ..., description="Server-generated identifier for this TDS run."
    )
    converged: bool = Field(
        ...,
        description=(
            "``true`` if TDS completed without becoming ``busted``. "
            "Numerical instability (e.g., a fault that doesn't clear) "
            "surfaces as ``converged: false`` with ``final_t`` < ``tf``."
        ),
    )
    final_t: float = Field(
        ..., description="Last simulation time reached, in seconds."
    )
    message: str | None = Field(
        default=None,
        description=(
            "Why the run ended before its end time, where that is known: the machines of one "
            "network fell out of step, for one."
        ),
    )
    callpert_count: int = Field(
        ...,
        description=(
            "Number of times the per-step ``TDS.callpert`` hook fired during "
            "the run. Useful as a sanity check that streaming is wired. 0 for an "
            "engine without such a hook."
        ),
    )
    integrator: IntegratorName | Literal["ida"] | None = Field(
        default=None,
        description=(
            "The integrator the run used. ANDES answers the one the request named "
            "(the default ``trapezoidal`` when it named none), Sienna ``ida``, "
            "Sundials' IDA on the residual model, and VeraGrid ``trapezoidal``."
        ),
    )
    job_id: str | None = Field(
        default=None,
        description=(
            "Job-registry id mirroring this TDS run. Additive "
            "and IDENTICAL to ``run_id`` — the two fields alias the same value, "
            "with ``run_id`` preserved for backward compatibility. "
            "``GET /sessions/{id}/jobs/{job_id}`` returns the matching "
            "``JobRecord`` (kind ``tds-batch``). ``null`` only on legacy "
            "responses synthesised outside the job lifecycle."
        ),
    )
    traces: TdsTraces | None = Field(
        default=None,
        description=(
            "The recorded series, every step of the run. ANDES answers the values "
            "of the request's ``dae_vars`` (``null`` when the request named none); "
            "Sienna and VeraGrid answer the buses and the machines "
            "under neutral names (``voltage|bus:7``, ``rotor_speed|gen:1-1``)."
        ),
    )
    post: TdsTraces | None = Field(
        default=None,
        description=(
            "Series read from the engine's own results after the run, on their "
            "own time base, which can hold an instant twice at a disturbance: "
            "Sienna answers each generating unit's electrical power "
            "(``p|gen:1-1`` in MW, ``q|gen:1-1`` in MVAr). ``null`` for the "
            "other engines and when none could be read."
        ),
    )
    notes: list[str] = Field(
        default_factory=list,
        description="What the engine has to say of the run, in sentences for a user.",
    )
    controllers: list[TdsControllerResult] | None = Field(
        default=None,
        description=(
            "What each of the request's ``controllers`` did, in the order asked, "
            "with its samples. ``null`` when the request named none."
        ),
    )


class TdsControllerVariables(BaseModel):
    """The ANDES variables that show a controller at work on one device: names
    to put in a run's ``dae_vars``."""

    command: str = Field(
        ...,
        description=(
            "The external power signal as the device receives it (``Pext``), per "
            "unit of the system base: what the controllers on it command."
        ),
    )
    frequency: str = Field(
        ..., description="The frequency the device measures at its bus (``fHz``), in Hz."
    )
    active_current: str = Field(
        ...,
        description=(
            "The device's active current (``Ipout_y``), per unit of the system "
            "base; times the bus voltage it is the active power delivered."
        ),
    )
    soc: str | None = Field(
        default=None,
        description="The device's state of charge (``pIG_y``); ``null`` for a model without one.",
    )


class TdsControllerTarget(BaseModel):
    """One device of the loaded case a controller can command."""

    model: str = Field(..., description="The device's ANDES model.")
    idx: int | str = Field(..., description="The device's idx.")
    name: str = Field(..., description="The device's name in the case.")
    bus: int | str | None = Field(default=None, description="Idx of the bus it is on.")
    in_service: bool = Field(
        ..., description="``false`` for a device that is switched off: commands do nothing to it."
    )
    p_limit: float | None = Field(
        default=None,
        description=(
            "The most active power the device delivers, in MW: the smaller of "
            "its power limit ``pmx`` and its current limit ``ialim`` (the power "
            "that current carries at rated voltage). A command beyond it is not "
            "delivered, and a ``droop`` that names no ``p_max`` is limited to "
            "it. ``null`` where the model has neither."
        ),
    )
    fn: float | None = Field(
        default=None,
        description="The device's nominal frequency, in Hz: what a ``bus`` reading deviates from.",
    )
    variables: TdsControllerVariables = Field(
        ..., description="ANDES variables to record to see the controller at work."
    )


class TdsControllerCatalogue(RanInAnEngine):
    """The controllers a TDS run takes, for the loaded case."""

    types: list[Literal["droop", "ffr"]] = Field(
        ..., description="The kinds of controller: the values ``type`` takes."
    )
    coi_available: bool = Field(
        ...,
        description=(
            "``true`` when the case has a synchronous machine, which the "
            "centre-of-inertia frequency (``frequency: \"coi\"``) is read from. "
            "Without one a controller has to read its own ``bus``."
        ),
    )
    freq_hz: float | None = Field(
        default=None,
        description=(
            "The system's nominal frequency, in Hz: what a ``coi`` reading "
            "deviates from. ``null`` with no case loaded."
        ),
    )
    base_mva: float | None = Field(
        default=None,
        description="The system MVA base. ``null`` with no case loaded.",
    )
    targets: list[TdsControllerTarget] = Field(
        ...,
        description=(
            "The devices a controller can command: those of ANDES's distributed "
            "generation models (``ESD1``, ``PVD1``, ``EV1``, ``EV2``). Empty when "
            "the case has none, and with no case loaded."
        ),
    )


class DaeVariableInfo(BaseModel):
    """One ANDES variable of one device of the loaded case."""

    name: str = Field(
        ...,
        description=(
            "``<variable> <Model> <idx>`` as ANDES spells it in ``dae.x_name`` / "
            "``dae.y_name`` (``omega GENROU 1``): what ``dae_vars`` asks for it by, "
            "and the name of its column in a stream."
        ),
    )
    kind: Literal["x", "y"] = Field(
        ...,
        description="``x`` for a state variable, ``y`` for an algebraic one.",
    )
    model: str = Field(..., description="ANDES model the device belongs to.")
    var: str = Field(..., description="The variable's name within the model.")
    idx: int | str = Field(..., description="The device's idx.")
    unit: str | None = Field(
        default=None, description="ANDES's unit for the variable; ``null`` where it gives none."
    )
    info: str | None = Field(
        default=None,
        description="ANDES's description of the variable; ``null`` where it gives none.",
    )


class DaeVariableList(RanInAnEngine):
    """A page of the ANDES variables of the loaded case."""

    total: int = Field(
        ..., ge=0, description="How many variables match the filters, across all pages."
    )
    items: list[DaeVariableInfo] = Field(
        ..., description="The requested page, in the models' own order."
    )


class TdsInitRequest(RunsTheDynamics):
    """Request body for ``POST /sessions/{id}/tds/init``."""

    model_config = ConfigDict(extra="forbid")

    test_init: bool = Field(
        True,
        description=(
            "Whether ANDES checks the initialisation residuals against "
            "``TDS.config.tol``, gives its verdict in ``test_ok`` and logs the "
            "clamped limits and mismatched equations to the session messages "
            "when the check fails. ``false`` initialises without the check: "
            "``test_ok`` is then ``null``, and ``clamped`` and ``residuals`` "
            "still list what the System shows. Applies to this call only; the "
            "case's own setting is put back."
        ),
    )


class TdsInitClamp(BaseModel):
    """One variable clamped at a limit during TDS initialisation."""

    model: str = Field(..., description="ANDES model of the clamped variable.")
    idx: str = Field(..., description="Idx of the device, as a string.")
    var: str = Field(..., description="The clamped variable's name within the model.")
    limit_name: str = Field(..., description="The name of the limit parameter.")
    limit_val: float = Field(..., description="The limit's value.")
    unconstr: float = Field(
        ..., description="The unconstrained value ANDES computed for the variable."
    )


class TdsInitResidual(BaseModel):
    """One equation with a non-zero residual after TDS initialisation."""

    name: str = Field(..., description="The variable's ``dae.xy_name`` name.")
    mismatch: float | None = Field(
        ...,
        description="The equation's residual; ``null`` when the residual is NaN.",
    )
    equation: str = Field(
        ...,
        description="ANDES's equation string, empty where the model gives none.",
    )


class TdsInitResult(RanInAnEngine):
    """Result of ``POST /sessions/{id}/tds/init``."""

    initialized: bool = Field(
        ...,
        description=(
            "``true`` means the System is ready for a time-domain run and a "
            "later ``POST /tds`` (or a streamed run) continues from this "
            "initialisation, with the integrator it names (QNDF included): its "
            "record starts at the first step rather than at 0 s, and it is "
            "reported as not converged when ``test_ok`` is ``false``. With a "
            "fixed step it solves the steps a run from scratch does; the two "
            "variable-step integrators choose other steps before the first "
            "event, and the same steps after it."
        ),
    )
    test_ok: bool | None = Field(
        default=None,
        description=(
            "``null`` when the request's ``test_init`` was false and ANDES did "
            "not check (it does not mean the case initialised cleanly: read "
            "``residuals``); otherwise the verdict of ANDES's residual test. "
            "``false`` means initialisation residuals reach ``TDS.config.tol`` "
            "or are NaN, and the two lists name the causes (clamped variables) "
            "and the effects (equations with nonzero residuals), the same "
            "tables ANDES logs."
        ),
    )
    test_init: bool = Field(
        ...,
        description="The ``test_init`` setting the call used, as the pflow result's ``settings`` does.",
    )
    n_states: int = Field(..., description="Number of state variables (``dae.n``).")
    n_algeb: int = Field(..., description="Number of algebraic variables (``dae.m``).")
    max_residual: float = Field(
        ...,
        description=(
            "The largest absolute initialisation residual that is a number, over "
            "the equations ANDES checks; 0 when there are none."
        ),
    )
    nan_residuals: int = Field(
        ..., description="How many initialisation residuals are NaN."
    )
    clamped: list[TdsInitClamp] = Field(
        default_factory=list,
        description=(
            "Variables clamped at limits during initialisation, read from the "
            "limiters whether or not the test ran. A clamp can stand on a case "
            "that passes the test. Empty when nothing clamped."
        ),
    )
    residuals: list[TdsInitResidual] = Field(
        default_factory=list,
        description=(
            "Equations whose initialisation residual reaches ``TDS.config.tol`` "
            "or is NaN, by the rule of ANDES's test, listed whether or not the "
            "test ran. Empty when the case initialised to a steady state."
        ),
    )
    diagnostics_truncated: bool = Field(
        ...,
        description=(
            "``true`` when ``clamped`` or ``residuals`` was cut at 500 rows; "
            "when the test ran and failed, the full tables are in the session "
            "messages."
        ),
    )


class AbortResponse(BaseModel):
    """Response body for ``POST /sessions/{id}/abort``.

    The endpoint is fire-and-forget at the wire level — it sets the session's
    abort event and returns immediately. The actual TDS exit happens
    cooperatively at the next ``callpert`` tick on the worker (typically
    within a few milliseconds for IEEE 14, longer for larger cases). The
    streaming WebSocket emits the terminal ``done`` message with
    ``final_t < tf`` once the integration loop exits.

    There is no ``aborted`` flag on the WS ``done`` payload — the UI infers
    user-initiated abort from local state (it set the abort itself) vs.
    numerical instability (a ``done`` with ``final_t < tf`` arrived without
    a local abort).
    """

    model_config = ConfigDict(extra="forbid")

    aborted: Literal[True] = Field(
        True,
        description=(
            "Always ``true`` on a successful response. The signal has been "
            "delivered to the worker; the actual TDS exit is cooperative "
            "and lands on the next per-step ``callpert`` tick. No-op when "
            "no TDS is currently running on the session (the abort event "
            "is set but never consumed)."
        ),
    )
