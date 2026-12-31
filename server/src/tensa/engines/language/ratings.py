"""What a device is rated for where the case does not say, which is what it is connected to.

The usual 100 MVA and 110 kV of the catalogue would be a rating of another network.
"""

from __future__ import annotations

from typing import Any

from tensa.engines.case_doc import CaseDocument, DeviceRecord, system_base


class Ratings:
    """The ratings of the buses, the nodes and the generators of a case, for what stands on them."""

    def __init__(self, document: CaseDocument) -> None:
        self._volts = {bus.key: bus.vn_kv for bus in document.buses}
        numbers = {bus.number: bus.vn_kv for bus in document.buses}
        self._units = {
            unit.key: {"Sn": unit.mbase_mva, "ra": unit.r_source_pu, "Vn": numbers.get(unit.bus)}
            for unit in document.generators
        }
        self._nodes = {
            device.key: device.params.get("Vdcn") for device in document.devices if device.kind == "Node"
        }
        self._base = system_base(document)

    def of(self, record: DeviceRecord) -> dict[str, Any]:
        """The ratings of what ``record`` is connected to, for the ones it gives none of its own."""
        found: dict[str, Any] = {"Sn": self._base, "Vn": self._volts.get(str(record.refs.get("bus")))}
        for end in ("1", "2"):
            found[f"Vdcn{end}"] = self._nodes.get(str(record.refs.get(f"node{end}")))
        unit = self._units.get(str(record.refs.get("gen")), {})
        found |= {name: value for name, value in unit.items() if value}
        return {name: value for name, value in found.items() if value is not None}


__all__ = ["Ratings"]
