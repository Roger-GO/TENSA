"""The change of a unit's reference, on a System of ANDES.

Everything else that happens in a run is made with the System (``tensa.engines.andes.build``). A
reference is found once its devices are there.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from tensa.core.errors import DisturbanceValidationError
from tensa.core.wrapper.base import WrapperBase
from tensa.engines.andes.bases import Ratings

if TYPE_CHECKING:
    from andes.system import System

# The value the equations read where a governor's declared ``pref0`` is read by none.
_POWER_REFERENCE_READ = {"IEEEG1": "tm012", "HYGOV": "q0", "HYGOVDB": "q0"}


def _is_read(model: Any, name: str) -> bool:
    """Whether an equation of ``model`` that is evaluated during a run holds ``name``."""
    held = [getattr(item, "e_str", None) for item in model.cache.all_vars.values()]
    held += [getattr(item, "v_str", None) for item in model.services_var.values()]
    return any(text and re.search(rf"\b{re.escape(name)}\b", str(text)) for text in held)


class DisturbanceMixin(WrapperBase):
    """Moves the reference of a unit in a run."""

    def _move_setpoint(self, ss: System, event: dict[str, Any]) -> None:
        """Put a ``setpoint`` of a study document on ``ss``, as an ``Alter`` of the value its
        controller, or its machine, reads the reference from."""
        unit, signal = str(event["target"]), str(event["signal"])
        found = self.setpoint_target(ss, unit, signal)
        per_unit = found.pop("per_unit")
        method, amount = event.get("method") or "=", float(event["value"])
        if per_unit is not None:
            if method not in ("+", "-"):
                raise DisturbanceValidationError(
                    f"the {signal} of {unit} is a flow in {found['model']}, so only "
                    "a step of it can be told (method + or -)"
                )
            amount *= per_unit
        ss.add("Alter", {**found, "t": event["t"], "method": method, "amount": amount})

    def setpoint_target(self, ss: System, key: str, signal: str) -> dict[str, Any]:
        """The device and the value an ``Alter`` changes to move a unit's reference.

        ANDES names the references a model takes (``_setpoints``) and finds the
        controller of a machine or a converter that has one. ``key`` is a generating
        unit; ``signal`` is ``p_ref``, ``q_ref``, ``v_ref`` or ``omega_ref``. A unit
        without a governor takes ``p_ref`` as its mechanical power, and one without an
        exciter has no voltage reference.

        ``per_unit`` is what one per unit of the reference is in the value found. It is
        ``None`` where the value is the reference itself; where it is a number the value
        has an offset too, and only a step of it can be told.

        Some governors declare a reference that none of their equations read (contract 17
        in ``ANDES_VERSIONS.md``): the value they do read is taken, or the reference is
        refused, so that a step never passes without effect.
        """
        for entry in self.keys().entries():
            if not entry.key.startswith(f"{key}/"):
                continue
            model = getattr(ss, entry.model, None)
            group = ss.groups.get(getattr(model, "group", ""))
            if group is None or not hasattr(type(group), "_setpoint_priority"):
                continue
            name = "pref" if signal == "omega_ref" else signal.replace("_", "")
            try:
                found, idx = group._resolve_setpoint(ss, entry.idx, name)  # noqa: SLF001
            except KeyError:
                continue
            finally:
                # ANDES keeps the lookup, and an element may still be added.
                group.__dict__.pop("_ctrl_cache", None)
            per_unit: float | None = None
            if signal == "omega_ref":
                source = "wref0"
            elif signal == "v_ref" and found.class_name == entry.model and found.group == "SynGen":
                # The machine's own is its field voltage.
                continue
            else:
                source = found._setpoints[name]  # noqa: SLF001
            if signal == "p_ref" and not _is_read(found, source):
                source = _POWER_REFERENCE_READ.get(found.class_name, source)
                if source == "q0":
                    # The flow of a hydro turbine, per unit of its rating: the power is
                    # At (q0 - qNL), and the reference is per unit of the system base.
                    at = list(found.idx.v).index(idx)
                    given = found.At.v if found.At.vin is None else found.At.vin
                    per_unit = 1.0 / (float(given[at]) * Ratings(ss).in_a_run(found, "At", at))
            if not _is_read(found, source):
                raise DisturbanceValidationError(
                    f"{key} has no reference {signal} to move: none of the equations of "
                    f"{found.class_name} in ANDES reads one"
                )
            return {
                "model": found.class_name,
                "dev": idx,
                "src": source,
                "per_unit": per_unit,
            }
        raise DisturbanceValidationError(f"{key} has no model that takes the reference {signal}")
