"""The pure comparison functions of ``tensa.engines.compare``.

Every expected number is worked out by hand beside its assertion, never by
calling the code under test twice.
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from tensa.engines.compare import (
    DEFAULT_TOLERANCES,
    CompareError,
    ComparisonInput,
    SeriesDifference,
    clean_series,
    compare_documents,
    compare_rows,
    compare_series,
    match_eigenvalues,
    wrap_angle,
)
from tensa.engines.results_doc import (
    EngineBlock,
    PflowBusRow,
    PflowGeneratorRow,
    PflowLoadRow,
    PflowTable,
    ResultsDocument,
    ResultsTables,
    Series,
)

pytestmark = pytest.mark.unit


def test_elements_are_in_the_order_of_their_numbers() -> None:
    values = dict.fromkeys(["bus:10", "bus:9", "gen:2-1", "bus:100", "bus:9~2", "9", "branch:2-10-1", "branch:2-9-1"], 1.0)
    rows, _ = compare_rows("voltage", "pu", values, values, tolerance=0.0)
    assert [row.key for row in rows] == [
        "9", "branch:2-9-1", "branch:2-10-1", "bus:9", "bus:9~2", "bus:10", "bus:100", "gen:2-1",
    ]


def test_clean_series_drops_nonfinite_and_keeps_steps() -> None:
    t, y = clean_series([0.0, 1.0, 1.0, 2.0, 3.0], [0.0, 1.0, 9.0, None, 4.0])

    assert list(t) == [0.0, 1.0, 1.0, 3.0]
    assert list(y) == [0.0, 1.0, 9.0, 4.0]


def test_clean_series_rejects_unequal_lengths() -> None:
    with pytest.raises(CompareError, match="same length"):
        clean_series([0.0, 1.0, 2.0], [0.0, 1.0])


def test_clean_series_rejects_decreasing_times() -> None:
    with pytest.raises(CompareError, match="t must not decrease"):
        clean_series([0.0, 2.0, 1.0], [0.0, 1.0, 2.0])


def test_wrap_angle_into_minus_pi_pi() -> None:
    assert wrap_angle(0.1 - 2.0 * math.pi) == pytest.approx(0.1)
    assert wrap_angle(math.pi) == pytest.approx(-math.pi)
    assert wrap_angle(-math.pi) == pytest.approx(-math.pi)


def test_compare_series_time_weighted_rms() -> None:
    # Reference y = 0 at t = 0, 1, 2; comparison y = 1 at t = 0 and t = 0.1,
    # then y = 0 from t = 1 on. The dense pair of samples near 0 must not
    # weigh more than its time: d is 1 on [0, 0.5] by interpolation (the
    # comparison line falls from 1 at 0.1 to 0 at 1, crossing 0.5 at 0.55),
    # so the integral of d^2 is worked out exactly below.
    # comparison on the union grid [0, 0.1, 1, 2]: [1, 1, 0, 0]
    # d = [1, 1, 0, 0]; trapezoids: [0, 0.1]: 0.1 * (1+1)/2 = 0.1;
    # [0.1, 1]: 0.9 * (1+0)/2 = 0.45; [1, 2]: 0. Integral = 0.55, span = 2.
    diff = compare_series(
        "voltage",
        "bus:1",
        "pu",
        [0.0, 1.0, 2.0],
        [0.0, 0.0, 0.0],
        [0.0, 0.1, 1.0, 2.0],
        [1.0, 1.0, 0.0, 0.0],
        tolerance=2.0,
    )

    assert diff.rms_diff == pytest.approx(math.sqrt(0.55 / 2.0))
    assert diff.max_diff == pytest.approx(1.0)
    assert diff.max_diff_t == pytest.approx(0.0)
    assert diff.t_start == 0.0
    assert diff.t_end == 2.0
    assert diff.samples == 4
    assert diff.within_tolerance is True


def test_compare_series_linear_interpolation_between_grids() -> None:
    # reference y = x on [0, 1, 2]; comparison y = x + 0.1 on [0, 0.5, 1, 1.5, 2].
    # d is 0.1 everywhere; integral of d^2 over [0, 2] is 0.02, span 2.
    diff = compare_series(
        "voltage",
        "bus:1",
        "pu",
        [0.0, 1.0, 2.0],
        [0.0, 1.0, 2.0],
        [0.0, 0.5, 1.0, 1.5, 2.0],
        [0.1, 0.6, 1.1, 1.6, 2.1],
        tolerance=0.05,
    )

    assert diff.max_diff == pytest.approx(0.1)
    assert diff.rms_diff == pytest.approx(0.1)
    assert diff.samples == 5
    assert diff.within_tolerance is False
    assert diff.tolerance == 0.05


def test_compare_series_swing_of_reference() -> None:
    diff = compare_series(
        "rotor_speed",
        "gen:1-1",
        "pu",
        [0.0, 1.0, 2.0],
        [1.0, -1.0, 0.5],
        [0.0, 1.0, 2.0],
        [1.0, -1.0, 0.5],
        tolerance=1e-3,
    )

    assert diff.swing_ref == pytest.approx(2.0)  # 1.0 - (-1.0)
    assert diff.max_diff == 0.0
    assert diff.rms_diff == 0.0
    assert diff.within_tolerance is True


def test_compare_series_truncates_to_overlap_and_reports_bounds() -> None:
    # The reference spikes to 100 at t = 9.5, outside the comparison's range;
    # the overlap is [2, 8] and the spike must not count.
    diff = compare_series(
        "voltage",
        "bus:1",
        "pu",
        [0.0, 2.0, 8.0, 9.5, 10.0],
        [1.0, 1.0, 1.0, 100.0, 1.0],
        [2.0, 5.0, 8.0],
        [1.0, 1.0, 1.0],
        tolerance=1.0,
    )

    assert diff.t_start == 2.0
    assert diff.t_end == 8.0
    assert diff.max_diff == pytest.approx(0.0)


def test_compare_series_no_overlap_is_an_error() -> None:
    with pytest.raises(CompareError, match="do not overlap"):
        compare_series(
            "voltage",
            "bus:1",
            "pu",
            [0.0, 1.0],
            [0.0, 1.0],
            [2.0, 3.0],
            [0.0, 1.0],
            tolerance=1.0,
        )


def test_compare_series_single_common_instant() -> None:
    # Overlap of zero length at t = 2: the RMS is the absolute difference there.
    diff = compare_series(
        "voltage",
        "bus:1",
        "pu",
        [0.0, 2.0],
        [0.0, 1.0],
        [2.0, 3.0],
        [1.5, 2.0],
        tolerance=1.0,
    )

    assert diff.t_start == 2.0
    assert diff.t_end == 2.0
    assert diff.max_diff == pytest.approx(0.5)  # 1.5 - 1.0
    assert diff.rms_diff == pytest.approx(0.5)


def test_compare_series_step_uses_both_sides_for_the_maximum() -> None:
    # A step at t = 1 in the comparison: left value 0, right value 2. The
    # reference is 0 throughout. The difference at the step is 0 on the left
    # and 2 on the right; the larger counts.
    diff = compare_series(
        "voltage",
        "bus:1",
        "pu",
        [0.0, 1.0, 2.0],
        [0.0, 0.0, 0.0],
        [0.0, 1.0, 1.0, 2.0],
        [0.0, 0.0, 2.0, 2.0],
        tolerance=1.0,
    )

    assert diff.max_diff == pytest.approx(2.0)
    # From the step on, d is 2: integral over [1, 2] of 4 dt is 4; before it 0.
    # span 2, rms = sqrt(4 / 2) = sqrt(2).
    assert diff.rms_diff == pytest.approx(math.sqrt(2.0))


def test_compare_series_gap_splits_and_reduces_the_span() -> None:
    # The comparison has a gap over (1, 3): nothing is compared there, and the
    # span is reduced accordingly. d is 1 on [0, 1] and 0 on [3, 4].
    # integral = 1 * 1 + 0 = 1; span = 1 + 1 = 2; rms = sqrt(0.5).
    diff = compare_series(
        "voltage",
        "bus:1",
        "pu",
        [0.0, 1.0, 2.0, 3.0, 4.0],
        [0.0, 0.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 2.0, 3.0, 4.0],
        [1.0, 1.0, None, 0.0, 0.0],
        tolerance=2.0,
    )

    assert diff.rms_diff == pytest.approx(math.sqrt(0.5))
    assert diff.max_diff == pytest.approx(1.0)


def test_compare_series_angles_are_wrapped() -> None:
    # 0.1 rad against 2*pi + 0.05 rad: the wrapped difference is -0.05 rad.
    diff = compare_series(
        "rotor_angle",
        "gen:1-1",
        "rad",
        [0.0, 1.0],
        [0.1, 0.1],
        [0.0, 1.0],
        [2.0 * math.pi + 0.05, 2.0 * math.pi + 0.05],
        tolerance=0.1,
    )

    assert diff.max_diff == pytest.approx(0.05)
    assert diff.rms_diff == pytest.approx(0.05)
    assert diff.within_tolerance is True


def test_compare_series_tolerance_boundary() -> None:
    diff = compare_series(
        "voltage",
        "bus:1",
        "pu",
        [0.0, 1.0],
        [0.0, 0.0],
        [0.0, 1.0],
        [0.5, 0.5],
        tolerance=0.5,
    )
    assert diff.within_tolerance is True

    over = compare_series(
        "voltage",
        "bus:1",
        "pu",
        [0.0, 1.0],
        [0.0, 0.0],
        [0.0, 1.0],
        [math.nextafter(0.5, 1.0), math.nextafter(0.5, 1.0)],
        tolerance=0.5,
    )
    assert over.within_tolerance is False


def test_compare_series_too_few_samples_names_the_key() -> None:
    with pytest.raises(CompareError, match="bus:9"):
        compare_series(
            "voltage",
            "bus:9",
            "pu",
            [0.0],
            [1.0],
            [0.0, 1.0],
            [1.0, 1.0],
            tolerance=1.0,
        )


def test_compare_series_without_tolerance_has_no_verdict() -> None:
    diff = compare_series(
        "some_quantity",
        "bus:1",
        "pu",
        [0.0, 1.0],
        [0.0, 0.0],
        [0.0, 1.0],
        [1.0, 1.0],
        tolerance=None,
    )

    assert diff.within_tolerance is None
    assert diff.tolerance is None


def test_compare_rows_lists_unmatched_keys() -> None:
    rows, unmatched = compare_rows(
        "voltage",
        "pu",
        {"bus:1": 1.0, "bus:2": 1.0, "bus:3": 1.0},
        {"bus:2": 1.01, "bus:3": 1.0, "bus:4": 1.0},
        tolerance=0.1,
    )

    assert [row.key for row in rows] == ["bus:2", "bus:3"]
    assert rows[0].diff == pytest.approx(0.01)
    assert rows[0].within_tolerance is True
    assert unmatched.missing_in_comparison == ["bus:1"]
    assert unmatched.missing_in_reference == ["bus:4"]


def test_a_gap_is_left_out_of_the_rms_and_its_span() -> None:
    # The reference has a gap between t = 1 and t = 3. The comparison differs by
    # 1 on [0, 1] and by 3 on [3, 6]. Left out, the gap leaves
    # (1*1 + 9*3) / (1 + 3) = 7, so rms = sqrt(7). Counted, [1, 3] would add
    # 0.5 * (1 + 9) * 2 = 10 over 2 s, giving sqrt(38 / 6) instead.
    diff = compare_series(
        "voltage",
        "bus:1",
        "pu",
        [0.0, 1.0, 2.0, 3.0, 6.0],
        [0.0, 0.0, None, 0.0, 0.0],
        [0.0, 1.0, 3.0, 6.0],
        [1.0, 1.0, 3.0, 3.0],
        tolerance=None,
    )

    assert diff.rms_diff == pytest.approx(math.sqrt(7.0))
    assert diff.max_diff == pytest.approx(3.0)


def test_the_swing_is_the_reference_series_own() -> None:
    diff = compare_series(
        "voltage",
        "bus:1",
        "pu",
        [0.0, 1.0, 2.0],
        [1.0, 0.9, 1.05],
        [0.0, 1.0, 2.0],
        [1.0, 1.0, 1.0],
        tolerance=None,
    )

    assert diff.swing_ref == pytest.approx(0.15)


def test_the_verdict_is_on_the_largest_difference_not_the_rms() -> None:
    # One spike of 0.5 at t = 5 on a 10 s run: the largest difference is 0.5,
    # over a tolerance of 0.2, while the rms is sqrt(2 * 0.5 * 0.25 * 1 / 10),
    # about 0.158, under it. The row is outside its tolerance.
    t = [float(k) for k in range(11)]
    spike = [0.0] * 11
    spike[5] = 0.5
    diff = compare_series(
        "voltage", "bus:1", "pu", t, [0.0] * 11, t, spike, tolerance=0.2
    )

    assert diff.max_diff == pytest.approx(0.5)
    assert diff.max_diff_t == pytest.approx(5.0)
    assert diff.rms_diff == pytest.approx(math.sqrt(0.025))
    assert diff.within_tolerance is False


def test_match_eigenvalues_conjugate_pairs_counted_once() -> None:
    pairs, unmatched_ref, unmatched_new = match_eigenvalues(
        [-0.5 + 2j, -0.5 - 2j, -3.0 + 0j],
        [-0.5 + 2j, -0.5 - 2j, -3.0 + 0j],
        max_distance=0.05,
    )

    assert len(pairs) == 2  # one oscillatory mode and one real eigenvalue
    assert unmatched_ref == []
    assert unmatched_new == []


def test_match_eigenvalues_optimal_not_greedy() -> None:
    # ref order [4.1j, 4j]: a greedy pass in input order pairs (4.1, 4.05) at
    # 0.05 and then (4, 4.15) at 0.15, total 0.20. The optimum is the uncrossed
    # one: (4.1, 4.15) and (4, 4.05), total 0.10.
    pairs, _, _ = match_eigenvalues(
        [4.1j, 4j],
        [4.05j, 4.15j],
        max_distance=1.0,
    )

    by_ref = {pair.index_ref: pair for pair in pairs}
    assert by_ref[0].index_new == 1  # 4.1j with 4.15j
    assert by_ref[1].index_new == 0  # 4j with 4.05j
    assert sum(pair.distance for pair in pairs) == pytest.approx(0.10)


def test_match_eigenvalues_recovers_a_shuffled_spectrum_of_a_large_case_quickly() -> None:
    """A spectrum the size of a large case (some 800 modes, as Nordic 44 has)
    listed in another order by the other engine, each value nudged by 1e-6: every
    mode is paired with its own, and the matching takes well under a second."""
    import random
    import time

    rng = random.Random(7)
    ref: list[complex] = []
    for k in range(400):
        real, imag = -0.05 - 0.01 * k, 0.3 + 0.02 * k
        ref += [complex(real, imag), complex(real, -imag)]
    order = list(range(len(ref)))
    rng.shuffle(order)
    new = [ref[i] + 1e-6 for i in order]

    started = time.monotonic()
    pairs, unmatched_ref, unmatched_new = match_eigenvalues(ref, new, max_distance=0.05)
    elapsed = time.monotonic() - started

    assert unmatched_ref == []
    assert unmatched_new == []
    assert len(pairs) == 400  # one per conjugate pair
    for pair in pairs:
        assert order[pair.index_new] == pair.index_ref
    assert elapsed < 2.0


def test_a_swing_mode_that_two_engines_place_a_little_apart_is_one_that_differs() -> None:
    # A machine with a governor and a wind plant beside it, in ANDES and in Sienna, whose TGOV1
    # gives a torque where that of ANDES gives a power.
    andes = [-1.665203 + 11.583799j, -1.665203 - 11.583799j, -0.423842 + 0.249647j, -0.070111]
    sienna = [-1.727417 + 11.581431j, -1.727417 - 11.581431j, -0.423751 + 0.249714j, -0.073436]
    pairs, only_andes, only_sienna = match_eigenvalues(andes, sienna)
    assert (only_andes, only_sienna) == ([], [])
    swing = max(pairs, key=lambda pair: pair.frequency_hz_ref)
    assert (swing.index_ref, swing.index_new, swing.within_tolerance) == (0, 0, False)


@pytest.mark.unit
def test_match_eigenvalues_distance_cap_leaves_both_sides_unmatched() -> None:
    pairs, unmatched_ref, unmatched_new = match_eigenvalues(
        [4.0j], [4.5j], max_distance=0.05
    )

    assert pairs == []
    assert unmatched_ref == [0]
    assert unmatched_new == [0]


def test_match_eigenvalues_prefers_the_pair_within_the_cap() -> None:
    # Reference [-2, -1], comparison [-1.96, -101], cap 0.05. On uncapped
    # distances the assignment takes (-2, -101) and (-1, -1.96), whose sum
    # 99 + 0.96 is smaller than 0.04 + 100, and the drop past the cap then
    # leaves all four unmatched. With the costs capped the assignment takes
    # (-2, -1.96) at 0.04, within the cap, and the other two stay unmatched.
    pairs, unmatched_ref, unmatched_new = match_eigenvalues(
        [-2.0 + 0j, -1.0 + 0j],
        [-1.96 + 0j, -101.0 + 0j],
        max_distance=0.05,
    )

    assert len(pairs) == 1
    assert pairs[0].index_ref == 0
    assert pairs[0].index_new == 0
    assert pairs[0].distance == pytest.approx(0.04)
    assert unmatched_ref == [1]
    assert unmatched_new == [1]


def test_match_eigenvalues_prefers_the_pair_within_the_cap_oscillatory() -> None:
    # The same shape with conjugate pairs, as the code counts one mode per
    # pair by its member with the non-negative imaginary part: -2+5j against
    # -1.96+5j is 0.04 apart, within the cap of 0.05, while -1+3j and
    # -101+40j are far from everything. Uncapped, the assignment takes
    # (-2+5j, -101+40j) and (-1+3j, -1.96+5j): |99+35j| + |0.96+2j| is about
    # 105.0 + 2.2, against |0.04| + |100+37j| = 0.04 + 106.3, and the drop
    # past the cap leaves nothing matched.
    pairs, unmatched_ref, unmatched_new = match_eigenvalues(
        [-2.0 + 5.0j, -2.0 - 5.0j, -1.0 + 3.0j, -1.0 - 3.0j],
        [-1.96 + 5.0j, -1.96 - 5.0j, -101.0 + 40.0j, -101.0 - 40.0j],
        max_distance=0.05,
    )

    assert len(pairs) == 1
    assert pairs[0].eigenvalue_ref == -2.0 + 5.0j
    assert pairs[0].eigenvalue_new == -1.96 + 5.0j
    assert pairs[0].distance == pytest.approx(0.04)
    # The representatives are the members with the non-negative imaginary
    # part: indices 0 and 2 of the reference, 0 and 2 of the comparison.
    assert unmatched_ref == [2]
    assert unmatched_new == [2]


def test_match_eigenvalues_zero_eigenvalues_matched_among_themselves() -> None:
    pairs, unmatched_ref, unmatched_new = match_eigenvalues(
        [0.0 + 0.0j, -1.0 + 5.0j],
        [-1.0 + 5.0j, 0.0 + 0.0j],
        max_distance=0.05,
    )

    zero_pair = next(pair for pair in pairs if pair.eigenvalue_ref == 0.0 + 0.0j)
    assert zero_pair.index_ref == 0
    assert zero_pair.index_new == 1
    assert zero_pair.damping_ratio_ref == 1.0
    assert unmatched_ref == []
    assert unmatched_new == []


def test_match_eigenvalues_frequency_damping_and_tolerance() -> None:
    z = -0.5 + 4.0j
    pairs, _, _ = match_eigenvalues([z], [z], max_distance=0.05)
    (pair,) = pairs

    assert pair.frequency_hz_ref == pytest.approx(4.0 / (2.0 * math.pi), rel=1e-12)
    assert pair.damping_ratio_ref == pytest.approx(0.5 / math.hypot(0.5, 4.0), rel=1e-12)
    assert pair.within_tolerance is True

    # A damping difference above the tolerance flips the verdict.
    other = -0.6 + 4.0j  # damping 0.6/hypot(0.6, 4) = 0.1485 vs 0.1240; diff 0.0245
    pairs2, _, _ = match_eigenvalues(
        [z], [other], max_distance=1.0, damping_tolerance=0.01
    )
    assert pairs2[0].within_tolerance is False


def _doc(
    series: list[Series],
    pflow: PflowTable | None = None,
) -> ComparisonInput:
    document = ResultsDocument(
        tensa_results=1,
        engine=EngineBlock(name="andes", versions={"andes": "2.0.0"}),
        study=None,
        status="completed",
        series=series,
        tables=ResultsTables(pflow=pflow),
    )
    return ComparisonInput.from_document(document)


def _pflow(v: float) -> PflowTable:
    return PflowTable(
        converged=True,
        buses=[PflowBusRow(key="bus:1", v_pu=v, angle_rad=0.0)],
        branches=[],
        generators=[],
        loads=[],
    )


def _pflow_with_gen_and_load(gen_p: float, load_p: float) -> PflowTable:
    return PflowTable(
        converged=True,
        buses=[PflowBusRow(key="bus:1", v_pu=1.0, angle_rad=0.0)],
        branches=[],
        generators=[PflowGeneratorRow(key="gen:1-1", p_mw=gen_p, q_mvar=10.0)],
        loads=[PflowLoadRow(key="load:1-1", p_mw=load_p, q_mvar=5.0)],
    )


def test_compare_documents_power_flow_first_and_operating_point_flag() -> None:
    reference = _doc(
        [Series(quantity="voltage", of="bus:1", unit="pu", t=[0.0, 1.0], y=[1.0, 1.0])],
        pflow=_pflow(1.0),
    )
    comparison = _doc(
        [Series(quantity="voltage", of="bus:1", unit="pu", t=[0.0, 1.0], y=[1.0, 1.0])],
        pflow=_pflow(1.5),  # 0.5 pu off: outside the 1e-4 default
    )

    result = compare_documents(reference, comparison, tolerances={})

    assert result.power_flow is not None
    assert result.power_flow.rows[0].quantity == "voltage"
    assert result.power_flow.rows[0].diff == pytest.approx(0.5)
    assert result.operating_point_differs is True
    assert len(result.series) == 1


def test_compare_documents_same_operating_point_is_not_flagged() -> None:
    result = compare_documents(_doc([], pflow=_pflow(1.0)), _doc([], pflow=_pflow(1.0)), tolerances={})

    assert result.operating_point_differs is False


def test_compare_documents_loads_compared_with_loads_not_generators() -> None:
    # The reproduction of the defect: identical documents except load:1-1 at
    # 100 MW in the reference against 150 MW in the comparison. Generators and
    # loads share the quantities p and q in the same units, so a match by
    # quantity and unit alone compared the reference's loads with the
    # comparison's generators and reported load:1-1 and gen:1-1 as missing.
    reference = _doc([], pflow=_pflow_with_gen_and_load(gen_p=200.0, load_p=100.0))
    comparison = _doc([], pflow=_pflow_with_gen_and_load(gen_p=200.0, load_p=150.0))

    result = compare_documents(reference, comparison, tolerances={})

    assert result.power_flow is not None
    load_rows = [row for row in result.power_flow.rows if row.key == "load:1-1"]
    # One p row and one q row for the load; the p row carries 150 - 100 = 50.
    load_p = next(row for row in load_rows if row.quantity == "p")
    assert load_p.unit == "MW"
    assert load_p.reference == pytest.approx(100.0)
    assert load_p.value == pytest.approx(150.0)
    assert load_p.diff == pytest.approx(50.0)
    assert load_p.within_tolerance is False  # 50 MW over the 0.1 MW default
    assert result.operating_point_differs is True
    assert result.power_flow.unmatched.missing_in_comparison == []
    assert result.power_flow.unmatched.missing_in_reference == []


def test_compare_documents_generators_and_loads_each_in_their_own_part() -> None:
    # Both parts present on both sides, each with a difference: the generator
    # moves 200 to 210 (10 MW) and the load 100 to 130 (30 MW). Each must be
    # compared within its own part, so the rows are 10 and 30, not the 70 and
    # 80 a cross match (210 - 100 against 130 - 200 in magnitude) would give.
    reference = _doc([], pflow=_pflow_with_gen_and_load(gen_p=200.0, load_p=100.0))
    comparison = _doc([], pflow=_pflow_with_gen_and_load(gen_p=210.0, load_p=130.0))

    result = compare_documents(reference, comparison, tolerances={})

    assert result.power_flow is not None
    by_key = {
        (row.key, row.quantity): row for row in result.power_flow.rows
    }
    assert by_key[("gen:1-1", "p")].diff == pytest.approx(10.0)
    assert by_key[("load:1-1", "p")].diff == pytest.approx(30.0)
    assert by_key[("gen:1-1", "q")].diff == pytest.approx(0.0)
    assert by_key[("load:1-1", "q")].diff == pytest.approx(0.0)
    assert result.power_flow.unmatched.missing_in_comparison == []
    assert result.power_flow.unmatched.missing_in_reference == []


def test_compare_documents_loads_without_generators() -> None:
    # A document with loads but no generators: the loads are still compared,
    # and the empty generator part lists nothing missing.
    def load_only(load_p: float) -> PflowTable:
        return PflowTable(
            converged=True,
            buses=[PflowBusRow(key="bus:1", v_pu=1.0, angle_rad=0.0)],
            branches=[],
            generators=[],
            loads=[PflowLoadRow(key="load:1-1", p_mw=load_p, q_mvar=5.0)],
        )

    reference = _doc([], pflow=load_only(100.0))
    comparison = _doc([], pflow=load_only(120.0))

    result = compare_documents(reference, comparison, tolerances={})

    assert result.power_flow is not None
    load_p = next(
        row
        for row in result.power_flow.rows
        if row.key == "load:1-1" and row.quantity == "p"
    )
    assert load_p.diff == pytest.approx(20.0)  # 120 - 100
    assert result.operating_point_differs is True
    assert result.power_flow.unmatched.missing_in_comparison == []
    assert result.power_flow.unmatched.missing_in_reference == []


def test_compare_documents_unit_mismatch_raises() -> None:
    reference = _doc([Series(quantity="voltage", of="bus:1", unit="pu", t=[0.0, 1.0], y=[1.0, 1.0])])
    comparison = _doc([Series(quantity="voltage", of="bus:1", unit="kV", t=[0.0, 1.0], y=[1.0, 1.0])])

    with pytest.raises(CompareError, match="bus:1.*pu.*kV"):
        compare_documents(reference, comparison, tolerances={})


def test_compare_documents_unmatched_series_are_listed() -> None:
    reference = _doc([Series(quantity="voltage", of="bus:1", unit="pu", t=[0.0, 1.0], y=[1.0, 1.0])])
    comparison = _doc(
        [
            Series(quantity="voltage", of="bus:1", unit="pu", t=[0.0, 1.0], y=[1.0, 1.0]),
            Series(quantity="voltage", of="bus:2", unit="pu", t=[0.0, 1.0], y=[1.0, 1.0]),
        ]
    )

    result = compare_documents(reference, comparison, tolerances={})

    assert result.unmatched_series_comparison == ["voltage|bus:2"]
    assert result.unmatched_series_reference == []
    assert len(result.series) == 1


def test_compare_documents_state_series_are_never_compared() -> None:
    reference = _doc(
        [Series(quantity="state", of="gen:1-1/machine#delta", unit="rad", t=[0.0, 1.0], y=[1.0, 1.0])]
    )
    comparison = _doc(
        [Series(quantity="state", of="gen:1-1/machine#delta", unit="rad", t=[0.0, 1.0], y=[2.0, 2.0])]
    )

    result = compare_documents(reference, comparison, tolerances={})

    assert result.series == []
    assert len(result.not_comparable) == 1
    assert "never compared" in result.not_comparable[0].reason


def test_compare_documents_a_bad_series_does_not_fail_the_rest() -> None:
    reference = _doc(
        [
            Series(quantity="voltage", of="bus:1", unit="pu", t=[0.0, 2.0, 1.0], y=[1.0, 1.0, 1.0]),
            Series(quantity="voltage", of="bus:2", unit="pu", t=[0.0, 1.0], y=[1.0, 1.0]),
        ]
    )
    comparison = _doc(
        [
            Series(quantity="voltage", of="bus:1", unit="pu", t=[0.0, 1.0], y=[1.0, 1.0]),
            Series(quantity="voltage", of="bus:2", unit="pu", t=[0.0, 1.0], y=[1.0, 1.0]),
        ]
    )

    result = compare_documents(reference, comparison, tolerances={})

    assert len(result.series) == 1
    assert result.series[0].key == "bus:2"
    assert len(result.errors) == 1
    assert "t must not decrease" in result.errors[0]


def test_default_tolerances_cover_the_catalogue() -> None:
    for quantity in (
        "voltage",
        "angle",
        "angle_rel",
        "rotor_speed",
        "rotor_angle",
        "rotor_angle_rel",
        "p",
        "q",
        "p_from",
        "q_from",
    ):
        assert quantity in DEFAULT_TOLERANCES
    assert "state" not in DEFAULT_TOLERANCES


def _angles(of: dict[str, list[float]], t: list[float], quantity: str = "angle") -> list[Series]:
    return [Series(quantity=quantity, of=key, unit="rad", t=t, y=y) for key, y in of.items()]


def _angle_rows(
    ref: list[Series], new: list[Series], islands: dict[str, int] | None = None
) -> dict[str, SeriesDifference]:
    result = compare_documents(
        ComparisonInput(engine=EngineBlock(name="andes", versions={}), series=ref),
        ComparisonInput(engine=EngineBlock(name="veragrid", versions={}), series=new),
        tolerances={},
        islands=islands,
    )
    return {row.key: row for row in result.series}


def test_angles_that_drift_together_agree() -> None:
    t = [i * 0.1 for i in range(101)]
    buses = {f"bus:{n}": [0.1 * n + 0.02 * n * math.sin(x) for x in t] for n in range(1, 6)}
    drifted = {key: [v + 0.7 * x for v, x in zip(y, t, strict=True)] for key, y in buses.items()}
    rotor = {"gen:1-1": [0.5 + 0.3 * math.sin(x) for x in t]}
    turned = {"gen:1-1": [v + 0.7 * x for v, x in zip(rotor["gen:1-1"], t, strict=True)]}
    rows = _angle_rows(
        [*_angles(buses, t), *_angles(rotor, t, "rotor_angle")],
        [*_angles(drifted, t), *_angles(turned, t, "rotor_angle")],
    )
    assert len(rows) == 6
    assert all(row.max_diff < 1e-9 and row.within_tolerance for row in rows.values())
    # The swing is of the angle in its system too, without the drift.
    assert rows["gen:1-1"].swing_ref < 0.75


def test_a_machine_that_swings_apart_from_its_system_is_told() -> None:
    t = [i * 0.1 for i in range(51)]
    buses = {f"bus:{n}": [0.1 * n] * len(t) for n in range(1, 6)}
    other = {key: [v + 2.0 * x for v, x in zip(y, t, strict=True)] for key, y in buses.items()}
    other["bus:5"] = [v + 0.04 * x for v, x in zip(other["bus:5"], t, strict=True)]
    rows = _angle_rows(_angles(buses, t), _angles(other, t))
    assert rows["bus:5"].max_diff == pytest.approx(0.2)
    assert max(rows[f"bus:{n}"].max_diff for n in range(1, 5)) < 1e-9


def test_a_coarse_run_agrees_with_a_fine_one_whose_buses_pass_one_another() -> None:
    """Bus 3 passes bus 2 at 0.45 s, between two samples of the coarse run, and is the middle one from there."""
    lines = {"bus:1": (-1.0, 0.0), "bus:2": (0.0, 0.0), "bus:3": (-0.45, 1.0), "bus:4": (1.0, 0.0), "bus:5": (1.1, 0.0)}
    fine, coarse = [i * 0.01 for i in range(101)], [0.0, 0.3, 0.6, 1.0]

    def run(t: list[float]) -> dict[str, list[float]]:
        return {key: [start + rate * x for x in t] for key, (start, rate) in lines.items()}

    rows = _angle_rows(_angles(run(fine), fine), _angles(run(coarse), coarse))
    assert max(row.max_diff for row in rows.values()) < 1e-12


def test_a_bus_that_leaves_the_others_has_no_part_in_the_frame() -> None:
    t = [i * 0.1 for i in range(51)]
    buses = {f"bus:{n}": [0.1 * n] * len(t) for n in range(1, 8)}
    other = {**buses, "bus:4": [0.4 + 0.5 * x for x in t]}
    rows = _angle_rows(_angles(buses, t), _angles(other, t))
    assert rows["bus:4"].max_diff == pytest.approx(2.5)
    assert max(row.max_diff for key, row in rows.items() if key != "bus:4") < 1e-9


def test_each_island_has_its_own_frame() -> None:
    t = [i * 0.1 for i in range(51)]
    names = [f"bus:{n}" for n in range(1, 8)]
    islands = {name: int(n >= 4) for n, name in enumerate(names)}
    one = {name: [0.1 * n] * len(t) for n, name in enumerate(names)}
    two = {
        name: [0.1 * n + (0.5 if islands[name] else -0.3) * x for x in t]
        for n, name in enumerate(names)
    }
    assert all(row.max_diff < 1e-9 for row in _angle_rows(_angles(one, t), _angles(two, t), islands).values())
    assert any(row.max_diff > 1.0 for row in _angle_rows(_angles(one, t), _angles(two, t)).values())


def test_a_lone_angle_is_compared_as_it_is_and_two_from_the_first() -> None:
    t = [0.0, 1.0, 2.0]
    alone = _angle_rows(_angles({"bus:1": [0.0, 0.0, 0.0]}, t), _angles({"bus:1": [0.0, 0.1, 0.2]}, t))
    assert alone["bus:1"].max_diff == pytest.approx(0.2)
    two = _angle_rows(
        _angles({"bus:1": [0.0] * 3, "bus:2": [0.1] * 3}, t),
        _angles({"bus:1": [0.0, 1.0, 2.0], "bus:2": [0.1, 1.2, 2.3]}, t),
    )
    assert two["bus:1"].max_diff == 0.0
    assert two["bus:2"].max_diff == pytest.approx(0.2)


def test_a_gap_and_a_turn_of_the_circle_leave_the_frame_alone() -> None:
    t = [i * 0.1 for i in range(80)]
    buses: dict[str, list[Any]] = {f"bus:{n}": [0.1 * n + x for x in t] for n in range(1, 6)}
    wrapped = {key: [wrap_angle(v) for v in y] for key, y in buses.items()}
    wrapped["bus:2"][10] = None
    rows = _angle_rows(_angles(buses, t), _angles(wrapped, t))
    assert max(row.max_diff for row in rows.values()) < 1e-9


# --- the step a switching event falls in --------------------------------------


def _fault(step: float, after: float, at: float = 1.0, end: float = 2.0) -> tuple[list[float], list[float]]:
    """A voltage that falls from 1 to 0 at ``at``, with a sample then and the next ``after`` later."""
    t = [step * i for i in range(round(at / step) + 1)]
    while t[-1] < end:
        t.append(t[-1] + (after if abs(t[-1] - at) < 1e-9 else step))
    return t, [1.0 if v <= at + 1e-9 else 0.0 for v in t]


def test_the_step_of_a_switching_event_is_left_out() -> None:
    """Both engines switch at 1 s; one records it 0.1 ms later and the other a step of 10 ms."""
    fine, coarse = _fault(0.01, 1e-4), _fault(0.01, 0.01)
    drawn = compare_series("voltage", "bus:7", "pu", *fine, *coarse, tolerance=1e-4)
    assert drawn.max_diff == pytest.approx(0.99)  # what the line between two samples makes of it
    told = compare_series("voltage", "bus:7", "pu", *fine, *coarse, tolerance=1e-4, events=[1.0])
    assert told.max_diff == told.rms_diff == 0.0
    assert told.within_tolerance and told.swing_ref == 1.0


def test_an_engine_that_switches_late_is_still_found_out() -> None:
    on_time, late = _fault(0.01, 1e-4), _fault(0.01, 1e-4, at=1.03)
    told = compare_series("voltage", "bus:7", "pu", *on_time, *late, tolerance=1e-4, events=[1.0])
    assert told.max_diff == pytest.approx(1.0) and not told.within_tolerance


def test_a_series_with_the_instant_twice_is_compared_right_up_to_it() -> None:
    t = [0.0, 0.5, 1.0, 1.0, 1.5, 2.0]
    told = compare_series(
        "voltage", "bus:7", "pu", t, [1, 1, 1, 0, 0, 0], t, [1, 1, 1, 0.2, 0, 0],
        tolerance=0.1, events=[1.0],
    )
    assert (told.max_diff, told.max_diff_t) == (pytest.approx(0.2), 1.0)


def test_a_unit_is_compared_until_it_trips() -> None:
    """One engine holds the speed of a machine off the network and another lets it run up."""
    t = [0.0, 0.5, 0.9, 1.1, 1.5, 2.0]
    acting = [{"kind": "gen_trip", "target": "gen:8-1", "t": 1.0}]

    def doc(after: list[float]) -> ComparisonInput:
        both = [
            Series(quantity="rotor_speed", of=key, unit="pu", t=t, y=[1.0, 1.0, 1.0, *after])
            for key in ("gen:8-1", "gen:8-10")
        ]
        return ComparisonInput.from_document(ResultsDocument(
            tensa_results=1,
            engine=EngineBlock(name="andes", versions={"andes": "2.0.0"}),
            study={"routine": "tds", "disturbances": acting},
            status="completed",
            series=both,
            tables=ResultsTables(),
        ))

    result = compare_documents(doc([1.0, 1.0, 1.0]), doc([1.02, 1.1, 1.2]), tolerances={})
    found = {row.key: row.max_diff for row in result.series}
    assert found["gen:8-1"] == pytest.approx(0.0, abs=1e-12)
    assert found["gen:8-10"] == pytest.approx(0.2)
    assert result.tripped == {"gen:8-1": 1.0}


def test_the_events_are_those_of_the_study() -> None:
    fine, coarse = _fault(0.01, 1e-4), _fault(0.01, 0.01)

    def document(engine: str, of: tuple[list[float], list[float]]) -> ResultsDocument:
        acting = [
            {"kind": "bus_fault", "bus": "bus:7", "t_on": 1.0, "t_clear": 1.5},
            {"kind": "branch_trip", "target": "branch:5-7-1", "t": 1.5},
        ]
        return ResultsDocument(
            tensa_results=1, engine=EngineBlock(name=engine, versions={}), status="completed", tables=ResultsTables(),
            study={"routine": "tds", "disturbances": acting},
            series=[Series(quantity="voltage", of="bus:7", unit="pu", t=of[0], y=of[1])],
        )

    result = compare_documents(
        ComparisonInput.from_document(document("andes", fine)),
        ComparisonInput.from_document(document("veragrid", coarse)), tolerances={},
    )
    assert result.events == [1.0, 1.5]
    assert result.series[0].max_diff == 0.0
    plain = ComparisonInput.from_document(document("andes", fine).model_copy(update={"study": None}))
    assert compare_documents(plain, plain, tolerances={}).events == []


def _run(engine: str, t_end: float, asked: float | None, value: float = 1.0) -> ComparisonInput:
    times = [i / 10 for i in range(round(t_end * 10) + 1)]
    return ComparisonInput.from_document(
        ResultsDocument(
            tensa_results=1,
            engine=EngineBlock(name=engine),
            study=None if asked is None else {"options": {"t_end": asked}},
            status="completed",
            series=[Series(quantity="voltage", of="bus:1", unit="pu", t=times, y=[value] * len(times))],
        )
    )


def test_a_comparison_says_up_to_when_it_holds() -> None:
    whole = compare_documents(_run("andes", 10.0, 10.0), _run("veragrid", 10.0, 10.0), tolerances={})
    assert whole.covered is None
    early = compare_documents(_run("andes", 10.0, 10.0), _run("veragrid", 3.2, 10.0), tolerances={}).covered
    assert early is not None
    assert (early.unit, early.until, early.asked) == ("s", 3.2, 10.0)
    assert (early.reference_until, early.comparison_until) == (10.0, 3.2)
    # Both ended early at one instant: they agree on all they have, which is not what was asked.
    both = compare_documents(_run("andes", 3.0, 10.0), _run("veragrid", 3.0, 10.0), tolerances={}).covered
    assert both is not None and (both.until, both.asked) == (3.0, 10.0)
    # A document that does not say what was asked: the longer of the two tells.
    unknown = compare_documents(_run("andes", 5.0, None), _run("veragrid", 3.0, None), tolerances={}).covered
    assert unknown is not None and (unknown.until, unknown.asked) == (3.0, 5.0)
    # The last sample of a run at another step is not an early end.
    assert compare_documents(_run("andes", 10.0, 10.0), _run("veragrid", 9.9, 10.0), tolerances={}).covered is None
