"""What rounding leaves of the modes of the EMT model."""

from __future__ import annotations

import pytest

from tensa.engines.veragrid.routines.emt_eig import _settled


@pytest.mark.unit
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (complex(-0.8, 3e-13), complex(-0.8, 0.0)),
        (complex(2e-7, -3e-8), 0j),
        (complex(-0.8, 1e-3), complex(-0.8, 1e-3)),
        (complex(-476.0, 45323.0), complex(-476.0, 45323.0)),
    ],
)
def test_two_equal_modes_do_not_swing(value: complex, expected: complex) -> None:
    assert _settled(value) == expected
