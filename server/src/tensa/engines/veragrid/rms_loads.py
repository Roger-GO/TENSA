"""The loads of a VeraGrid run and eigenvalue analysis, each with one block of equations.

VeraGrid has a template for a constant impedance, one for a constant current and one for
constant power, and takes one of them for a load. A load of a case can be all three at once, so
the block here is the sum of the parts: at the voltage ``V`` it draws

``P0 * (z V^2 + i V + p) / (z V0^2 + i V0 + p)``

with ``z``, ``i`` and ``p`` the shares of its power at 1 pu, ``V0`` the voltage of the power flow
and ``P0`` what it draws there. The reactive power has shares of its own. ``P0`` and ``Q0`` are
parameters an event can change, so a load step acts on every part of the load.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from tensa.core.errors import AndesAppError
from tensa.engines.case_doc import CaseDocument
from tensa.engines.load_shares import load_notes
from tensa.engines.veragrid.keymap import KeyMap

#: The shares of constant impedance, current and power a request gives every load.
_ASKED = {"impedance": (1.0, 0.0, 0.0), "power": (0.0, 0.0, 1.0)}

Shares = Sequence[float]


def _law(shares: Shares, v: Any, v0: Any) -> Any:
    """The part of the power at ``v0`` that a load with ``shares`` draws at ``v``."""

    def at(volts: Any) -> Any:
        terms = [
            share if power is None else share * power
            for share, power in zip(shares, (volts * volts, volts, None), strict=True)
            if share
        ]
        whole = terms[0]
        for term in terms[1:]:
            whole = whole + term
        return whole

    return at(v) / at(v0)


def _load_block(factory: Any, p: Shares, q: Shares) -> Any:
    """The equations of a load whose powers have these shares at 1 pu."""
    from VeraGridEngine.enumerations import VarPowerFlowReferenceType as Reference
    from VeraGridEngine.Utils.Symbolic.block import Block

    v = factory.add_var("Vm", reference=Reference.Vm)
    angle = factory.add_var("Va", reference=Reference.Va)
    p0, q0, v0 = (factory.add_var(name) for name in ("P0", "Q0", "V0"))
    drawn_p = factory.add_var("P", reference=Reference.P)
    drawn_q = factory.add_var("Q", reference=Reference.Q)
    return Block(
        name="Load of the case",
        in_vars=[v, angle],
        out_vars=[drawn_p, drawn_q],
        algebraic_vars=[drawn_p, drawn_q],
        algebraic_eqs=[drawn_p - p0 * _law(p, v, v0), drawn_q - q0 * _law(q, v, v0)],
        # Each is what the power flow left, until an event changes it.
        event_dict={p0: drawn_p, q0: drawn_q, v0: v},
        external_mapping={
            Reference.Va: angle, Reference.Vm: v, Reference.P: drawn_p, Reference.Q: drawn_q,
        },
    )  # fmt: skip


def attach_loads(
    grid: Any, keys: KeyMap, document: CaseDocument, load_model: str | None
) -> list[str]:
    """Give each load its equations and answer what a result says of them.

    A motor or a composite load of the case has its own by now, and keeps them.
    """
    if load_model not in (None, "as-case", *_ASKED):
        raise AndesAppError(
            f"unknown load_model {load_model!r}; expected 'impedance', 'power' or 'as-case'"
        )
    from VeraGridEngine.Utils.Symbolic.templates_common_functions import set_rms_model

    asked = _ASKED.get(load_model or "")
    given = {record.key: record.zip for record in document.loads}
    own: set[str] = set()
    for key, load in keys.loads.items():
        if not load.rms_model.empty():
            own.add(key)
            continue
        shares = given[key]
        p: Shares
        q: Shares
        if asked is not None or shares is None:
            p, q = (asked or _ASKED["impedance"],) * 2
        else:
            p, q = tuple(shares.p), tuple(shares.q)
        set_rms_model(load, _load_block(grid.var_factory, p, q), grid.var_factory)
    return load_notes(document, load_model, own)


__all__ = ["attach_loads"]
