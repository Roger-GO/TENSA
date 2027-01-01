"""VeraGrid's trapezoidal solver for the time domain, with four things of it put right.

A regulator or a valve that reaches its limit stops there. VeraGrid writes that as a slope that
becomes zero at the limit, and its trapezoidal rule then has no answer for the step in which
the state arrives: past the limit the slope is zero and the state falls short of it, short of
it the slope takes the state past. Newton goes from one to the other until the run ends. Where
half a step does carry the state past, it is left standing beyond its limit. VeraGrid keeps
the state on the limit itself in its backward Euler rule only, and only for the states whose
model declares it.

The solver here keeps every such state on its limit under the trapezoidal rule, with VeraGrid's
own rows for it. A step that still has no answer is taken in shorter ones.

The other is the voltage. The balance of power at a bus holds with no voltage at all, whatever is
connected to it, and after a fault Newton starts from voltages close to that answer. It often
stayed there: a fault was cleared and the bus was dead for the rest of the run, with machines
running away that hold together. Here a step that leaves a bus with next to no voltage is
solved again from the last voltages of the whole network, and the first answer is kept only where
that gives no other, as at a fault.

The third is an event. Every step takes the mean of the slope at its start and at its end, and
one of the two belongs to the network on the other side of an event, so the event acted half a
step early or late: after a line had opened the speed of a machine was some 4 % of its swing
off at 1/120 s. Here a very short step is taken before each event and another after it, so that
no long one has an event at either end.

The last is how far one correction of Newton may go. VeraGrid scales every correction down until
no unknown moves by more than 1, which keeps the voltages of a faulted network from jumping to
nil. A fast exciter with a gain of 400 has a signal that moves by a hundred when its bus sags, so
fifty corrections did not get there and the run ended at the fault. A step without an answer is
solved again here with whole corrections, and its voltages are looked at as those of any other.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from typing import Any

import numpy as np

_MOST_CUTS = 12
"""How many times a step without an answer is halved before the run ends there."""


_NO_VOLTAGE_PU = 1.0e-2
"""Below this a bus is looked at again."""

_BESIDE_S = 1.0e-6
"""How long the step before an event is, and the one after it."""

_WHOLE_PU = 0.5
"""With every bus above this the network is taken to be whole."""


def _parts(expression: Any) -> list[Any]:
    """The expressions an expression is made of directly."""
    names = ("left", "right", "operand", "arg", "arg1", "arg2")
    parts = (getattr(expression, name, None) for name in names)
    return [part for part in parts if part is not None and not isinstance(part, str)]


def nodes_of(expression: Any) -> Iterator[Any]:
    """An expression and every one inside it, once each however often it is used, with the parts
    of one before the one itself."""
    seen: set[int] = set()
    waiting = [(expression, False)]
    while waiting:
        node, open_ = waiting.pop()
        if open_:
            yield node
        elif id(node) not in seen:
            seen.add(id(node))
            waiting.append((node, True))
            waiting += [(part, False) for part in reversed(_parts(node))]


@contextmanager
def shared_parts() -> Iterator[None]:
    """Have the limits of the states compiled by ``_with_shared_parts`` in a study."""
    from VeraGridEngine.Simulations.Rms.numerical import state_limit_residual as rows

    own = rows.ProceduralExpressionCompiler
    rows.ProceduralExpressionCompiler = _with_shared_parts(own)
    try:
        yield
    finally:
        rows.ProceduralExpressionCompiler = own


def _with_shared_parts(compiler: type) -> type:
    """VeraGrid's compiler of an expression, with what the expression uses several times worked
    out once.

    VeraGrid writes a part out wherever it is used. The slope of a state behind a few selectors
    (the exciters of 2016 have such) is then a line of over a million characters, which takes
    an hour to compile.
    """
    from numba import njit, types
    from VeraGridEngine.Utils.Symbolic.jit_compiler import compile_to_file
    from VeraGridEngine.Utils.Symbolic.symbolic import Const, Var, expression2numba

    class Compiler(compiler):  # type: ignore[misc]
        def compile(self, expression: Any) -> Any:
            nodes = list(nodes_of(expression))
            leaves = {node.uid: self.render(node) for node in nodes if isinstance(node, Var)}
            uses = Counter(id(part) for node in nodes for part in _parts(node))
            named: dict[int, str] = {}
            lines = []
            for node in nodes:
                if uses[id(node)] > 1 and not isinstance(node, Var | Const):
                    text = expression2numba(node, leaves, 0, named)
                    named[id(node)] = f"part_{len(named)}"
                    lines.append(f"    {named[id(node)]} = {text}\n")
            source = (
                "def procedural_expression(states, runtime_values, fixed_values, sample_time, "
                "target_time):\n"
                + "".join(lines)
                + f"    return float({expression2numba(expression, leaves, 0, named)})"
            )
            if source not in self._kernel_cache:
                vector = types.float64[::1]
                shape = types.float64(vector, vector, vector, types.float64, types.float64)
                self._kernel_cache[source] = njit(shape, cache=True, fastmath=False)(
                    compile_to_file(source, "procedural_expression")
                )
            return self._kernel_cache[source]

    return Compiler


def stops_of(state: Any, slope: Any) -> tuple[Any, Any, Any] | None:
    """The free slope of ``state`` and its lower and upper limit, or None where it has none.

    VeraGrid's ``anti_windup_state_derivative`` is the free slope times a gate, which is made of
    steps at the difference of the state to each limit and at the sign of the slope.
    """
    if getattr(slope, "op", None) != "*":
        return None
    steps = [
        node.arg
        for node in nodes_of(slope.right)
        if getattr(node, "op", None) == "heaviside"
    ]
    gaps = [
        arg
        for arg in steps
        if arg is not slope.left and getattr(arg, "op", None) == "-" and hasattr(arg, "left")
    ]
    lower = [arg.right for arg in gaps if arg.left is state]
    upper = [arg.left for arg in gaps if arg.right is state]
    if len(steps) != 4 or len(lower) != 1 or len(upper) != 1:
        return None
    return slope.left, lower[0], upper[0]


class _Stops:
    """VeraGrid's rows for the states on a limit, for either rule of a step."""

    def __init__(self, solver: Any, problem: Any) -> None:
        from VeraGridEngine.Simulations.Rms.numerical import state_limit_residual as rows

        self._solver = solver
        self._rows = rows.StateLimitResidual(problem)
        self._started = False

    def _leave_out_what_starts_outside(self, x: Any, time: float) -> None:
        """A state that starts beyond a limit stays as VeraGrid has it: moving it is a step."""
        self._started = True
        values, fixed = self._rows.problem.variable_parameters_values, self._rows.fixed_values
        self._rows.rows = [
            row
            for row in self._rows.rows
            if row.lower(x, values, fixed, time, time) - 1e-9
            <= x[row.state]
            <= row.upper(x, values, fixed, time, time) + 1e-9
        ]

    def _from(self, previous: Any, h: float) -> tuple[Any, float]:
        """Where the new slope starts from and how long it acts."""
        from VeraGridEngine.Simulations.Rms.numerical.back_euler_fx import ImplicitDiscretization

        if self._solver._step_discretization != ImplicitDiscretization.Trapezoidal:
            return previous, h
        start = previous.copy()
        slope = self._solver._previous_slope
        start[: slope.shape[0]] += 0.5 * h * slope
        return start, 0.5 * h

    def apply_residual(self, residual: Any, x: Any, previous: Any, h: float, time: float) -> None:
        if not self._started:
            self._leave_out_what_starts_outside(previous, time)
        values, fixed = self._rows.problem.variable_parameters_values, self._rows.fixed_values
        if any(
            row.lower(x, values, fixed, time, time) > row.upper(x, values, fixed, time, time)
            for row in self._rows.rows
        ):
            # A limit that follows the voltage crosses the other one where Newton has gone too
            # far. VeraGrid ends the study there. With no residual it tries the step in another way.
            residual[:] = np.nan
            return
        self._rows.apply_residual(residual, x, *self._from(previous, h), time)

    def apply_jacobian(self, matrix: Any, x: Any, previous: Any, h: float, time: float) -> Any:
        if not self._rows.rows:
            return matrix
        return self._rows.apply_jacobian(matrix, x, *self._from(previous, h), time)


