"""What the catalogue says of the dynamic models VeraGrid runs, against the trial it is made from.

``tests/acceptance/test_dynamic_kinds.py`` runs each kind. Here the list, the reasons of what is
not on it and the constants of the trial are held together.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tensa.engines.language import kinds
from tests._dynamic_constants import KINDS, constants

_REASONS = Path(__file__).parents[3] / "scripts" / "veragrid_not_run.json"

RUN = {name for name, kind in kinds().items() if "veragrid" in kind["engines"]}
NOT_RUN = {
    name: kind["not_run"]["veragrid"]
    for name, kind in kinds().items()
    if "veragrid" in kind.get("not_run", {})
}


def test_every_kind_veragrid_reads_was_tried_and_runs_or_has_a_reason() -> None:
    assert RUN | NOT_RUN.keys() == set(KINDS)
    assert not RUN & NOT_RUN.keys()
    assert json.loads(_REASONS.read_text(encoding="utf-8")) == NOT_RUN


@pytest.mark.parametrize("kind", sorted(NOT_RUN))
def test_a_reason_is_a_sentence_a_person_can_read(kind: str) -> None:
    reason = NOT_RUN[kind]
    assert len(reason.split()) > 8
    assert not reason.endswith(".")
    # The first words the trial writes are those of a program: it takes a person to put them so.
    for raw in ("Error", "uid", "None", "_PSSE", "{", "[", "!"):
        assert raw not in reason


@pytest.mark.parametrize("kind", KINDS)
def test_the_trial_gives_every_constant_of_a_kind(kind: str) -> None:
    values = constants(kind)
    assert values
    for _name, value in values:
        float(value.strip("'"))
