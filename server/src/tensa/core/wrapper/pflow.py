"""Power flow."""

from __future__ import annotations

import contextlib
import io
import logging
import math
from collections.abc import Callable, Iterator, Mapping
from typing import TYPE_CHECKING, Any

from tensa.core.case_files import Solution
from tensa.core.cpf_options import generators_past_limits
from tensa.core.errors import AndesAppError, NoOperatingPointError, RunOutdatedError
from tensa.core.messages import NOTICE_LOGGER
from tensa.core.pflow_options import (
    FIXED_Q,
    PflowSettings,
    pflow_options_applied,
    validate_pflow_options,
)
from tensa.core.wrapper.base import WrapperBase
from tensa.core.wrapper.pflow_extract import (
    _bus_solution,
    _extract_generator_outputs,
    _extract_line_flows,
    _extract_load_consumption,
    _summarize_pflow,
)
from tensa.core.wrapper.results import PflowResult
from tensa.engines.andes.loads import solve_with_voltage_loads
from tensa.engines.ops import ENGINE_LABELS
from tensa.engines.starting import COLLAPSED_PU, started_again, starting_voltages

if TYPE_CHECKING:
    from andes.system import System

    from tensa.engines.language.held import HeldCase

_log = logging.getLogger(NOTICE_LOGGER)
_debug = logging.getLogger(__name__)


def _is_nk_failure(exc: Exception) -> bool:
    """Whether ``exc`` is how ANDES 2.0.0's ``PFlow.run`` ends a Newton-Krylov
    run that did not converge: SciPy's ``NoConvergence``, or the ``IndexError``
    of ``mis[-2]`` on the one-entry list the run leaves."""
    from scipy.optimize import NoConvergence  # type: ignore[import-untyped]

    return isinstance(exc, IndexError | NoConvergence)


def _residual(ss: System) -> float:
    """The largest absolute element of the residual ANDES holds, the measure
    ``PFlow._max_mis`` gives the Newton loop; one that is not finite is
    reported as it is, as the Newton loop's would be."""
    import numpy as np

    values = np.concatenate(
        (np.ravel(np.asarray(ss.dae.f, dtype=float)), np.ravel(np.asarray(ss.dae.g, dtype=float)))
    )
    return float(np.max(np.abs(values))) if values.size else 0.0


def _hold_past_limits(ss: System) -> bool:
    """Set the limiter flags of every generator the solution leaves past a
    reactive limit while limits are enforced; whether there was one."""
    held = False
    for past in generators_past_limits(ss):
        model = getattr(ss, past.model)
        limiter = model.qlim
        if not bool(limiter.enable):
            continue
        at = model.idx2uid(past.idx)
        flags = ("zu", "qu") if past.limit == "qmax" else ("zl", "ql")
        for flag in flags:
            getattr(limiter, flag)[at] = 1.0
        limiter.zi[at] = 0.0
        held = True
    return held


def solution_of(ss: System, held: HeldCase) -> Solution | None:
    """The power flow ``ss`` stands at, by the keys of the case it was made of; ``None`` where it
    stands at none. After a time-domain run a System is at the end of it, and its static
    generators have given way to the machines."""
    from tensa.core.case_files import Solution
    from tensa.engines.andes.case_doc import at_power_flow
    from tensa.engines.andes.stand_ins import stand_ins

    if not at_power_flow(ss):
        return None
    base = float(ss.config.mva)
    models = ss.models
    here = {**held.handles, **stand_ins(held.document, held.handles)}
    keys = {(name, str(idx)): key for key, (name, idx) in here.items()}

    def by_key(names: tuple[str, ...], first: str, second: str) -> dict[str, tuple[Any, Any]]:
        values = {
            (name, str(idx)): (one, other)
            for name in names
            if models[name].n
            for idx, on, one, other in zip(
                models[name].idx.v,
                models[name].u.v,
                getattr(models[name], first).v,
                getattr(models[name], second).v,
                strict=True,
            )
            if on or name == "Bus"
        }
        return {keys[handle]: pair for handle, pair in values.items() if handle in keys}

    return Solution(
        volts={
            key: (float(v), math.degrees(float(a)))
            for key, (v, a) in by_key(("Bus",), "v", "a").items()
        },
        output={
            key: (float(p) * base, float(q) * base)
            for key, (p, q) in by_key(("PV", "Slack"), "p", "q").items()
        },
        blocks={
            key: (float(g) * base, float(b) * base)
            for key, (g, b) in by_key(("ShuntSw",), "geff", "beff").items()
        },
    )


