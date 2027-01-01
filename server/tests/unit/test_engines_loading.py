"""One definition of branch loading for every engine."""

from __future__ import annotations

import pytest

from tensa.engines.loading import loading_pct


def test_the_fuller_end_counts_with_its_reactive_power() -> None:
    # The from end carries 3 + j4 (5 MVA), the to end -3 + j0 (3 MVA), over 10 MVA.
    assert loading_pct(10.0, 3.0, 4.0, -3.0, 0.0) == pytest.approx(50.0)
    assert loading_pct(10.0, 3.0, 0.0, -3.0, -4.0) == pytest.approx(50.0)


def test_a_dc_flow_is_its_active_power() -> None:
    assert loading_pct(80.0, -40.0, None, 40.0, None) == pytest.approx(50.0)


@pytest.mark.parametrize("rate", [None, 0.0])
def test_no_rating_no_loading(rate: float | None) -> None:
    assert loading_pct(rate, 1.0, 1.0, -1.0, -1.0) is None


def test_no_flow_no_loading() -> None:
    assert loading_pct(10.0, None, None, None, None) is None
    assert loading_pct(10.0, float("nan"), 0.0, float("nan"), 0.0) is None
