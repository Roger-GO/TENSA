"""Power flow."""

from __future__ import annotations

import contextlib
import dataclasses
import io
import logging
import math
import weakref
from typing import TYPE_CHECKING

from tensa.core.cpf_options import generators_past_limits
from tensa.core.errors import AndesAppError
from tensa.core.messages import NOTICE_LOGGER
from tensa.core.pflow_options import pflow_options_applied, validate_pflow_options
from tensa.core.wrapper.base import WrapperBase
from tensa.core.wrapper.pflow_extract import (
    _extract_generator_outputs,
    _extract_line_flows,
    _extract_load_consumption,
    _reference_angle_drift,
    _summarize_pflow,
)
from tensa.core.wrapper.results import PflowResult
from tensa.engines.andes.loads import solve_with_voltage_loads

if TYPE_CHECKING:
    from andes.system import System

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

        ANDES cannot solve a power flow on a System whose dynamic state has been
        initialised, by a time-domain run or an eigenvalue analysis: it answers with NaN
        voltages on cases like ``kundur_full``, and ``ss.reset(force=True)`` raises. So
        such a System is built again from the case first, with its disturbances.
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
        ss = self._require_loaded()
        if bool(getattr(getattr(ss, "TDS", None), "initialized", False)):
            self._rebuild()
        self._ensure_setup()
        ss = self._require_loaded()
        with pflow_options_applied(
            ss,
            tolerance=tolerance,
            max_iterations=max_iterations,
            flat_start=flat_start,
            enforce_q_limits=enforce_q_limits,
            method=method,
            n_factorize=n_factorize,
            linesearch=linesearch,
        ) as settings:
            solve_pflow(ss, settings.method)
        # What an eigenvalue sweep solves the power flow of its own Systems with.
        try:
            self._pflow_settings = (weakref.ref(ss), settings)
        except TypeError:  # a stand-in System that takes no weak reference
            self._pflow_settings = None
        self._pflow_asked_for = settings
        converged = bool(getattr(ss.PFlow, "converged", False))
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
            drift = _reference_angle_drift(ss)
            for i, idx in enumerate(ss.Bus.idx.v):
                v = float(ss.Bus.v.v[i])
                a = float(ss.Bus.a.v[i])
                # Guard finiteness (mirrors operating_point): a dirty dae can
                # leave NaN/Inf in Bus.a/v, which would break JSON encoding.
                if math.isfinite(v) and math.isfinite(a):
                    bus_voltages[idx] = v
                    bus_angles[idx] = a - drift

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
        return result

    def _solved(self, refusal: type[AndesAppError]) -> System:
        """The System with its power flow solved, for an analysis that starts from one.

        A change of the case leaves it unsolved, so it is solved here, with the settings of
        the last power flow the session asked for. ``refusal`` is what the analysis raises
        where it does not converge.
        """
        self._ensure_setup()
        ss = self._require_loaded()
        if bool(getattr(ss.PFlow, "converged", False)):
            return ss
        asked = self._pflow_asked_for
        settings = {} if asked is None else dataclasses.asdict(asked)
        if self.run_pflow(**settings).converged:
            return self._require_loaded()
        raise refusal(
            "the power flow of the case does not converge, so there is no operating point to "
            "start from"
        )

    def operating_point(self) -> PflowResult:
        """Read the System's CURRENT operating point WITHOUT running anything.

        The data grid shows solved bus V/θ from the last ``PflowResult``. A
        PF run sets that; a TDS run does NOT — so after a TDS-only run the
        grid sat empty even though ``ss.Bus.v``/``ss.Bus.a`` hold the
        final-time operating point. This read-only accessor reads the same
        ``Bus.v``/``Bus.a`` arrays ``run_pflow`` reads so the client can
        refresh the grid after TDS (and any routine that leaves a solved
        state) — no re-solve, no dae mutation.

        ``converged`` here means "a finite solution is present" (Bus.v set),
        not a fresh PF convergence; before any run it is false, with no
        voltages. Non-finite entries (e.g. a dae left
        dirty by a prior EIG run) are skipped so JSON encoding never sees
        NaN/Inf. Line/generator/load flows are intentionally omitted: this
        read targets the Buses grid (V/θ), and deriving the rest from a
        possibly-dirty dae risks non-finite values; the PF path still
        populates them.
        """
        ss = self._require_loaded()
        bus_voltages: dict[int | str, float] = {}
        bus_angles: dict[int | str, float] = {}
        # Before setup the buses have no values yet, so there is no point to read.
        if ss.is_setup and hasattr(ss, "Bus") and getattr(ss.Bus, "v", None) is not None:
            drift = _reference_angle_drift(ss)
            for i, idx in enumerate(ss.Bus.idx.v):
                v = float(ss.Bus.v.v[i])
                a = float(ss.Bus.a.v[i])
                if math.isfinite(v) and math.isfinite(a):
                    bus_voltages[idx] = v
                    bus_angles[idx] = a - drift
        result = PflowResult(
            converged=len(bus_voltages) > 0,
            iterations=0,
            mismatch=0.0,
            bus_voltages=bus_voltages,
            bus_angles=bus_angles,
        )
        result.keys = _result_keys(self, result)
        return result
