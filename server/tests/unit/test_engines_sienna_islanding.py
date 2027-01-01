"""The islanding check of ``engines/sienna/disturbances.py``, on networks small enough to count."""

from __future__ import annotations

from typing import Any

import pytest

from tensa.engines.case_doc import validate_case_document
from tensa.engines.sienna.disturbances import islanding_refusal, network_rows

pytestmark = pytest.mark.unit


def _network(*branches: tuple[int, int], out: tuple[str, ...] = (), off: tuple[int, ...] = ()) -> dict[str, Any]:
    """The buses the branches join; a second branch of one pair is its circuit 2."""
    ends = [f"{one}-{other}" for one, other in branches]
    keys = [f"branch:{pair}-{ends[: at + 1].count(pair)}" for at, pair in enumerate(ends)]
    document = validate_case_document(
        {
            "tensa_case": 1, "name": "net", "base_mva": 100.0, "freq_hz": 60.0,
            "buses": [
                {"key": f"bus:{number}", "number": number, "type": "pq", "in_service": number not in off}
                for number in sorted({bus for pair in branches for bus in pair})
            ],
            "lines": [
                {
                    "key": key, "from": one, "to": other, "ckt": key.rsplit("-", 1)[1],
                    "r_pu": 0.0, "x_pu": 0.1, "in_service": key not in out,
                }
                for key, (one, other) in zip(keys, branches, strict=True)
            ],
            "transformers": [], "generators": [], "loads": [], "shunts": [],
        }
    )
    return network_rows(document)


@pytest.mark.parametrize(
    ("network", "trip", "cut_off"),
    [
        # The smaller side is the one that is named, and of two alike the higher number.
        (_network((1, 2), (2, 3)), "branch:2-3-1", "3"),
        (_network((1, 2), (2, 3)), "branch:1-2-1", "1"),
        (_network((1, 2)), "branch:1-2-1", "2"),
        # Another way round is left: a second circuit, or the rest of a ring.
        (_network((1, 2), (1, 2)), "branch:1-2-1", None),
        (_network((1, 2), (1, 2), out=("branch:1-2-2",)), "branch:1-2-1", "2"),
        (_network((1, 2), (2, 3), (3, 1)), "branch:2-3-1", None),
        (_network((1, 2), (2, 3), (3, 1), out=("branch:1-2-1",)), "branch:2-3-1", "2"),
        (_network((1, 2), (2, 3), (3, 1), off=(1,)), "branch:2-3-1", "3"),
        # A case in two parts is refused for a third, and not for the two it has.
        (_network((1, 2), (3, 4), (3, 4)), "branch:3-4-1", None),
        (_network((1, 2), (3, 4)), "branch:1-2-1", "2"),
        # What connects nothing, or is not there, takes nothing away.
        (_network((1, 2), (3, 4), out=("branch:1-2-1",)), "branch:1-2-1", None),
        (_network((1, 2)), "branch:9-9-9", None),
    ],
)
def test_a_trip_is_refused_where_it_splits_the_network(
    network: dict[str, Any], trip: str, cut_off: str | None
) -> None:
    refusal = islanding_refusal(network, trip)
    if cut_off is None:
        assert refusal is None
        return
    assert refusal is not None
    assert f"tripping {trip} islands the network: buses {cut_off} lose their connection" in refusal
    assert "refuses it before the run" in refusal


def test_the_message_lists_at_most_ten_buses() -> None:
    # Behind the line 1-2 hang 2 to 13 in a chain, and 14 to 26 hang off bus 1.
    chain = [(bus, bus + 1) for bus in range(2, 13)]
    network = _network((1, 2), *chain, *((1, bus) for bus in range(14, 27)))
    refusal = islanding_refusal(network, "branch:1-2-1")
    assert refusal is not None and "buses 2, 3, 4, 5, 6, 7, 8, 9, 10, 11 and 2 more" in refusal