def solve_pflow(ss: System, method: str = "NR") -> None:
    """Run `ss.PFlow` with the settings already applied, `method` being the
    one in effect, until no generator is past a limit that is enforced.

    ANDES looks at the limits from the third iteration on and once the mismatch
    is under 0.01 pu, so a run that converges before that (a small or lightly
    loaded network) ends with a generator past one and calls it converged. Such
    a generator is held at the limit here and the power flow solved again; the
    limiter lets go of none, so this ends. A load that varies with the voltage draws what it
    does at the one found (`tensa.engines.andes.loads`).
    """
    settled = solve_with_voltage_loads(ss, lambda: _solve_within_limits(ss, method))
    if not settled:
        ss.PFlow.converged = False
        _log.warning(
            "the power flow did not settle: the loads that vary with the voltage keep changing "
            "with it"
        )


def _lowest(ss: System) -> float:
    """The lowest voltage of the buses in service, in per unit; -1 with no solution."""
    if not bool(getattr(ss.PFlow, "converged", False)):
        return -1.0
    volts = [float(v) for v, on in zip(ss.Bus.v.v, ss.Bus.u.v, strict=True) if on]
    return min(volts, default=1.0)


def _start_at(ss: System, held: HeldCase, starts: Mapping[int, tuple[float, float]]) -> None:
    """Have the power flow of ``ss`` start at ``starts``, by the numbers of the buses.

    ANDES starts a bus with a ``PV`` at the ``v0`` of that device. One that gives its reactive
    power and holds no voltage has none of the case's, so it takes that of its bus."""
    magnitudes: dict[int | str, float] = {}
    for number, (magnitude, angle) in starts.items():
        idx = held.idx_of_bus[number]
        at = ss.Bus.idx2uid(idx)
        ss.Bus.v0.v[at], ss.Bus.a0.v[at] = magnitude, math.radians(angle)
        magnitudes[idx] = magnitude
    for name, idx in getattr(ss, FIXED_Q, {}):
        model = ss.models[name]
        at = model.idx2uid(idx)
        model.v0.v[at] = magnitudes[model.bus.v[at]]


@contextlib.contextmanager
def _saying_no_error(asked: bool) -> Iterator[None]:
    """With ``asked``, without the errors of ANDES's power flow in the messages."""
    logger = logging.getLogger("andes.routines.pflow")

    def not_an_error(record: logging.LogRecord) -> bool:
        return record.levelno < logging.ERROR

    if asked:
        logger.addFilter(not_an_error)
    try:
        yield
    finally:
        logger.removeFilter(not_an_error)


def solve_case(
    make: Callable[[], System], held: HeldCase | None, options: Mapping[str, Any]
) -> tuple[System, PflowSettings]:
    """A System ``make`` gives, set up, at its power flow, and the settings it was solved with.

    A solver that finds nothing from the voltages the case stores, or ends where a bus has
    collapsed, is given a second System and the start the network alone gives
    (`tensa.engines.starting`). The better of the two is the answer. A flat start that was asked
    for is a start of its own, and is left at that.
    """
    ss = make()
    if held is not None and not options.get("flat_start"):
        _start_at(ss, held, starting_voltages(held.document))
    with pflow_options_applied(ss, **options) as settings:
        solve_pflow(ss, settings.method)
    first = _lowest(ss)
    if first >= COLLAPSED_PU or settings.flat_start or held is None:
        return ss, settings
    starts = starting_voltages(held.document, afresh=True)
    if starts == starting_voltages(held.document):
        return ss, settings
    again = make()
    _start_at(again, held, starts)
    # ANDES has said once that it found nothing, and says it no second time.
    with pflow_options_applied(again, **options) as settings, _saying_no_error(first < 0.0):
        solve_pflow(again, settings.method)
    if _lowest(again) <= first:
        return ss, settings
    _log.warning("%s", started_again(first < 0.0))
    return again, settings


def _solve_within_limits(ss: System, method: str) -> None:
    """One solution with every load at a given power, and no generator past a limit enforced."""
    _run_pflow(ss, method)
    while bool(getattr(ss.PFlow, "converged", False)) and _hold_past_limits(ss):
        before = int(getattr(ss.PFlow, "niter", 0))
        _run_pflow(ss, method)
        ss.PFlow.niter += before


def _run_pflow(ss: System, method: str) -> None:
    """One run of `ss.PFlow`. A Newton-Krylov run that did not converge is left with
    `PFlow.converged` False instead of raising, and SciPy's printing is kept
    off stdout; any other failure is raised as it is."""
    # ANDES 2.0.0 runs `newton_krylov` with `verbose=True` whatever its log
    # level, and SciPy prints a line per iteration: kept off the server's
    # console, as a debug record of this module.
    printed = io.StringIO()
    quiet = (
        contextlib.redirect_stdout(printed)
        if method == "NK"
        else contextlib.nullcontext()
    )
    try:
        with quiet:
            ss.PFlow.run()
    except Exception as exc:
        if method != "NK" or not _is_nk_failure(exc):
            raise
        # A Newton-Krylov run that did not converge, which ANDES 2.0.0 raises
        # from instead of returning False: SciPy's `NoConvergence` is not
        # caught at all, and after the `ValueError` it does catch, `run()`
        # reads `mis[-2]` from a list `newton_krylov` never appended to.
        ss.PFlow.converged = False
        _log.warning("Newton-Krylov power flow did not converge: %s", exc)
    finally:
        for line in printed.getvalue().splitlines():
            _debug.debug("newton_krylov: %s", line)