class _Voltages:
    """Which buses of a run have no voltage, and the last state of the whole network."""

    def __init__(self, problem: Any) -> None:
        self._problem = problem
        self._states = int(problem.get_states_number())
        self._buses = np.array(
            [self._states + i for i, v in enumerate(problem.algebraic_vars) if v.name == "Vm"],
            dtype=int,
        )
        self._whole: Any = None
        self._known: frozenset[int] = frozenset()
        self._parameters: Any = None

    def lost(self, x: Any) -> frozenset[int]:
        """The buses without a voltage that are not known to have none."""
        now = np.array(self._problem.variable_parameters_values, dtype=float)
        if self._parameters is None or not np.array_equal(now, self._parameters, equal_nan=True):
            self._parameters, self._known = now, frozenset()
        low = np.flatnonzero(~(x[self._buses] > _NO_VOLTAGE_PU))
        return frozenset(low.tolist()) - self._known

    def accept(self, x: Any, lost: frozenset[int] = frozenset()) -> None:
        self._known |= lost
        if np.all(x[self._buses] > _WHOLE_PU):
            self._whole = x.copy()

    def seed(self, previous: Any) -> Any:
        """The states as they are, and all the rest as it was with the network whole."""
        start = previous.copy()
        if self._whole is None:
            self._whole = np.asarray(self._problem.get_x0(), dtype=float).copy()
        start[self._states :] = self._whole[self._states :]
        return start


