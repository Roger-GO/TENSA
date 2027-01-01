"""Comparison of two results documents (section 10 of ``design/multiengine/spec.md``).

The definitions, for a reference series ``r`` and a comparison series ``c`` of one
quantity and key:

- The overlap is ``[max(r.t[0], c.t[0]), min(r.t[-1], c.t[-1])]``. Nothing outside
  it is compared, ever; nothing is extrapolated. A pair with no overlap is listed
  as not comparable, with the reason.
- A ``null`` in ``y`` is a gap. A gap splits a series: nothing is interpolated
  across it, and an instant inside either side's gap is left out of both the
  maximum and the integral, and the span the RMS is taken over is reduced by it.
- A time that occurs twice in a series is a step (ANDES records a time twice when
  an event changes the system at that instant): the interpolant uses the left
  value up to that time and the right value from it, and the difference at that
  instant is taken on both sides, the larger counting for the maximum. A step
  contributes nothing to the integral, which is over time.
- Interpolation is linear between a series' own samples, because both engines
  write piecewise-linear trajectories between output steps and nothing smoother
  is justified.
- The difference is ``d(t) = c(t) - r(t)`` (comparison minus reference; the
  request's ``reference`` document is the reference). For quantities whose unit
  is ``rad`` the difference is wrapped to ``[-pi, pi)`` before anything else is
  computed from it, so 0.1 and 2*pi + 0.05 rad are 0.05 rad apart, not one turn.
- An angle is compared as seen from its own system. Every engine measures angles from a
  frame of its own, and all the angles of a system move against that frame together once
  its frequency is off nominal, so two runs that agree drift apart without bound. The
  bus and rotor angles of each document are therefore taken from the mean angle of the
  middle of their island at the same instant, and the difference and the swing are of that.
  The middle is the half of the buses (of the machines where a document has no bus angles)
  that stay nearest the median through both runs, among those both documents have without a
  gap, so a faulted bus or a machine that runs away has no part in it. The frame is not the
  median itself, which goes from one bus to the next during a run: between two samples it
  then bends where the angles do not, and a coarse run reads as different from a fine one. Two
  angles are taken from the first of them, and one alone is compared as it is. A
  frequency that differs between the engines shows in ``rotor_speed``.
- ``rms_diff`` is time-weighted: ``d*d`` is integrated by the trapezoid rule over
  the union of the two series' sample times inside the overlap (the endpoints
  added), and ``rms_diff = sqrt(integral / span)``. A sampling that is denser
  around an event does not weigh that stretch more. With an overlap of zero
  length (a single common instant) the RMS is the absolute difference there.
- ``max_diff`` is the largest ``|d|`` on that union, with the time it occurs at
  (the first occurrence if tied).
- The step in which a switching event falls is left out of both, on either side of it. A
  voltage jumps there, one engine has its samples 0.1 ms around the jump and another a
  whole step apart, and the line drawn between two samples says nothing of when it jumped.
  A series that has the instant twice, before and after the event, has no such step. The
  instants are those of the disturbances in the two documents' ``study``.
- The series of a unit are compared until it trips. What a machine does off the network is
  not a result of the case: one engine holds its speed, another lets it run up on the power
  of its turbine and a third gives zero.
- ``swing_ref`` is the reference series' max minus min over the compared stretch,
  so a difference can be read against how far the quantity actually moved.
- The tolerance is an absolute number in the series' unit. Relative tolerances
  are rejected as a design choice: a voltage band of 1e-4 pu means the same at
  0.9 and 1.05 pu, and a relative band does not.

Power flow tables compare row by row on the element key; angles compare in
radians with no wrapping, because power flow angles of the same case from two
engines differ by far less than pi and a wrapped comparison would hide a
genuinely different operating point. Each part of the table (buses, branches,
generators, loads) is compared with the same part only: a generator and a load
share the quantities ``p`` and ``q`` in the same units, and matching by quantity
and unit alone would compare a reference's loads with the comparison's
generators. When the power flow comparison is outside
its tolerance the result carries ``operating_point_differs``: a dynamic
difference that starts from a different operating point is reported as that
(section 10: "A power flow comparison is always shown first").

Eigenvalues are matched by optimal one-to-one assignment on distance in the
complex plane (the Hungarian method, through `scipy.optimize.linear_sum_assignment`),
not greedy: a
greedy pass can pair the two members of a close cluster the wrong way round and
leave a third mode unmatched, and the modes of two engines on one case are
exactly such clusters (the spike's three oscillatory modes sit at 0.64, 1.10 and
1.13 Hz). Each conjugate pair is counted once, by its member with the
non-negative imaginary part, because a conjugate pair is one mode. Two modes can
be a pair up to ``max_mode_distance`` apart, or up to a tenth of the size of the
reference's (``MODE_SHARE``) where that is more: two engines that model a machine
or a governor a little differently move its swing mode by a few per cent, and such
a mode is one that differs, not one that each engine has alone. The assignment
weighs a distance by what its pair is allowed and prefers every pair within that
over one past it; pairs still past it afterwards are left unmatched on both sides. Zero
eigenvalues (both parts exactly zero, the angle-reference mode) are matched
among themselves. Unmatched modes are listed, never ignored.

``state`` series (an engine's raw state) are for one engine only and are never
compared: they are listed as not comparable. A quantity with no default
tolerance and none in the request is reported without a verdict
(``within_tolerance`` and ``tolerance`` are ``None``).

The document models of ``tensa.engines.results_doc`` are named under
``TYPE_CHECKING`` only: that module imports ``tensa.api.schemas.tds``, whose
package imports the comparison schemas, which import this module's defaults, so
a module-level import here would be circular. ``ComparisonInput.from_document``
imports them on first use.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import numpy as np
from numpy.typing import NDArray

from tensa.engines.covered import Covered, covered_time
from tensa.engines.frames import unwrap_angle
from tensa.engines.keys import in_order, named

if TYPE_CHECKING:
    from tensa.engines.results_doc import (
        EigenvalueRow,
        EngineBlock,
        MatrixTable,
        OpfTable,
        PflowTable,
        ResultsDocument,
        Series,
        ShortCircuitTable,
    )

_Array = NDArray[np.float64]


# Default tolerances, each with its reason (the magnitudes are from
# design/multiengine/reports/phase-1-spike.md section 1).
DEFAULT_TOLERANCES: dict[str, float] = {
    "voltage": 1e-4,  # pu; like-for-like bus voltage RMS diff is 5e-5 to 4e-4 pu
    "angle": 1e-4,  # rad; power flow angles agree to 4.7e-5 deg (8e-7 rad)
    "p": 0.1,  # MW; 1e-3 pu on a 100 MVA base
    "q": 0.1,  # MVAr; as p
    "p_from": 0.1,  # MW; as p
    "q_from": 0.1,  # MVAr; as p
    "p_to": 0.1,  # MW; as p
    "q_to": 0.1,  # MVAr; as p
    "rotor_speed": 1e-4,  # pu; like-for-like max diff is 1e-5 pu on a swing of 1e-2
    "rotor_angle": 1e-2,  # rad; relative rotor angle max diff is 6.7e-3 rad on a swing of 0.17
    "angle_rel": 1e-4,  # rad; as angle
    "rotor_angle_rel": 1e-2,  # rad; as rotor_angle
}
DEFAULT_FREQ_TOLERANCE_HZ = 1e-3  # Hz; like-for-like modes agree to 4 digits
DEFAULT_DAMPING_TOLERANCE = 1e-3  # damping ratio; like-for-like modes agree to 4 digits
# 1/s. The spike's worst confirmed same-mode distance is the governor mode at
# |0.0706 - 0.0684| Hz * 2 pi, about 0.014 1/s before the known difference is
# accounted, and the closest distinct modes are 0.033 Hz apart in frequency
# alone (0.2 1/s); 0.05 sits between.
DEFAULT_MAX_MODE_DISTANCE = 0.05
#: How far apart two modes may be and still be one, as a share of the size of the reference's.
MODE_SHARE = 0.1

_ANGLES = ("angle", "rotor_angle")

MIN_SAMPLES = 2  # a difference of two points is defined

OPF_GENERATOR_P_TOLERANCE_MW = 1.0
OPF_PRICE_TOLERANCE_USD_MWH = 0.1
OPF_OBJECTIVE_RELATIVE_TOLERANCE = 1e-3
SHORT_CIRCUIT_RELATIVE_TOLERANCE = 0.05
MATRIX_ABSOLUTE_TOLERANCE = 1e-4
MAX_MATRIX_DIFFERENCES = 50

__all__ = [
    "DEFAULT_DAMPING_TOLERANCE",
    "DEFAULT_FREQ_TOLERANCE_HZ",
    "DEFAULT_MAX_MODE_DISTANCE",
    "DEFAULT_TOLERANCES",
    "MIN_SAMPLES",
    "CompareError",
    "ComparisonInput",
    "ComparisonResult",
    "EigenvaluePair",
    "MatrixComparison",
    "MatrixEntryDifference",
    "NotComparable",
    "ObjectiveDifference",
    "OpfComparison",
    "PflowComparison",
    "ShortCircuitComparison",
    "SeriesDifference",
    "TableRowDifference",
    "UnmatchedKeys",
    "clean_series",
    "compare_documents",
    "compare_rows",
    "compare_series",
    "match_eigenvalues",
    "wrap_angle",
]


class CompareError(ValueError):
    """A series or table cannot be compared (times that run backwards, fewer
    than two usable samples, a unit mismatch)."""


def wrap_angle(d: float) -> float:
    """``d`` wrapped to ``[-pi, pi)``: the shorter way round the circle."""
    return (d + math.pi) % (2.0 * math.pi) - math.pi


def _prepare(t: Sequence[float], y: Sequence[float | None]) -> tuple[_Array, _Array]:
    """Length, finiteness and order checks; ``None`` in ``y`` becomes ``nan``."""
    if len(t) != len(y):
        raise CompareError(
            f"t has {len(t)} samples and y has {len(y)}; they must be the same length"
        )
    tt = np.array(t, dtype=np.float64)
    yy = np.array([math.nan if v is None else v for v in y], dtype=np.float64)
    keep = np.isfinite(tt)
    tt, yy = tt[keep], yy[keep]
    if tt.size > 1 and np.any(np.diff(tt) < 0):
        raise CompareError("t must not decrease")
    return tt, yy


def clean_series(
    t: Sequence[float], y: Sequence[float | None]
) -> tuple[_Array, _Array]:
    """The finite samples in time order, repeated times kept as steps.

    Samples where ``t`` or ``y`` is not finite are dropped (``None`` in ``y``
    marks a gap and becomes ``nan`` first). Times must not decrease. A time
    that occurs twice is kept twice, left value first: ANDES records a time
    twice when an event changes the system at that instant, and the two samples
    are the states before and after it.
    """
    tt, yy = _prepare(t, y)
    finite = np.isfinite(yy)
    return tt[finite], yy[finite]


def _segments(
    t: Sequence[float], y: Sequence[float | None]
) -> list[tuple[_Array, _Array]]:
    """The maximal runs of usable samples; a gap (``null`` or a non-finite
    value) splits the series, and nothing is interpolated across it."""
    tt, yy = _prepare(t, y)
    finite = np.isfinite(yy)
    segments: list[tuple[_Array, _Array]] = []
    start: int | None = None
    for i in range(tt.size):
        if finite[i] and start is None:
            start = i
        elif not finite[i] and start is not None:
            segments.append((tt[start:i], yy[start:i]))
            start = None
    if start is not None:
        segments.append((tt[start:], yy[start:]))
    return segments


def _values_at(
    segments: list[tuple[_Array, _Array]], x: _Array, *, right: bool
) -> _Array:
    """The series' interpolant at the instants ``x``, linear between its own samples.

    At a time that occurs twice the value is the left sample up to that time and the right
    sample from it: ``right=False`` reads the left value, ``right=True`` the right one. An
    instant no segment holds is NaN.
    """
    found = np.full(x.shape, math.nan)
    for seg_t, seg_y in reversed(segments):  # the first of two that hold an instant counts
        held = (x >= seg_t[0]) & (x <= seg_t[-1])
        at = x[held]
        after = np.searchsorted(seg_t, at, side="left")
        last = np.searchsorted(seg_t, at, side="right") - 1
        exact = seg_t[after] == at
        before = np.maximum(after - 1, 0)
        step = np.where(exact, 1.0, seg_t[after] - seg_t[before])
        between = seg_y[before] + (seg_y[after] - seg_y[before]) * (at - seg_t[before]) / step
        found[held] = np.where(exact, seg_y[last if right else after], between)
    return found


def _spanned(segments: list[tuple[_Array, _Array]], a: _Array, b: _Array) -> NDArray[np.bool_]:
    """Whether one segment holds the whole of each interval ``[a, b]``."""
    held = np.zeros(a.shape, dtype=np.bool_)
    for seg_t, _seg_y in segments:
        held |= (seg_t[0] <= a) & (seg_t[-1] >= b)
    return held


#: Two instants this close, in seconds, are one.
_SAME_INSTANT = 1e-9


def _in_a_jump(
    segments: list[tuple[_Array, _Array]], events: Sequence[float], a: _Array, b: _Array
) -> NDArray[np.bool_]:
    """Whether each interval ``[a, b]`` lies in the step of the series that an event falls in."""
    held = np.zeros(a.shape, dtype=np.bool_)
    for event in events:
        for seg_t, _seg_y in segments:
            before = np.flatnonzero(seg_t < event - _SAME_INSTANT)
            after = np.flatnonzero(seg_t > event + _SAME_INSTANT)
            twice = seg_t.size - before.size - after.size > 1
            if twice or not before.size or not after.size:
                continue
            held |= (a >= seg_t[before[-1]]) & (b <= seg_t[after[0]])
    return held


@dataclass(frozen=True)
class SeriesDifference:
    """The difference of one pair of series; see the module docstring."""

    quantity: str
    key: str
    unit: str
    samples: int
    t_start: float
    t_end: float
    max_diff: float
    max_diff_t: float
    rms_diff: float
    swing_ref: float
    within_tolerance: bool | None
    tolerance: float | None


def compare_series(
    quantity: str,
    key: str,
    unit: str,
    t_ref: Sequence[float],
    y_ref: Sequence[float | None],
    t_new: Sequence[float],
    y_new: Sequence[float | None],
    *,
    tolerance: float | None,
    events: Sequence[float] = (),
) -> SeriesDifference:
    """Compare two series of one quantity and key; see the module docstring. ``events`` are
    the instants something is switched at.

    Raises :class:`CompareError` when a side has fewer than
    :data:`MIN_SAMPLES` usable samples or the series do not overlap in time.
    """
    seg_ref = _segments(t_ref, y_ref)
    seg_new = _segments(t_new, y_new)
    for segments, side in ((seg_ref, "reference"), (seg_new, "comparison")):
        usable = sum(int(seg[0].size) for seg in segments)
        if usable < MIN_SAMPLES:
            raise CompareError(
                f"the {side} series for {key} has {usable} usable samples; "
                f"at least {MIN_SAMPLES} are needed"
            )
    lo = max(float(seg_ref[0][0][0]), float(seg_new[0][0][0]))
    hi = min(float(seg_ref[-1][0][-1]), float(seg_new[-1][0][-1]))
    if lo > hi:
        raise CompareError(
            f"the series for {key} do not overlap in time "
            f"({float(seg_ref[0][0][0])}..{float(seg_ref[-1][0][-1])} and "
            f"{float(seg_new[0][0][0])}..{float(seg_new[-1][0][-1])})"
        )
    rad = unit == "rad"
    # The grid is the union of both sides' sample times inside the overlap,
    # with the endpoints added, so each side's own kinks are points where the
    # difference is measured and the grid spans exactly the overlap.
    times = np.concatenate([seg[0] for seg in seg_ref + seg_new])
    inside = times[(times >= lo) & (times <= hi)]
    grid = np.union1d(inside, np.array([lo, hi], dtype=np.float64))

    def difference(x: _Array, *, right: bool) -> _Array:
        d = _values_at(seg_new, x, right=right) - _values_at(seg_ref, x, right=right)
        return (d + math.pi) % (2.0 * math.pi) - math.pi if rad else d

    instants = grid[_spanned(seg_ref, grid, grid) & _spanned(seg_new, grid, grid)]
    if instants.size == 0:
        raise CompareError(f"the series for {key} share no instant outside their gaps")
    ref_values = _values_at(seg_ref, instants, right=False)
    swing = float(ref_values.max() - ref_values.min())
    max_diff_t = float(instants[0])
    if lo == hi:
        # An overlap of zero length: the RMS is the absolute difference there.
        max_diff = rms = float(abs(difference(instants[:1], right=False)[0]))
    else:
        a, b = instants[:-1], instants[1:]
        # An interval inside either side's gap is left out.
        kept = _spanned(seg_ref, a, b) & _spanned(seg_new, a, b)
        a, b = a[kept], b[kept]
        smooth = ~(_in_a_jump(seg_ref, events, a, b) | _in_a_jump(seg_new, events, a, b))
        if smooth.any():
            a, b = a[smooth], b[smooth]
        span = float((b - a).sum())
        if span <= 0.0:
            raise CompareError(
                f"the series for {key} share no instant outside their gaps"
            )
        # The difference at a step is taken on both sides: the interval ending at the
        # step reads the left value, the one starting at it the right value, and the
        # larger counts for the maximum.
        d_a = difference(a, right=True)
        d_b = difference(b, right=False)
        rms = math.sqrt(float((0.5 * (d_a * d_a + d_b * d_b) * (b - a)).sum()) / span)
        sizes = np.abs(np.column_stack([d_a, d_b])).ravel()
        largest = int(np.argmax(sizes))
        max_diff = float(sizes[largest])
        if max_diff > 0.0:
            max_diff_t = float((b if largest % 2 else a)[largest // 2])
    within = None if tolerance is None else bool(max_diff <= tolerance)
    return SeriesDifference(
        quantity=quantity,
        key=key,
        unit=unit,
        samples=int(instants.size),
        t_start=float(instants[0]),
        t_end=float(instants[-1]),
        max_diff=max_diff,
        max_diff_t=max_diff_t,
        rms_diff=rms,
        swing_ref=swing,
        within_tolerance=within,
        tolerance=tolerance,
    )


def _whole(series: Series) -> bool:
    return all(v is not None and math.isfinite(v) for v in series.y)


def _own_frames(
    documents: Sequence[Mapping[tuple[str, str], Series]],
    shared: Collection[tuple[str, str]],
    whole: Collection[tuple[str, str]],
    islands: Mapping[str, int],
) -> list[dict[tuple[str, str], list[float | None]]]:
    """The angles of each document as seen from their island, see the module docstring.

    ``whole`` are the angles without a gap in any document: the frame is taken from
    them, so that it is of the same elements in every one. Nothing is found when the
    angles of a document are not sampled at the same instants.
    """
    angles = sorted(pair for pair in shared if pair[0] in _ANGLES)
    found: list[dict[tuple[str, str], list[float | None]]] = [{} for _ in documents]
    if any(len({tuple(series[pair].t) for pair in angles}) > 1 for series in documents):
        return found
    members: dict[int, list[tuple[str, str]]] = {}
    for pair in angles:
        members.setdefault(islands.get(pair[1], -1), []).append(pair)
    for pairs in members.values():
        given = [pair for pair in pairs if pair in whole]
        given = [pair for pair in given if pair[0] == "angle"] or given
        if len(pairs) < 2 or not given:
            continue
        turned = [
            {
                pair: unwrap_angle(
                    np.array([math.nan if v is None else v for v in series[pair].y], dtype=np.float64)
                )
                for pair in pairs
            }
            for series in documents
        ]
        middle = given[:1]
        if len(given) > 2:
            away = np.zeros(len(given))
            for angles_of in turned:
                rows = np.array([angles_of[pair] for pair in given])
                away = np.maximum(away, np.abs(rows - np.median(rows, axis=0)).max(axis=1))
            nearest = np.argsort(away, kind="stable")[: (len(given) + 1) // 2]
            middle = [given[i] for i in nearest]
        for angles_of, out in zip(turned, found, strict=True):
            frame = np.mean([angles_of[pair] for pair in middle], axis=0)
            for pair, angle in angles_of.items():
                out[pair] = [float(v) if math.isfinite(v) else None for v in angle - frame]
    return found


@dataclass(frozen=True)
class TableRowDifference:
    """One power flow value compared by element key."""

    quantity: str
    key: str
    unit: str
    reference: float
    value: float
    diff: float  # value - reference
    within_tolerance: bool | None
    tolerance: float | None


@dataclass(frozen=True)
class UnmatchedKeys:
    """Keys present on one side only, sorted; never ignored."""

    missing_in_comparison: list[str]
    missing_in_reference: list[str]


def compare_rows(
    quantity: str,
    unit: str,
    reference: Mapping[str, float],
    value: Mapping[str, float],
    *,
    tolerance: float | None,
) -> tuple[list[TableRowDifference], UnmatchedKeys]:
    """Compare two mappings of element key to value, row by row, sorted by key."""
    rows: list[TableRowDifference] = []
    for key in sorted(reference.keys() & value.keys(), key=in_order):
        diff = float(value[key] - reference[key])
        within = None if tolerance is None else bool(abs(diff) <= tolerance)
        rows.append(
            TableRowDifference(
                quantity=quantity,
                key=key,
                unit=unit,
                reference=float(reference[key]),
                value=float(value[key]),
                diff=diff,
                within_tolerance=within,
                tolerance=tolerance,
            )
        )
    unmatched = UnmatchedKeys(
        missing_in_comparison=sorted(reference.keys() - value.keys(), key=in_order),
        missing_in_reference=sorted(value.keys() - reference.keys(), key=in_order),
    )
    return rows, unmatched


@dataclass(frozen=True)
class EigenvaluePair:
    """Two eigenvalues matched as one mode, with frequency and damping side by
    side as the results document carries them."""

    index_ref: int
    index_new: int
    eigenvalue_ref: complex
    eigenvalue_new: complex
    distance: float
    frequency_hz_ref: float
    frequency_hz_new: float
    damping_ratio_ref: float
    damping_ratio_new: float
    within_tolerance: bool


def _representatives(z: Sequence[complex]) -> list[int]:
    """One index per mode: of a conjugate pair the member with the non-negative
    imaginary part; a real eigenvalue itself."""
    keep: list[int] = []
    for i, zi in enumerate(z):
        if zi.imag < 0.0 and any(
            abs(zj - zi.conjugate()) <= 1e-12 for zj in z
        ):
            continue
        keep.append(i)
    return keep


def _is_zero(z: complex) -> bool:
    return z.real == 0.0 and z.imag == 0.0


def _allowed_distance(reference: complex, max_distance: float) -> float:
    """How far from ``reference`` a mode of another engine may be and still be the same one."""
    return max(max_distance, MODE_SHARE * abs(reference), 1e-300)


def _hungarian(cost: _Array) -> list[tuple[int, int]]:
    """The minimum-cost one-to-one assignment of rows to columns, sorted.

    ``scipy.optimize.linear_sum_assignment``, which is compiled: a case with
    some 800 modes (Nordic 44) is matched in milliseconds, where a pure Python
    Hungarian method takes minutes. scipy comes with ANDES, which the server
    already relies on for it (``core/wrapper/eig.py``, ``core/wrapper/pflow.py``).
    Every row is matched when there are at least as many columns as rows, and
    the other way round.
    """
    from scipy.optimize import linear_sum_assignment  # type: ignore[import-untyped]

    rows, cols = linear_sum_assignment(cost)
    return sorted((int(r), int(c)) for r, c in zip(rows, cols, strict=True))


def match_eigenvalues(
    ref: Sequence[complex],
    new: Sequence[complex],
    *,
    max_distance: float = DEFAULT_MAX_MODE_DISTANCE,
    freq_tolerance_hz: float = DEFAULT_FREQ_TOLERANCE_HZ,
    damping_tolerance: float = DEFAULT_DAMPING_TOLERANCE,
    frequency_hz_ref: Sequence[float] | None = None,
    frequency_hz_new: Sequence[float] | None = None,
    damping_ratio_ref: Sequence[float] | None = None,
    damping_ratio_new: Sequence[float] | None = None,
) -> tuple[list[EigenvaluePair], list[int], list[int]]:
    """Match the modes of two eigenvalue tables; see the module docstring.

    ``frequency_hz_*`` and ``damping_ratio_*`` are the values the results
    document carries; left out they are recomputed as ``imag(z) / (2*pi)`` and
    ``-real(z) / |z|`` (a zero eigenvalue has damping ratio 1). Returns the
    pairs sorted by the reference frequency, and the unmatched indices of each
    side, sorted.
    """
    def freq(z: complex, values: Sequence[float] | None, i: int) -> float:
        if values is not None:
            return float(values[i])
        return float(z.imag / (2.0 * math.pi))

    def damp(z: complex, values: Sequence[float] | None, i: int) -> float:
        if values is not None:
            return float(values[i])
        if _is_zero(z):
            return 1.0
        return float(-z.real / abs(z))

    rep_ref = _representatives(ref)
    rep_new = _representatives(new)
    zero_ref = [i for i in rep_ref if _is_zero(ref[i])]
    zero_new = [i for i in rep_new if _is_zero(new[i])]
    osc_ref = [i for i in rep_ref if not _is_zero(ref[i])]
    osc_new = [i for i in rep_new if not _is_zero(new[i])]

    matched: list[tuple[int, int]] = []
    # Zero eigenvalues are matched among themselves, in order.
    matched.extend(zip(zero_ref, zero_new, strict=False))
    if osc_ref and osc_new:
        cost = np.array(
            [[abs(ref[i] - new[j]) for j in osc_new] for i in osc_ref],
            dtype=np.float64,
        )
        allowed = np.array([[_allowed_distance(ref[i], max_distance)] for i in osc_ref])
        # A pair farther apart than it may be costs as much as any other such pair and
        # more than all that are not, so none of those is given up for it; the drop below
        # leaves it unmatched.
        too_far = float(min(len(osc_ref), len(osc_new)) + 1)
        for r, c in _hungarian(np.where(cost <= allowed, cost / allowed, too_far)):
            matched.append((osc_ref[r], osc_new[c]))
    pairs: list[EigenvaluePair] = []
    used_ref: set[int] = set()
    used_new: set[int] = set()
    for i, j in matched:
        distance = abs(ref[i] - new[j])
        if distance > _allowed_distance(ref[i], max_distance):
            continue  # unmatched on both sides
        used_ref.add(i)
        used_new.add(j)
        fr = freq(ref[i], frequency_hz_ref, i)
        fn = freq(new[j], frequency_hz_new, j)
        dr = damp(ref[i], damping_ratio_ref, i)
        dn = damp(new[j], damping_ratio_new, j)
        pairs.append(
            EigenvaluePair(
                index_ref=i,
                index_new=j,
                eigenvalue_ref=ref[i],
                eigenvalue_new=new[j],
                distance=float(distance),
                frequency_hz_ref=fr,
                frequency_hz_new=fn,
                damping_ratio_ref=dr,
                damping_ratio_new=dn,
                within_tolerance=bool(
                    abs(fn - fr) <= freq_tolerance_hz
                    and abs(dn - dr) <= damping_tolerance
                ),
            )
        )
    pairs.sort(key=lambda pair: pair.frequency_hz_ref)
    # A conjugate pair is one mode: only the representatives can be unmatched.
    unmatched_ref = sorted(i for i in rep_ref if i not in used_ref)
    unmatched_new = sorted(j for j in rep_new if j not in used_new)
    return pairs, unmatched_ref, unmatched_new


def _asked_until(study: Mapping[str, object] | None) -> float | None:
    """The end time a study asked for, where it says one."""
    options = (study or {}).get("options")
    end = options.get("t_end") if isinstance(options, Mapping) else None
    return float(end) if isinstance(end, int | float) and math.isfinite(end) else None


def _events_of(study: Mapping[str, object] | None) -> tuple[float, ...]:
    """When the disturbances of a study act, each instant once."""
    acting = (study or {}).get("disturbances")
    found = {
        float(at)
        for item in (acting if isinstance(acting, list) else [])
        if isinstance(item, Mapping)
        for at in (item.get("t"), item.get("t_on"), item.get("t_clear"))
        if isinstance(at, int | float) and math.isfinite(at)
    }
    return tuple(sorted(found))


def _trips_of(study: Mapping[str, object] | None) -> dict[str, float]:
    """When each unit a study trips goes, the first time."""
    acting = (study or {}).get("disturbances")
    found: dict[str, float] = {}
    for item in acting if isinstance(acting, list) else []:
        if isinstance(item, Mapping) and item.get("kind") == "gen_trip":
            unit, at = str(item.get("target") or "").split("/", 1)[0], item.get("t")
            if unit and isinstance(at, int | float) and math.isfinite(at):
                found[unit] = min(float(at), found.get(unit, math.inf))
    return found


def _until(at: float | None, t: Sequence[float], y: Sequence[Any]) -> tuple[Sequence[float], Sequence[Any]]:
    """A series before the instant ``at``, whole where there is none."""
    if at is None:
        return t, y
    kept = [(a, b) for a, b in zip(t, y, strict=True) if a < at]
    return [a for a, _ in kept], [b for _, b in kept]


@dataclass(frozen=True)
class ComparisonInput:
    """The part of a results document comparison reads."""

    engine: EngineBlock
    series: list[Series] = field(default_factory=list)
    pflow: PflowTable | None = None
    eigenvalues: list[EigenvalueRow] | None = None
    opf: OpfTable | None = None
    short_circuit: ShortCircuitTable | None = None
    matrix: MatrixTable | None = None
    #: When something is switched in the run, in seconds.
    events: tuple[float, ...] = ()
    #: When each unit that trips in the run goes, in seconds, by its key.
    trips: Mapping[str, float] = field(default_factory=dict)
    #: When the run was asked to end, in seconds; ``None`` where the study does not say.
    asked_until: float | None = None

    @classmethod
    def from_document(cls, doc: ResultsDocument) -> ComparisonInput:
        """Read every comparable table without requiring the newer tables."""
        return cls(
            engine=doc.engine,
            series=list(doc.series),
            pflow=doc.tables.pflow,
            eigenvalues=(
                None
                if doc.tables.eig is None
                else list(doc.tables.eig.eigenvalues)
            ),
            opf=doc.tables.opf,
            short_circuit=doc.tables.short_circuit,
            matrix=doc.tables.matrix,
            events=_events_of(doc.study),
            trips=_trips_of(doc.study),
            asked_until=_asked_until(doc.study),
        )


@dataclass(frozen=True)
class NotComparable:
    """A pair of values that cannot be compared, with the reason."""

    quantity: str
    key: str
    reason: str


@dataclass(frozen=True)
class PflowComparison:
    """The power flow comparison, always shown first."""

    converged_reference: bool
    converged_comparison: bool
    rows: list[TableRowDifference]
    unmatched: UnmatchedKeys
    not_comparable: list[NotComparable] = field(default_factory=list)


@dataclass(frozen=True)
class ObjectiveDifference:
    """The OPF objective difference, relative to the reference objective."""

    reference: float
    value: float
    diff: float
    relative_diff: float | None
    within_tolerance: bool
    tolerance: float


@dataclass(frozen=True)
class OpfComparison:
    """The OPF values compared by key, with nulls reported separately."""

    rows: list[TableRowDifference]
    unmatched: UnmatchedKeys
    not_comparable: list[NotComparable]
    objective: ObjectiveDifference | None
    notes: list[str]


@dataclass(frozen=True)
class ShortCircuitComparison:
    """The short-circuit currents and powers compared by bus key."""

    rows: list[TableRowDifference]
    unmatched: UnmatchedKeys
    notes: list[str]


@dataclass(frozen=True)
class MatrixEntryDifference:
    """One real or imaginary matrix entry difference."""

    row_key: str
    col_key: str
    part: str
    reference: float
    value: float
    diff: float
    within_tolerance: bool
    tolerance: float


@dataclass(frozen=True)
class MatrixComparison:
    """A matrix comparison bounded to the largest entry differences."""

    kind: str
    differences: list[MatrixEntryDifference]
    outside_tolerance: int
    compared_entries: int
    unmatched_rows: UnmatchedKeys
    unmatched_cols: UnmatchedKeys
    notes: list[str]


@dataclass(frozen=True)
class ComparisonResult:
    """The whole comparison: power flow first, then series, then eigenvalues."""

    engine_reference: EngineBlock
    engine_comparison: EngineBlock
    operating_point_differs: bool
    power_flow: PflowComparison | None
    series: list[SeriesDifference]
    not_comparable: list[NotComparable]
    unmatched_series_reference: list[str]
    unmatched_series_comparison: list[str]
    eigenvalues: list[EigenvaluePair]
    unmatched_eigenvalues_reference: list[int]
    unmatched_eigenvalues_comparison: list[int]
    errors: list[str]
    opf: OpfComparison | None = None
    short_circuit: ShortCircuitComparison | None = None
    matrix: MatrixComparison | None = None
    #: The switching instants whose step the series were compared without.
    events: list[float] = field(default_factory=list)
    #: When each unit that tripped went. Its series were compared until then.
    tripped: dict[str, float] = field(default_factory=dict)
    #: The part of the run the series were compared over; ``None`` when that is all of it.
    covered: Covered | None = None


def _pflow_mappings(
    table: PflowTable,
) -> list[tuple[str, str, str, dict[str, float | None]]]:
    """The table as nullable mappings, retaining DC rows whose Q is null."""
    return [
        ("buses", "voltage", "pu", {row.key: row.v_pu for row in table.buses}),
        ("buses", "angle", "rad", {row.key: row.angle_rad for row in table.buses}),
        ("branches", "p_from", "MW", {row.key: row.p_from_mw for row in table.branches}),
        ("branches", "q_from", "MVAr", {row.key: row.q_from_mvar for row in table.branches}),
        ("generators", "p", "MW", {row.key: row.p_mw for row in table.generators}),
        ("generators", "q", "MVAr", {row.key: row.q_mvar for row in table.generators}),
        ("loads", "p", "MW", {row.key: row.p_mw for row in table.loads}),
        ("loads", "q", "MVAr", {row.key: row.q_mvar for row in table.loads}),
    ]


def _compare_nullable_rows(
    quantity: str,
    unit: str,
    reference: Mapping[str, float | None],
    value: Mapping[str, float | None],
    *,
    tolerance: float | None,
) -> tuple[list[TableRowDifference], UnmatchedKeys, list[NotComparable]]:
    """Compare present numbers and list a null on one side separately.

    Key sets are compared before nulls are removed, so a DC reactive value is
    not misreported as an unmatched generator, branch or load. Where neither side has
    a value (the reactive power of two DC solutions) there is nothing to compare, and
    nothing to say.
    """
    unmatched = UnmatchedKeys(
        missing_in_comparison=sorted(reference.keys() - value.keys(), key=in_order),
        missing_in_reference=sorted(value.keys() - reference.keys(), key=in_order),
    )
    comparable_ref: dict[str, float] = {}
    comparable_new: dict[str, float] = {}
    not_comparable: list[NotComparable] = []
    for key in sorted(reference.keys() & value.keys(), key=in_order):
        ref_value = reference[key]
        new_value = value[key]
        if ref_value is None and new_value is None:
            continue
        if ref_value is None or new_value is None:
            not_comparable.append(
                NotComparable(
                    quantity=quantity,
                    key=key,
                    reason="only one of the two results has a value",
                )
            )
        else:
            comparable_ref[key] = ref_value
            comparable_new[key] = new_value
    rows, _ = compare_rows(
        quantity, unit, comparable_ref, comparable_new, tolerance=tolerance
    )
    return rows, unmatched, not_comparable


#: A unit at its limit behind a line at its limit, or a load that ends just where a unit does.
ONE_PLAN_TWO_PRICES = (
    "The two give one plan at one cost and differ in the price of some buses. Where limits meet, "
    "as a unit and the one line it feeds both at theirs, every price in a range is right and each "
    "engine gives one of them."
)


def _opf_comparison(
    reference: OpfTable,
    comparison: OpfTable,
    tolerances: Mapping[str, float],
) -> OpfComparison:
    """Compare OPF rows with the analysis-specific P, price and objective bands."""
    mappings_ref: list[tuple[str, str, str, dict[str, float | None]]] = [
        ("generators", "p", "MW", {row.key: row.p_mw for row in reference.generators}),
        ("generators", "q", "MVAr", {row.key: row.q_mvar for row in reference.generators}),
        ("buses", "voltage", "pu", {row.key: row.v_pu for row in reference.buses}),
        ("buses", "angle", "rad", {row.key: row.angle_rad for row in reference.buses}),
        ("buses", "price", "$/MWh", {row.key: row.price_usd_mwh for row in reference.buses}),
        ("branches", "p_from", "MW", {row.key: row.p_from_mw for row in reference.branches}),
        ("branches", "loading", "%", {row.key: row.loading_pct for row in reference.branches}),
    ]
    mappings_new: list[tuple[str, str, str, dict[str, float | None]]] = [
        ("generators", "p", "MW", {row.key: row.p_mw for row in comparison.generators}),
        ("generators", "q", "MVAr", {row.key: row.q_mvar for row in comparison.generators}),
        ("buses", "voltage", "pu", {row.key: row.v_pu for row in comparison.buses}),
        ("buses", "angle", "rad", {row.key: row.angle_rad for row in comparison.buses}),
        ("buses", "price", "$/MWh", {row.key: row.price_usd_mwh for row in comparison.buses}),
        ("branches", "p_from", "MW", {row.key: row.p_from_mw for row in comparison.branches}),
        ("branches", "loading", "%", {row.key: row.loading_pct for row in comparison.branches}),
    ]
    rows: list[TableRowDifference] = []
    not_comparable: list[NotComparable] = []
    missing_in_comparison: list[str] = []
    missing_in_reference: list[str] = []
    for (part, quantity, unit, ref_map), (_, _, _, new_map) in zip(
        mappings_ref, mappings_new, strict=True
    ):
        default = DEFAULT_TOLERANCES.get(quantity)
        if part == "generators" and quantity == "p":
            default = OPF_GENERATOR_P_TOLERANCE_MW
        elif quantity == "price":
            default = OPF_PRICE_TOLERANCE_USD_MWH
        part_rows, unmatched, part_nulls = _compare_nullable_rows(
            quantity,
            unit,
            ref_map,
            new_map,
            tolerance=tolerances.get(quantity, default),
        )
        rows.extend(part_rows)
        not_comparable.extend(part_nulls)
        missing_in_comparison.extend(unmatched.missing_in_comparison)
        missing_in_reference.extend(unmatched.missing_in_reference)

    objective: ObjectiveDifference | None = None
    ref_objective = reference.objective_usd_h
    new_objective = comparison.objective_usd_h
    if ref_objective is None and new_objective is None:
        pass
    elif ref_objective is None or new_objective is None:
        not_comparable.append(
            NotComparable(
                quantity="objective",
                key="opf",
                reason="only one of the two results has a value",
            )
        )
    else:
        diff = new_objective - ref_objective
        relative: float | None
        if ref_objective == 0.0:
            # No ratio to a zero objective: only an equal one is within it.
            relative = 0.0 if diff == 0.0 else None
        else:
            relative = abs(diff) / abs(ref_objective)
        tolerance = tolerances.get("objective", OPF_OBJECTIVE_RELATIVE_TOLERANCE)
        objective = ObjectiveDifference(
            reference=ref_objective,
            value=new_objective,
            diff=diff,
            relative_diff=relative,
            within_tolerance=relative is not None and relative <= tolerance,
            tolerance=tolerance,
        )
    notes: list[str] = []
    if reference.network_model != comparison.network_model:
        notes.append(
            "OPF network models differ: "
            f"{reference.network_model} and {comparison.network_model}"
        )
    if (
        reference.network_model == comparison.network_model
        and objective is not None
        and objective.within_tolerance
    ):
        off = {row.quantity for row in rows if row.within_tolerance is False}
        if any(row.unit == "MW" and row.within_tolerance is False for row in rows):
            notes.append(
                "The two costs are within the tolerance of each other, so the case has more than one "
                "dispatch at about the least cost and each engine gives one of them. The flows, "
                "angles and prices follow the dispatch."
            )
        elif "price" in off:
            notes.append(ONE_PLAN_TWO_PRICES)
    return OpfComparison(
        rows=rows,
        unmatched=UnmatchedKeys(
            missing_in_comparison=sorted(set(missing_in_comparison), key=in_order),
            missing_in_reference=sorted(set(missing_in_reference), key=in_order),
        ),
        not_comparable=not_comparable,
        objective=objective,
        notes=notes,
    )


def _short_circuit_comparison(
    reference: ShortCircuitTable, comparison: ShortCircuitTable
) -> ShortCircuitComparison:
    """Compare fault currents to five percent of each reference current."""
    ref_buses = {row.key: row for row in reference.buses}
    new_buses = {row.key: row for row in comparison.buses}
    rows: list[TableRowDifference] = []
    one_sided: list[str] = []
    for key in sorted(ref_buses.keys() & new_buses.keys(), key=in_order):
        ref_row = ref_buses[key]
        new_row = new_buses[key]
        if ref_row.ik_ka is None or new_row.ik_ka is None:
            if ref_row.ik_ka is not new_row.ik_ka:
                one_sided.append(key)
            continue
        assert ref_row.sk_mva is not None and new_row.sk_mva is not None  # noqa: S101
        current_diff = new_row.ik_ka - ref_row.ik_ka
        current_tolerance = SHORT_CIRCUIT_RELATIVE_TOLERANCE * abs(ref_row.ik_ka)
        rows.append(
            TableRowDifference(
                quantity="ik",
                key=key,
                unit="kA",
                reference=ref_row.ik_ka,
                value=new_row.ik_ka,
                diff=current_diff,
                within_tolerance=abs(current_diff) <= current_tolerance,
                tolerance=current_tolerance,
            )
        )
        power_diff = new_row.sk_mva - ref_row.sk_mva
        rows.append(
            TableRowDifference(
                quantity="sk",
                key=key,
                unit="MVA",
                reference=ref_row.sk_mva,
                value=new_row.sk_mva,
                diff=power_diff,
                within_tolerance=None,
                tolerance=None,
            )
        )
    notes: list[str] = []
    if reference.method != comparison.method:
        notes.append(
            "The two follow different methods, so their currents are not meant to be equal: "
            f"{reference.method}, and {comparison.method}."
        )
    if one_sided:
        notes.append(f"only one of the results has a fault current at {named(one_sided)}")
    return ShortCircuitComparison(
        rows=rows,
        unmatched=UnmatchedKeys(
            missing_in_comparison=sorted(ref_buses.keys() - new_buses.keys(), key=in_order),
            missing_in_reference=sorted(new_buses.keys() - ref_buses.keys(), key=in_order),
        ),
        notes=notes,
    )


def _matrix_components(table: MatrixTable) -> list[tuple[str, NDArray[np.float64]]]:
    """The numbers of a matrix: its values, or its real and its imaginary parts.

    A factor with no value is not a number here.
    """
    parts = (("values", table.values), ("re", table.re), ("im", table.im))
    shape = (len(table.row_keys), len(table.col_keys))
    return [
        (name, np.array(part, dtype=float).reshape(shape)) for name, part in parts if part is not None
    ]


def _zero_column(table: MatrixTable, values: NDArray[np.float64]) -> str | None:
    """The first all-zero column of a PTDF, which identifies its reference bus."""
    zero = np.flatnonzero(np.all(np.abs(values) <= 1e-12, axis=0))
    return table.col_keys[int(zero[0])] if zero.size else None


def _shared(
    reference: Sequence[str], comparison: Sequence[str]
) -> tuple[list[int], list[int], list[str]]:
    """Where the keys of both axes stand on each, and the keys, in the order of the first."""
    place = {key: i for i, key in enumerate(comparison)}
    keys = [key for key in reference if key in place]
    return (
        [i for i, key in enumerate(reference) if key in place],
        [place[key] for key in keys],
        keys,
    )


def _matrix_comparison(reference: MatrixTable, comparison: MatrixTable) -> MatrixComparison:
    """Compare shared matrix entries and return only the fifty largest differences."""
    unmatched_rows = UnmatchedKeys(
        missing_in_comparison=sorted(set(reference.row_keys) - set(comparison.row_keys), key=in_order),
        missing_in_reference=sorted(set(comparison.row_keys) - set(reference.row_keys), key=in_order),
    )
    unmatched_cols = UnmatchedKeys(
        missing_in_comparison=sorted(set(reference.col_keys) - set(comparison.col_keys), key=in_order),
        missing_in_reference=sorted(set(comparison.col_keys) - set(reference.col_keys), key=in_order),
    )
    notes: list[str] = []
    if reference.kind != comparison.kind:
        notes.append(f"matrix kinds differ: {reference.kind} and {comparison.kind}")
        return MatrixComparison(
            kind=reference.kind,
            differences=[],
            outside_tolerance=0,
            compared_entries=0,
            unmatched_rows=unmatched_rows,
            unmatched_cols=unmatched_cols,
            notes=notes,
        )
    ref_components = _matrix_components(reference)
    new_components = _matrix_components(comparison)
    if not ref_components or [name for name, _ in ref_components] != [
        name for name, _ in new_components
    ]:
        notes.append("a matrix component is absent, so its entries cannot be compared")
        return MatrixComparison(
            kind=reference.kind,
            differences=[],
            outside_tolerance=0,
            compared_entries=0,
            unmatched_rows=unmatched_rows,
            unmatched_cols=unmatched_cols,
            notes=notes,
        )

    ref_rows, new_rows, row_keys = _shared(reference.row_keys, comparison.row_keys)
    ref_cols, new_cols, col_keys = _shared(reference.col_keys, comparison.col_keys)
    rebase = False
    if reference.kind in ("ptdf", "otdf") and col_keys:
        ref_zero = _zero_column(reference, ref_components[0][1])
        new_zero = _zero_column(comparison, new_components[0][1])
        rebase = ref_zero is not None and new_zero is not None and ref_zero != new_zero
        if rebase:
            notes.append(
                f"PTDF reference buses differ: {ref_zero} and {new_zero}; "
                f"each row is compared less its value at common column {col_keys[0]}, "
                "because a PTDF is defined only up to the reference bus"
            )

    differences: list[MatrixEntryDifference] = []
    outside = no_value = compared = 0
    for (part, ref_all), (_, new_all) in zip(ref_components, new_components, strict=True):
        ref_values = ref_all[np.ix_(ref_rows, ref_cols)]
        new_values = new_all[np.ix_(new_rows, new_cols)]
        # A factor with no value in one of them: said below, not compared.
        no_value += int(np.count_nonzero(np.isnan(ref_values) != np.isnan(new_values)))
        if rebase:
            ref_values = ref_values - np.nan_to_num(ref_values[:, :1])
            new_values = new_values - np.nan_to_num(new_values[:, :1])
        diff = new_values - ref_values
        size = np.abs(diff).ravel()
        there = np.flatnonzero(~np.isnan(size))
        compared += there.size
        outside += int(np.count_nonzero(size[there] > MATRIX_ABSOLUTE_TOLERANCE))
        largest = there[np.argsort(-size[there], kind="stable")[:MAX_MATRIX_DIFFERENCES]]
        for i, j in zip(*np.unravel_index(largest, diff.shape), strict=True):
            differences.append(
                MatrixEntryDifference(
                    row_key=row_keys[i],
                    col_key=col_keys[j],
                    part=part,
                    reference=float(ref_values[i, j]),
                    value=float(new_values[i, j]),
                    diff=float(diff[i, j]),
                    within_tolerance=bool(abs(diff[i, j]) <= MATRIX_ABSOLUTE_TOLERANCE),
                    tolerance=MATRIX_ABSOLUTE_TOLERANCE,
                )
            )
    if no_value:
        notes.append(f"{no_value} entries have a value in one matrix only and are not compared")
    differences.sort(key=lambda row: (-abs(row.diff), row.row_key, row.col_key, row.part))
    return MatrixComparison(
        kind=reference.kind,
        differences=differences[:MAX_MATRIX_DIFFERENCES],
        outside_tolerance=outside,
        compared_entries=compared,
        unmatched_rows=unmatched_rows,
        unmatched_cols=unmatched_cols,
        notes=notes,
    )


def compare_documents(
    reference: ComparisonInput,
    comparison: ComparisonInput,
    *,
    tolerances: Mapping[str, float],
    freq_tolerance_hz: float = DEFAULT_FREQ_TOLERANCE_HZ,
    damping_tolerance: float = DEFAULT_DAMPING_TOLERANCE,
    max_mode_distance: float = DEFAULT_MAX_MODE_DISTANCE,
    islands: Mapping[str, int] | None = None,
) -> ComparisonResult:
    """Compare two results documents; see the module docstring.

    ``islands`` names the island of each bus and unit by its key. Left out, the case is
    taken to be one.

    The power flow comparison comes first, then the series, then the
    eigenvalues. A series that cannot be compared (times that run backwards,
    too few usable samples, no overlap) does not fail the request: it is listed
    in ``not_comparable`` with the reason. A unit mismatch on a pair raises
    :class:`CompareError`, because the two documents disagree about what the
    number is.
    """
    errors: list[str] = []
    power_flow: PflowComparison | None = None
    operating_point_differs = False
    if reference.pflow is not None and comparison.pflow is not None:
        rows: list[TableRowDifference] = []
        missing_in_comparison: list[str] = []
        missing_in_reference: list[str] = []
        pflow_not_comparable: list[NotComparable] = []
        comparison_mappings = _pflow_mappings(comparison.pflow)
        for part, quantity, unit, ref_map in _pflow_mappings(reference.pflow):
            new_map: dict[str, float | None] = {}
            for new_part, q, u, m in comparison_mappings:
                if new_part == part and q == quantity and u == unit:
                    new_map = m
                    break
            tolerance = tolerances.get(quantity, DEFAULT_TOLERANCES.get(quantity))
            part_rows, unmatched, part_nulls = _compare_nullable_rows(
                quantity, unit, ref_map, new_map, tolerance=tolerance
            )
            rows.extend(part_rows)
            pflow_not_comparable.extend(part_nulls)
            missing_in_comparison.extend(unmatched.missing_in_comparison)
            missing_in_reference.extend(unmatched.missing_in_reference)
        power_flow = PflowComparison(
            converged_reference=reference.pflow.converged,
            converged_comparison=comparison.pflow.converged,
            rows=rows,
            unmatched=UnmatchedKeys(
                missing_in_comparison=sorted(set(missing_in_comparison), key=in_order),
                missing_in_reference=sorted(set(missing_in_reference), key=in_order),
            ),
            not_comparable=pflow_not_comparable,
        )
        operating_point_differs = any(
            row.within_tolerance is False for row in rows
        ) or reference.pflow.converged != comparison.pflow.converged

    ref_series = {(s.quantity, s.of): s for s in reference.series}
    new_series = {(s.quantity, s.of): s for s in comparison.series}
    events = sorted({*reference.events, *comparison.events})
    trips = {**comparison.trips, **reference.trips}
    series_rows: list[SeriesDifference] = []
    not_comparable: list[NotComparable] = []
    shared = ref_series.keys() & new_series.keys()
    whole = {
        pair
        for pair in shared
        if pair[0] in _ANGLES and _whole(ref_series[pair]) and _whole(new_series[pair])
    }
    ref_angles, new_angles = _own_frames((ref_series, new_series), shared, whole, islands or {})
    for pair_key in sorted(shared, key=lambda pair: (pair[0], in_order(pair[1]))):
        quantity, of = pair_key
        ref_s = ref_series[pair_key]
        new_s = new_series[pair_key]
        if quantity == "state" or quantity.startswith("state"):
            not_comparable.append(
                NotComparable(
                    quantity=quantity,
                    key=of,
                    reason="state series are an engine's raw state and are never compared",
                )
            )
            continue
        if ref_s.unit != new_s.unit:
            raise CompareError(
                f"series {of} ({quantity}) has unit {ref_s.unit} in the reference "
                f"and {new_s.unit} in the comparison; they must match"
            )
        tolerance = tolerances.get(quantity, DEFAULT_TOLERANCES.get(quantity))
        gone = trips.get(of.split("/", 1)[0])
        t_ref, y_ref = _until(gone, ref_s.t, ref_angles.get(pair_key, ref_s.y))
        t_new, y_new = _until(gone, new_s.t, new_angles.get(pair_key, new_s.y))
        try:
            series_rows.append(
                compare_series(
                    quantity,
                    of,
                    ref_s.unit,
                    t_ref,
                    y_ref,
                    t_new,
                    y_new,
                    tolerance=tolerance,
                    events=events,
                )
            )
        except CompareError as exc:
            errors.append(str(exc))
            not_comparable.append(
                NotComparable(quantity=quantity, key=of, reason=str(exc))
            )
    unmatched_series_reference = sorted(
        f"{quantity}|{of}" for (quantity, of) in ref_series.keys() - new_series.keys()
    )
    unmatched_series_comparison = sorted(
        f"{quantity}|{of}" for (quantity, of) in new_series.keys() - ref_series.keys()
    )

    eigen_pairs: list[EigenvaluePair] = []
    unmatched_eig_ref: list[int] = []
    unmatched_eig_new: list[int] = []
    if reference.eigenvalues is not None and comparison.eigenvalues is not None:
        ref_z = [complex(row.re, row.im) for row in reference.eigenvalues]
        new_z = [complex(row.re, row.im) for row in comparison.eigenvalues]
        eigen_pairs, unmatched_eig_ref, unmatched_eig_new = match_eigenvalues(
            ref_z,
            new_z,
            max_distance=max_mode_distance,
            freq_tolerance_hz=freq_tolerance_hz,
            damping_tolerance=damping_tolerance,
            frequency_hz_ref=[row.frequency_hz for row in reference.eigenvalues],
            frequency_hz_new=[row.frequency_hz for row in comparison.eigenvalues],
            damping_ratio_ref=[row.damping_ratio for row in reference.eigenvalues],
            damping_ratio_new=[row.damping_ratio for row in comparison.eigenvalues],
        )

    opf: OpfComparison | None = None
    if reference.opf is not None and comparison.opf is not None:
        opf = _opf_comparison(reference.opf, comparison.opf, tolerances)
    short_circuit: ShortCircuitComparison | None = None
    if reference.short_circuit is not None and comparison.short_circuit is not None:
        short_circuit = _short_circuit_comparison(
            reference.short_circuit, comparison.short_circuit
        )
    matrix: MatrixComparison | None = None
    if reference.matrix is not None and comparison.matrix is not None:
        matrix = _matrix_comparison(reference.matrix, comparison.matrix)

    return ComparisonResult(
        engine_reference=reference.engine,
        engine_comparison=comparison.engine,
        operating_point_differs=operating_point_differs,
        power_flow=power_flow,
        series=series_rows,
        not_comparable=not_comparable,
        unmatched_series_reference=unmatched_series_reference,
        unmatched_series_comparison=unmatched_series_comparison,
        eigenvalues=eigen_pairs,
        unmatched_eigenvalues_reference=unmatched_eig_ref,
        unmatched_eigenvalues_comparison=unmatched_eig_new,
        errors=errors,
        opf=opf,
        short_circuit=short_circuit,
        matrix=matrix,
        events=events if series_rows else [],
        tripped=trips if series_rows else {},
        covered=covered_time(
            [
                (
                    (ref_series[row.quantity, row.key].t, ref_series[row.quantity, row.key].y),
                    (new_series[row.quantity, row.key].t, new_series[row.quantity, row.key].y),
                )
                for row in series_rows
            ],
            max((asked for side in (reference, comparison) if (asked := side.asked_until)), default=None),
        ),
    )