def _result_keys(wrapper: WrapperBase, result: PflowResult) -> dict[str, dict[str, str]]:
    """The ``keys`` lookup of a power-flow result: per kind, the stringified
    idx of every entry of the matching result dict mapped to its key. An idx
    with no key is left out; an empty result dict gives an empty map."""
    book = wrapper.keys()
    plans = (
        ("bus", ("Bus",), result.bus_voltages),
        ("line", ("Line",), result.line_flows),
        ("generator", ("PV", "Slack"), result.generator_outputs),
        ("load", ("PQ",), result.load_consumption),
    )
    keys: dict[str, dict[str, str]] = {}
    for name, models, values in plans:
        mapped: dict[str, str] = {}
        for idx in values:
            for model in models:
                key = book.key_of(model, idx)
                if key is not None:
                    mapped[str(idx)] = key
                    break
        keys[name] = mapped
    return keys


def _named(settings: Mapping[str, Any]) -> dict[str, Any]:
    """The settings a request names; ``None`` is one it leaves alone."""
    return {name: value for name, value in settings.items() if value is not None}


class PflowMixin(WrapperBase):
    """Power flow, and the operating point read back without running one."""

    def run_pflow(
        self,
        *,
        tolerance: float | None = None,
        max_iterations: int | None = None,
        flat_start: bool | None = None,
        enforce_q_limits: bool | None = None,
        method: str | None = None,
        n_factorize: int | None = None,
        linesearch: bool | None = None,
    ) -> PflowResult:
        """Run power flow. Calls ``ss.setup()`` first if not yet committed
        (verified: ``PFlow.run`` does not auto-call setup).

        The keyword arguments are the settings the request may change, each
        ``None`` for "leave the System's own value": ``tolerance`` (the
        mismatch, in pu, below which the solver stops), ``max_iterations``,
        ``flat_start`` (start every bus voltage from 1 pu at angle 0),
        ``enforce_q_limits`` (turn a PV or slack generator into a PQ bus held at
        ``qmin`` or ``qmax`` when its reactive power goes past one), ``method``
        (the solver: ``NR`` Newton-Raphson, ``dishonest`` Newton-Raphson that
        reuses the Jacobian after the first ``n_factorize`` iterations, ``NK``
        Newton-Krylov from SciPy, which stops by SciPy's own rule and so reads
        neither ``tolerance`` nor ``max_iterations``; its result has no
        iteration count, and its mismatch is read off the residual it leaves),
        ``n_factorize`` (matters only for ``dishonest``) and ``linesearch``
        (backtracking line search on the NR step; read only by ``nr_solve``, so
        without effect under ``NK``). They apply to this run only
        (:func:`~tensa.core.pflow_options.pflow_options_applied`)
        and a value out of range raises ``PflowRequestError`` before anything is
        written. The result carries the settings the run used.

        The power flow starts from the case and not from what ran before it: the System is
        built again from the case where anything has run on it (:meth:`_fresh`). ANDES could
        not solve one on a System a time-domain run or an eigenvalue analysis has
        initialised in any event: it answers with NaN voltages on cases like ``kundur_full``.
        """
        validate_pflow_options(
            tolerance=tolerance,
            max_iterations=max_iterations,
            flat_start=flat_start,
            enforce_q_limits=enforce_q_limits,
            method=method,
            n_factorize=n_factorize,
            linesearch=linesearch,
        )
        asked = {
            "tolerance": tolerance,
            "max_iterations": max_iterations,
            "flat_start": flat_start,
            "enforce_q_limits": enforce_q_limits,
            "method": method,
            "n_factorize": n_factorize,
            "linesearch": linesearch,
        }
        self._spend()
        ss, settings = solve_case(self._fresh, self._held, asked)
        if ss is not self._system:
            # The first of two was the better one.
            self._ss, self._moved = ss, True
        converged = bool(getattr(ss.PFlow, "converged", False))
        if converged:
            self._stands_at = _named(asked)
        iterations = int(getattr(ss.PFlow, "niter", 0))
        if settings.method == "NK":
            # ``newton_krylov`` keeps neither ``niter`` nor ``mis`` (which stays
            # at its placeholder of 1), so the mismatch is read off the
            # residual it left, as ``PFlow._max_mis`` reads it for NR.
            mismatch = _residual(ss)
        else:
            # ``ss.PFlow.mis`` is a list of per-iteration mismatches; the final
            # value represents the converged-state mismatch.
            mis_list = getattr(ss.PFlow, "mis", None)
            mismatch = (
                float(mis_list[-1])
                if mis_list and isinstance(mis_list, list | tuple)
                else 0.0
            )

        bus_voltages: dict[int | str, float] = {}
        bus_angles: dict[int | str, float] = {}
        if hasattr(ss, "Bus") and getattr(ss.Bus, "v", None) is not None:
            bus_voltages, bus_angles = _bus_solution(ss)

        line_flows = _extract_line_flows(ss) if converged else {}
        generator_outputs = _extract_generator_outputs(ss) if converged else {}
        load_consumption = _extract_load_consumption(ss) if converged else {}

        result = PflowResult(
            converged=converged,
            iterations=iterations,
            mismatch=mismatch,
            bus_voltages=bus_voltages,
            bus_angles=bus_angles,
            line_flows=line_flows,
            generator_outputs=generator_outputs,
            load_consumption=load_consumption,
            settings=settings,
            summary=(
                _summarize_pflow(ss, line_flows, generator_outputs, load_consumption)
                if converged
                else None
            ),
        )
        result.keys = _result_keys(self, result)
        if converged:
            self._keep_solution(ss)
        self._andes_ran_last = True
        return result

    def keep_solution(self, found: Solution) -> None:
        super().keep_solution(found)
        self._andes_ran_last = found.engine == "andes"

    def _point_of(self, solution: Solution) -> PflowResult:
        """A power flow another engine found, as an operating point by the ids of the case."""
        idx = {key: self.held.handles[key][1] for key in solution.volts if key in self.held.handles}
        result = PflowResult(
            converged=True,
            iterations=0,
            mismatch=0.0,
            bus_voltages={idx[key]: solution.volts[key][0] for key in idx},
            bus_angles={idx[key]: math.radians(solution.volts[key][1]) for key in idx},
        )
        result.keys = _result_keys(self, result)
        return result

    def _keep_solution(self, ss: System) -> None:
        """Keep the power flow ``ss`` stands at as that of the case."""
        if self._held is None:
            return
        found = solution_of(ss, self._held)
        if found is not None:
            self.keep_solution(found)

    def _solved(
        self, refusal: type[AndesAppError], pflow: Mapping[str, Any] | None = None
    ) -> System:
        """The System at the power flow of the case, for an analysis that starts from one.

        ``pflow`` has the settings the request gives for that power flow, by the names of
        :meth:`run_pflow`; without them it is solved as a power flow with no settings is. The
        System is as it is where it stands at just that solution, and is solved otherwise.
        ``refusal`` is what the analysis raises where it does not converge.
        """
        asked = _named(pflow or {})
        if self._has_system() and self._stands_at == asked:
            return self._require_loaded()
        if self.run_pflow(**asked).converged:
            return self._require_loaded()
        raise refusal(
            "the power flow of the case does not converge, so there is no operating point to "
            "start from"
        )

    def ran_last(self) -> str:
        """The engine that left the operating point last: ANDES, or the one whose power flow was
        kept since ANDES ran."""
        found = self._solved_case
        return found[1].engine if found is not None and not self._andes_ran_last else "andes"

    def operating_point(self, engine: str = "andes") -> PflowResult:
        """The voltages the last run of ``engine`` left at the buses, without running anything.

        ANDES keeps the
        state a time-domain run ends in, so what is read after one is that; of every other engine
        it is the last power flow that converged. ``converged`` means that a finite solution is
        present, and before any run it is false, with no voltages. The flows are left out: the
        state after a run is no solution of a power flow they could be read of.

        Raises :class:`RunOutdatedError` where the case has been changed since the run.
        """
        found = self._solved_case
        if engine != "andes":
            label = ENGINE_LABELS[engine]
            if found is None or found[1].engine != engine:
                raise NoOperatingPointError(
                    f"there is no power flow of {label} to read: run one in it first"
                )
            if (solution := self.solution()) is None:
                raise RunOutdatedError(f"power flow of {label}")
            return self._point_of(solution)
        ss = self._as_it_was_run("run")
        bus_voltages: dict[int | str, float] = {}
        bus_angles: dict[int | str, float] = {}
        # Before setup the buses have no values yet, so there is no point to read.
        if ss is not None and ss.is_setup and hasattr(ss, "Bus") and getattr(ss.Bus, "v", None) is not None:
            bus_voltages, bus_angles = _bus_solution(ss)
        result = PflowResult(
            converged=len(bus_voltages) > 0,
            iterations=0,
            mismatch=0.0,
            bus_voltages=bus_voltages,
            bus_angles=bus_angles,
        )
        result.keys = _result_keys(self, result)
        return result