def prepared(solver: Any, events: Iterable[float] = ()) -> Any:
    """The solver with the limits of its states held, the voltage looked for again where it is
    lost, and a short step on either side of each of ``events``, which are times in seconds."""
    kind = type(solver)
    stations = np.unique([t + side for t in events for side in (-_BESIDE_S, 0.0, _BESIDE_S)])
    voltages = _Voltages(solver.problem)

    class Solver(kind):  # type: ignore[misc, valid-type]
        __slots__ = ()

        def _advance_local_step(self, step: Any, t_macro_target: float, *rest: Any) -> bool:
            target = t_macro_target
            place = int(np.searchsorted(stations, step.t_prev + 0.5 * _BESIDE_S))
            if place < len(stations) and stations[place] < target - 0.5 * _BESIDE_S:
                target = float(stations[place])
            for _ in range(_MOST_CUTS):
                if super()._advance_local_step(step, target, *rest):
                    return True
                if step.h <= 0.0:
                    return False
                target = step.t_prev + 0.5 * step.h
                step.x_new = step.x_prev.copy()
            return False

        def _solve_local_step(self, step: Any, run: Any, factors: Any) -> Any:
            start = run.attempt_seed.copy()
            first = super()._solve_local_step(step, run, factors)
            if not first.converged:
                first = self._with_whole_corrections(start, step, run, factors)
            lost = voltages.lost(step.x_new)
            if first.converged and not lost:
                voltages.accept(step.x_new)
                return first
            found, slopes = step.x_new.copy(), run.dx.copy()
            start = voltages.seed(step.x_prev)
            run.attempt_seed[:] = step.x_new[:] = start
            factors.drop()
            second = super()._solve_local_step(step, run, factors)
            if not second.converged:
                second = self._with_whole_corrections(start, step, run, factors)
            if second.converged and not (first.converged and voltages.lost(step.x_new)):
                voltages.accept(step.x_new)
                return second
            if first.converged:
                step.x_new[:], run.dx = found, slopes
                factors.drop()
                voltages.accept(step.x_new, lost)
            return first

        def _with_whole_corrections(self, start: Any, step: Any, run: Any, factors: Any) -> Any:
            """The step solved again from ``start`` with no bound on a correction."""
            run.attempt_seed[:] = step.x_new[:] = start
            factors.drop()
            bounded, solver._limit_newton_correction = solver._limit_newton_correction, False
            try:
                return super()._solve_local_step(step, run, factors)
            finally:
                solver._limit_newton_correction = bounded

    problem = solver.problem
    held = False
    for block in problem.sys_block.get_all_blocks():
        for state, slope in zip(block.state_vars, block.state_eqs, strict=True):
            stops = None if state in block.state_limits else stops_of(state, slope)
            if stops is not None:
                block.state_limits[state] = stops
        held = held or bool(block.state_limits)
    if held:
        solver._state_limit_residual = _Stops(solver, problem)
    solver.__class__ = Solver
    return solver


__all__ = ["nodes_of", "prepared", "shared_parts", "stops_of"]
