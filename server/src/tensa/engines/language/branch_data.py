"""The impedance of a line or a transformer from the data a person has at hand.

A case holds a branch per unit. A cable is sold by its ohms and microfarads a kilometre, and a
transformer by its nameplate: the rated power, the short-circuit voltage in percent and the
losses with a winding short-circuited. :func:`line_per_unit` and :func:`transformer_per_unit`
are the conversions, and the page shows what they come to before anything is sent
(``web/src/components/elements/branchData.ts``, held to these by
``web/tests/fixtures/branch-data.json``).
"""

from __future__ import annotations

import math
from collections.abc import Mapping

#: What gives a line by its length, and what gives it whole.
PER_LENGTH = ("length_km", "r_ohm_per_km", "x_ohm_per_km", "c_uf_per_km")
WHOLE = ("r_ohm", "x_ohm", "c_uf")
#: What the nameplate of a transformer says besides its rated power.
NAMEPLATE = ("vk_percent", "pk_kw")
LINE_DATA = frozenset((*PER_LENGTH, *WHOLE))
TRANSFORMER_DATA = frozenset(NAMEPLATE)


def line_per_unit(
    data: Mapping[str, float], *, vn_kv: float | None, base_mva: float, freq_hz: float
) -> dict[str, float]:
    """``r_pu``, ``x_pu`` and ``b_pu`` of a line given in ohm and microfarad, each where it is given.

    ``data`` has names of :data:`PER_LENGTH` or of :data:`WHOLE`, not of both. The values are
    per unit of ``base_mva`` and ``vn_kv``, the base voltage of the bus the line leaves. Raises
    ``ValueError`` with what is wrong.
    """
    by_length = [name for name in PER_LENGTH if name in data]
    whole = [name for name in WHOLE if name in data]
    if by_length and whole:
        raise ValueError(
            f"give the line by its length or whole, not both: {', '.join([*by_length, *whole])}"
        )
    if not vn_kv or vn_kv <= 0.0:
        raise ValueError("the bus the line leaves has no base voltage, which ohms are converted with")
    length = 1.0
    if by_length:
        if "length_km" not in data:
            raise ValueError("length_km is missing: ohms a kilometre say nothing without the length")
        length = data["length_km"]
        if length <= 0.0:
            raise ValueError("length_km has to be above 0")
        if len(by_length) == 1:
            raise ValueError("a length says nothing without r_ohm_per_km and x_ohm_per_km")
    ohm = vn_kv**2 / base_mva
    end = "_per_km" if by_length else ""
    found: dict[str, float] = {}
    for name, field in ((f"r_ohm{end}", "r_pu"), (f"x_ohm{end}", "x_pu")):
        if name in data:
            found[field] = data[name] * length / ohm
    if f"c_uf{end}" in data:
        found["b_pu"] = 2.0 * math.pi * freq_hz * data[f"c_uf{end}"] * 1e-6 * length * ohm
    return found


def transformer_per_unit(
    data: Mapping[str, float], *, rate_mva: float | None, r_pu: float | None = None
) -> dict[str, float]:
    """``r_pu`` and ``x_pu`` of a transformer from its nameplate, per unit of its own rating.

    The short-circuit voltage is the whole impedance. The resistance is what the losses at the
    rated current say, or ``r_pu``, or 0 where neither is given, and the reactance is the rest.
    Raises ``ValueError`` with what is wrong.
    """
    losses = data.get("pk_kw")
    if losses is not None and r_pu is not None:
        raise ValueError("give the losses or the resistance, not both: pk_kw and r_pu")
    if losses is not None:
        if not rate_mva or rate_mva <= 0.0:
            raise ValueError("rate_mva is missing: the losses are read against the rated power")
        if losses < 0.0:
            raise ValueError("pk_kw cannot be below 0")
        r_pu = losses / 1000.0 / rate_mva
    percent = data.get("vk_percent")
    if percent is None:
        raise ValueError("vk_percent is missing: losses alone do not give the reactance")
    if percent <= 0.0:
        raise ValueError("vk_percent has to be above 0")
    whole, resistance = percent / 100.0, r_pu or 0.0
    if abs(resistance) >= whole:
        raise ValueError(
            f"a resistance of {resistance:g} pu does not fit in a short-circuit voltage of {percent:g} %"
        )
    return {"r_pu": resistance, "x_pu": math.sqrt(whole**2 - resistance**2)}


__all__ = [
    "LINE_DATA",
    "NAMEPLATE",
    "PER_LENGTH",
    "TRANSFORMER_DATA",
    "WHOLE",
    "line_per_unit",
    "transformer_per_unit",
]
