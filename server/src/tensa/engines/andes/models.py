"""What ANDES's dynamic models leave out of a device's data, and one they misread."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any

import numpy as np

if TYPE_CHECKING:
    from tensa.core.wrapper import Wrapper


def name_buses_without_a_line(ss: Any) -> None:
    """Let a plant control that watches no line stand on a bus that is known by a text.

    ANDES gives such a ``REPCA1`` its own bus as both ends of its line, and writes that into an
    array of numbers: ``"5"`` becomes 5.0, which is not the bus, and ``"Quay"`` is no number.
    """
    for model in ss.models.values():
        if hasattr(model, "_fix_no_line"):
            model._no_line.v_numeric = partial(_ends_by_name, model)


def _ends_by_name(model: Any, **given: Any) -> Any:
    for end in (model.bus1, model.bus2):
        end.v = np.array(end.v, dtype=object)
    return model._fix_no_line(**given)


def differing_devices(wrapper: Wrapper) -> list[tuple[str, str]]:
    """The devices in service whose data ANDES 2.0.0 does not act on, each as the known
    difference (the ones with a ``when`` in ``known_differences.json``) and its key."""
    ss = wrapper._require_loaded()  # noqa: SLF001 - the adapter reads the System it wraps
    keys = wrapper.keys()
    found = [("esst1a-stabiliser-input", "ESST1A", idx) for idx in _after_the_regulator(ss)]
    found += [("ieeest-second-filter", "IEEEST", idx) for idx in _filters_left_out(ss)]
    return [(name, keys.key_of(model, idx) or f"{model} {idx}") for name, model, idx in found]


def _after_the_regulator(ss: Any) -> list[Any]:
    """The ESST1A exciters whose stabiliser belongs after the regulator: VOS says so with a 2,
    and ANDES adds every stabiliser's signal at its input, where it is multiplied by KA."""
    with_signal = {
        str(avr)
        for model in ss.groups["PSS"].models.values()
        for avr, on in zip(model.avr.v, model.u.v, strict=True)
        if on
    }
    exciters = ss.ESST1A
    return [
        idx
        for idx, code, on in zip(exciters.idx.v, exciters.VOSc.v, exciters.u.v, strict=True)
        if on and code == 2 and str(idx) in with_signal
    ]


def _filters_left_out(ss: Any) -> list[Any]:
    """The IEEEST stabilisers with a lag A3 or a lead A5 or A6 and no A4, for which ANDES passes
    the signal by the whole block (``zero_out`` of ``LeadLag2ndOrd``)."""
    model = ss.IEEEST
    columns = (model.idx, model.u, model.A3, model.A4, model.A5, model.A6)
    return [
        idx
        for idx, on, a3, a4, a5, a6 in zip(*(column.v for column in columns), strict=True)
        if on and a4 <= 0 and (a3 or a5 or a6)
    ]
