"""What ANDES's dynamic models leave out of a device's data."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from tensa.core.wrapper import Wrapper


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
