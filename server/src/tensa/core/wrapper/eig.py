"""Eigenvalue analysis."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from tensa.core.case_edits import is_beyond
from tensa.core.edit_log import EditOp
from tensa.core.eig_math import (
    _AXIS_NOISE as _AXIS_NOISE,
)
from tensa.core.eig_math import (
    _ZERO_EIGENVALUE_TOL as _ZERO_EIGENVALUE_TOL,
)
from tensa.core.eig_math import (
    _compute_damping_ratio as _compute_damping_ratio,
)
from tensa.core.eig_math import (
    _compute_frequency_hz as _compute_frequency_hz,
)
from tensa.core.eig_math import (
    _settle_axis as _settle_axis,
)
from tensa.core.eig_math import (
    _settle_zero as _settle_zero,
)
from tensa.core.eig_reduction import use_exact_reduction
from tensa.core.eig_result import ComplexNumber, EigResult, EigSweepPoint, EigSweepResult
from tensa.core.errors import (
    EigComputationError,
    EigPrerequisiteError,
    ElementNotFoundError,
    SetupFailedError,
)
from tensa.core.wrapper.at_rest import not_at_rest, reactive_outputs
from tensa.core.wrapper.base import WrapperBase, _sanitize_message, set_up
from tensa.core.wrapper.load_model import check_load_model, notes_on_loads, set_load_model
from tensa.core.wrapper.pflow import solve_case
from tensa.engines.andes.raised_limits import notes_on_limits, watch_limits
from tensa.engines.andes.references import device_position
from tensa.engines.andes.stand_ins import STAND_INS
from tensa.engines.andes.without_models import give_their_power, notes_on_units
from tensa.engines.language import kinds

if TYPE_CHECKING:
    from andes.system import System


class EigMixin(WrapperBase):
    """Eigenvalue analysis: the run, one mode's participation, the state matrix,
    and a sweep of one parameter (root loci data)."""

    def run_eig(
        self, load_model: str | None = None, *, pflow: Mapping[str, Any] | None = None
    ) -> EigResult:
        """Run eigenvalue analysis (small-signal stability) — Unit 6.

        The analysis is of the solved operating point, so the power flow is solved first, with
        the settings in ``pflow`` where the request has any. ``EIG._pre_check`` only warns
        of one that did not converge and then crashes in ``TDS.init()``, so that is
        refused here with :class:`EigPrerequisiteError`. ``load_model`` says what the loads
        are in it (:func:`~tensa.core.wrapper.load_model.set_load_model`).

        Side effects (documented for the UI banner):

        - ``EIG.run()`` sets ``TDS.initialized=True`` and advances
          ``dae.t`` from ``-1.0`` to ``0.0``. The result carries
          ``tds_initialized=True`` so the UI can surface a "EIG
          initialised the dynamic state" info banner per the plan's
          Approach addendum.
        - The reduced state count (``len(EIG.mu)``) is what we report,
          not ``dae.n``. Stock IEEE 14 → 0; full IEEE 14 + dyr → 62;
          kundur_full → 52.
        """
        check_load_model(load_model)
        ss = self._solved(EigPrerequisiteError, pflow)
        self._spend()
        set_load_model(ss, load_model)
        give_their_power(ss)

        use_exact_reduction(ss.EIG)
        gives = reactive_outputs(ss)
        try:
            # The analysis would start the models itself and take the step at 0 s, and leave
            # nothing of the check to read.
            watch_limits(ss)
            ss.TDS.init()
            moving = not_at_rest(ss, self.held, gives)
            ss.TDS.itm_step()
            ss.EIG.run()
        except EigPrerequisiteError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise EigComputationError(
                f"Eigenvalue analysis failed: {exc}"
            ) from exc

        mu = getattr(ss.EIG, "mu", None)
        zero_tol = _zero_tolerance(ss)
        eigenvalues: list[ComplexNumber] = []
        damping_ratios: list[float] = []
        frequencies_hz: list[float] = []
        if mu is not None:
            try:
                mu_iter = list(mu)
            except TypeError:
                mu_iter = []
            for z in mu_iter:
                z_complex = _settle_axis(_settle_zero(complex(z), zero_tol))
                eigenvalues.append(ComplexNumber.from_complex(z_complex))
                damping_ratios.append(_compute_damping_ratio(z_complex))
                frequencies_hz.append(_compute_frequency_hz(z_complex))

        mode_count = len(eigenvalues)
        # Reduced state names — derived from the shape of ``EIG.As``
        # (which is sized identically to ``EIG.mu``) by indexing into
        # ``ss.dae.x_name`` when the lengths match. When they don't
        # (folded states), fall back to generic ``state_<i>`` labels so
        # the UI table always has something to render.
        state_names = _eig_state_names(ss, mode_count)
        return EigResult(
            eigenvalues=eigenvalues,
            damping_ratios=damping_ratios,
            frequencies_hz=frequencies_hz,
            mode_count=mode_count,
            state_count=mode_count,
            state_names=state_names,
            tds_initialized=bool(getattr(ss.TDS, "initialized", False)),
            notes=[
                *([moving] if moving else []),
                *notes_on_limits(ss, self.held),
                *notes_on_units(ss),
                *notes_on_loads(ss, self.held.document),
            ],
        )

    def eig_participation(self, mode_idx: int) -> dict[str, object]:
        """Return per-mode participation factors as a dict suitable for
        the routes layer to ship verbatim.

        ``EIG.pfactors`` is a 2-D ``np.ndarray`` of shape
        ``[mode_count, state_count]`` (computed inside ``EIG.run()``).
        Per the spike, there is no per-mode lazy slicing API in ANDES —
        we just slice the in-memory matrix. Substrate-side gating:

        - Returns 404 (via :class:`ElementNotFoundError`) if
          ``mode_idx`` is out of range OR EIG has not been run yet
          (``EIG.pfactors`` would be ``None``).
        """
        ss = self._as_it_was_run("eigenvalue analysis")
        pfactors = None if ss is None else getattr(ss.EIG, "pfactors", None)
        if pfactors is None:
            raise EigPrerequisiteError(
                "EIG has not been run on this session; run /eig first"
            )
        try:
            n_modes = int(pfactors.shape[0])
        except (AttributeError, IndexError, TypeError) as exc:
            raise EigComputationError(
                f"EIG.pfactors has unexpected shape: {exc}"
            ) from exc
        if mode_idx < 0 or mode_idx >= n_modes:
            raise ElementNotFoundError(
                f"mode_idx {mode_idx} out of range [0, {n_modes - 1}]"
            )
        try:
            row = pfactors[mode_idx]
        except (IndexError, TypeError) as exc:
            raise EigComputationError(
                f"failed to slice EIG.pfactors[{mode_idx}]: {exc}"
            ) from exc

        # Coerce row to a Python list of floats (pfactors are real-valued
        # magnitudes by ANDES convention — see ``calc_pfactor``).
        try:
            row_list = [float(v) for v in row]
        except (TypeError, ValueError) as exc:
            raise EigComputationError(
                f"failed to coerce participation row: {exc}"
            ) from exc

        state_names = _eig_state_names(ss, len(row_list))
        participation = [
            {"state_name": name, "factor": factor}
            for name, factor in zip(state_names, row_list, strict=False)
        ]
        return {"mode_idx": mode_idx, "participation": participation}

    def run_eig_sweep(
        self,
        model: str,
        idx: str,
        param: str,
        values: list[float],
        *,
        pflow: Mapping[str, Any] | None = None,
    ) -> EigSweepResult:
        """The eigenvalues at each of a list of values of one parameter of one
        device (root loci data).

        Each point is an eigenvalue analysis of a System of its own: the case
        file, or an empty System, with the session's edits applied
        (:meth:`_build_system`, the same System an undo rebuilds), the
        parameter set to the value before ``setup()``, the power flow solved
        with the settings in ``pflow``, and ``EIG.run()``. So a point is what :meth:`run_eig` gives a session that opened the case with
        that value, and the session's own System is never touched: its
        parameters, its dynamic state, its ``EIG`` results and whether a power
        flow can run on it again are what they were, whether the sweep ends
        well or not. The disturbances the session holds for a time-domain run
        are not added: the eigenvalues are taken at the operating point, before
        any of them acts.

        Changing the parameter on the session's System and taking the state
        matrix again, as ANDES's ``EIG.sweep`` does, does not give that.
        ``TDS.init()`` returns at once on a System whose dynamic state is
        initialised (ANDES 2.0.0), so after the first point nothing that ANDES
        works out from a parameter at ``setup()`` or at initialisation follows
        the new value: the time constants of the states (``dae.Tf``, where a
        machine's ``M`` goes), the services, and the parameters other models
        copy from it (``ExtParam``). On IEEE 14 that sweep gives the second
        value of a ``GENROU`` ``M`` the eigenvalues of the first.

        A value is written as the case file holds the parameter, and as an
        edit of the element writes it: for a per-unit parameter, on the
        device's own base (``vin`` in ANDES), not on the system base.

        Raises ``ElementNotFoundError`` for a model, a device or a parameter the case does not
        have (a parameter is a ``NumParam`` of the model that is not an ``ExtParam``, as for an edit), and ``EigComputationError`` for
        values that are not a list of 1 to ``_SWEEP_MAX_POINTS`` finite numbers
        and for a point that fails (its System does not set up, its power flow
        does not converge, the eigenvalue routine fails, or it has another
        number of eigenvalues than the first point). Eigenvalue order is not
        comparable across points (ANDES's ``plot_root_loci`` says so), so each
        point carries its own list and no mode is tracked across the sweep.
        """
        ss = self._as_the_case_is()
        if is_beyond(model):
            self._check_sweep_beyond(model, idx, param)
        else:
            _check_sweep_target(ss, model, idx, param)
        checked = _check_sweep_values(values)
        zero_tol = _zero_tolerance(ss)

        points: list[EigSweepPoint] = []
        for count, value in enumerate(checked):
            try:
                mu = self._sweep_point(model, idx, param, value, pflow or {})
            except EigComputationError as exc:
                raise EigComputationError(
                    f"eigenvalue sweep failed at value {value!r} (point {count}): {exc}"
                ) from exc
            except Exception as exc:  # noqa: BLE001
                raise EigComputationError(
                    f"eigenvalue sweep failed at value {value!r} (point {count}): "
                    f"{_sanitize_message(str(exc))}"
                ) from exc
            point = _sweep_point_result(value, mu, zero_tol)
            if points and len(point.eigenvalues) != len(points[0].eigenvalues):
                raise EigComputationError(
                    f"eigenvalue count changed at point {count} (value {value!r}): "
                    f"{len(point.eigenvalues)} modes against "
                    f"{len(points[0].eigenvalues)} at the first point"
                )
            points.append(point)

        return EigSweepResult(
            model=model,
            idx=idx,
            param=param,
            points=points,
            mode_count=len(points[0].eigenvalues),
            tds_initialized=False,
        )

    def _check_sweep_beyond(self, model: str, idx: str, param: str) -> None:
        """:func:`_check_sweep_target` for an element ANDES runs as another model or not at all."""
        key = self.held.keys.get((model, idx))
        if key is None:
            raise ElementNotFoundError(f"{model} {idx!r} does not exist in this case")
        entry = kinds()[model]["params"].get(param)
        if entry is None or entry["type"] != "number":
            raise ElementNotFoundError(f"{model} has no parameter {param!r}")
        if key not in self._stand_ins():
            raise EigComputationError(
                f"ANDES has no model {model}, so {key} is not in its runs and its {param} changes nothing"
            )
        if not STAND_INS[model].params_of({param: 1.0}):
            raise EigComputationError(
                f"ANDES has no {model} and runs {key} as {STAND_INS[model].model}, which does not use its {param}"
            )

    def _sweep_point(
        self,
        model: str,
        idx: str,
        param: str,
        value: float,
        pflow: Mapping[str, Any],
    ) -> Any:
        """The eigenvalues (``EIG.mu``) of a System of its own with ``param`` of
        ``model`` ``idx`` at ``value``. Raises ``EigComputationError`` for a
        System that does not set up, a power flow that does not converge or an
        eigenvalue routine that fails."""
        key = self.held.keys.get((model, idx))
        if key is None:  # one ANDES adds by itself, such as the frequency measurement of a bus
            raise EigComputationError(f"{model} {idx!r} is ANDES's own and not an element of the case")
        own = self.held.handles[key][1]
        held = self._held_after(
            [*self._edit_log, EditOp(model=model, idx=own, params={param: value})]
        )

        def make() -> System:
            system = self._build_system(held)
            try:
                set_up(system)
            except SetupFailedError as exc:
                raise EigComputationError(f"the system did not set up: {exc}") from exc
            return system

        fresh, _settings = solve_case(make, held, pflow)
        if not bool(getattr(fresh.PFlow, "converged", False)):
            raise EigComputationError("the power flow did not converge")
        use_exact_reduction(fresh.EIG)
        give_their_power(fresh)
        if fresh.EIG.run() is False:
            raise EigComputationError("the eigenvalue routine did not run")
        return fresh.EIG.mu

    def get_eig_state_matrix(self) -> bytes:
        """Return ``EIG.As`` (and ``EIG.mu``) packed as a ``.mat`` file
        via ``scipy.io.savemat`` — Unit 6 EIG export integration with
        Unit 2's MAT exporter.

        Pre-condition: EIG.run() must have populated ``EIG.As`` (raises
        :class:`EigPrerequisiteError` otherwise so the routes layer can
        surface a 409 with the same recovery message as the per-mode
        participation route).
        """
        ss = self._as_it_was_run("eigenvalue analysis")
        eig = None if ss is None else ss.EIG
        As, mu = getattr(eig, "As", None), getattr(eig, "mu", None)
        if As is None or mu is None:
            raise EigPrerequisiteError(
                "EIG has not been run on this session; run /eig first"
            )
        try:
            from io import BytesIO

            from scipy.io import savemat  # type: ignore[import-untyped]
        except ImportError as exc:  # pragma: no cover — scipy is an ANDES dep
            raise EigComputationError(
                f"scipy.io.savemat unavailable: {exc}"
            ) from exc

        buf = BytesIO()
        try:
            savemat(
                buf,
                {
                    "As": As,
                    "mu": mu,
                },
                format="5",
                do_compression=True,
            )
        except Exception as exc:  # noqa: BLE001
            raise EigComputationError(
                f"savemat failed for EIG.As: {exc}"
            ) from exc
        return buf.getvalue()


# ---- EIG helpers (Unit 6) --------------------------------------------------


# The most values one sweep may name. Each is a System read, set up, solved and analysed.
_SWEEP_MAX_POINTS = 200


def _zero_tolerance(ss: System) -> float:
    """The magnitude up to which an eigenvalue is zero: ANDES's own bound
    (``EIG.config.tol``, which its statistics and its plot go by)."""
    try:
        tol = float(ss.EIG.config.tol)
    except (AttributeError, TypeError, ValueError):
        return _ZERO_EIGENVALUE_TOL
    return tol if math.isfinite(tol) and tol >= 0.0 else _ZERO_EIGENVALUE_TOL


def _eig_state_names(ss: System, mode_count: int) -> list[str]:
    """Best-effort labels for the reduced state vector EIG operates on.

    ANDES's ``EIG.run()`` reduces the state set via ``_fold_zstates``
    + ``_apply_state_constraints`` (see Unit 1a spike, lines 50-54), and
    ``EIG.x_name`` holds the names of the states it keeps. Where it does
    not match, ``ss.dae.x_name`` is taken, and with neither the generic
    ``state_<i>`` labels, so the participation table always has some.
    """
    for source in (getattr(ss, "EIG", None), getattr(ss, "dae", None)):
        x_name = getattr(source, "x_name", None)
        if x_name is not None:
            try:
                names = [str(n) for n in x_name]
            except (TypeError, ValueError):
                names = []
            if len(names) == mode_count:
                return names
    return [f"state_{i}" for i in range(mode_count)]


# ---- the parameter sweep ---------------------------------------------------


def _check_sweep_target(ss: System, model: str, idx: str, param: str) -> None:
    """Refuse a sweep of a model, a device or a parameter ``ss`` does not have.

    A parameter is one an edit of the element can write: a ``NumParam`` of the
    model that is not an ``ExtParam`` (a value copied from another model at
    ``setup()``). A service or any other attribute is not one, since it is
    worked out from the parameters again when the System is set up.
    """
    from andes.core.param import ExtParam, NumParam

    models = getattr(ss, "models", None)
    model_obj = models.get(model) if isinstance(models, dict) else None
    if model_obj is None:
        raise ElementNotFoundError(f"model {model!r} does not exist in this case")
    if device_position(model_obj, idx) is None:
        raise ElementNotFoundError(f"{model} {idx!r} does not exist in this case")
    params = getattr(model_obj, "params", None)
    param_obj = params.get(param) if isinstance(params, dict) else None
    if not isinstance(param_obj, NumParam) or isinstance(param_obj, ExtParam):
        raise ElementNotFoundError(f"{model} has no parameter {param!r}")


def _check_sweep_values(values: object) -> list[float]:
    """``values`` as floats: a list of 1 to ``_SWEEP_MAX_POINTS`` finite numbers.

    The REST body holds a request to the same; this is for a caller that did
    not come through it. Raises ``EigComputationError``.
    """
    if not isinstance(values, list | tuple):
        raise EigComputationError(
            f"sweep values must be a list of numbers, got {type(values).__name__}"
        )
    if not values:
        raise EigComputationError("sweep values must not be empty")
    if len(values) > _SWEEP_MAX_POINTS:
        raise EigComputationError(
            f"a sweep takes at most {_SWEEP_MAX_POINTS} values, got {len(values)}"
        )
    checked: list[float] = []
    for position, value in enumerate(values):
        # ``bool`` is an ``int`` subclass; ``true`` is not a parameter value.
        finite = False
        if isinstance(value, int | float) and not isinstance(value, bool):
            try:
                finite = math.isfinite(float(value))
            except OverflowError:  # an int too large for a float
                finite = False
        if not finite:
            raise EigComputationError(
                f"sweep value at position {position} is not a finite number: {value!r}"
            )
        checked.append(float(value))
    return checked


def _sweep_point_result(value: float, mu: Any, zero_tol: float) -> EigSweepPoint:
    """One point of a sweep, its eigenvalues cleaned as :meth:`EigMixin.run_eig`
    cleans them (an eigenvalue ANDES counts as zero is exactly zero)."""
    eigenvalues: list[ComplexNumber] = []
    damping_ratios: list[float] = []
    frequencies_hz: list[float] = []
    for z in [] if mu is None else list(mu):
        z_complex = _settle_axis(_settle_zero(complex(z), zero_tol))
        eigenvalues.append(ComplexNumber.from_complex(z_complex))
        damping_ratios.append(_compute_damping_ratio(z_complex))
        frequencies_hz.append(_compute_frequency_hz(z_complex))
    return EigSweepPoint(
        value=value,
        eigenvalues=eigenvalues,
        damping_ratios=damping_ratios,
        frequencies_hz=frequencies_hz,
    )
