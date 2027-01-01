"""Contingency analysis at every step of a load profile, on one compiled network."""

from __future__ import annotations

from typing import Any

from tensa.engines.outage_series import study_outages
from tensa.engines.routines import Answer
from tensa.engines.veragrid.outages import CUT_OFF, Outages


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Take each element out at every step of the profile."""
    _exchange, document, _grid, _keys = state.require()
    network = Outages(
        state, dc=options["method"] == "dc", follows=bool(options["generation_follows"])
    )
    return study_outages(
        network,
        document,
        options,
        method=(
            "VeraGrid's DC power flow gives the flows of every step; an outage that leaves no "
            "bus without supply is answered from outage factors, any other from a power flow of "
            "its own."
            if options["method"] == "dc"
            else "VeraGrid runs a Newton power flow for every outage at every step."
        )
        + " The reference bus of each island meets the imbalance.",
        notes=[*state.notes, *network.flow.notes(), CUT_OFF],
    )
