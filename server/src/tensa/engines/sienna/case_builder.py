"""A PowerSystems System made of a case document, for a session or as a file.

The Julia side is ``julia/TensaSiennaCase.jl``, which takes the document as JSON and names
everything by its fields. This module is what stands before it: the edits of a session applied
to the document, the call through :class:`~tensa.engines.sienna.bridge.JuliaBridge`, and the
file ``to_json`` writes put where it was asked for. Julia itself writes in a folder of its own
only, so a write that fails leaves the file that was there.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tensa.core.errors import CaseSaveError
from tensa.engines.case_doc import (
    CaseDocument,
    LineRecord,
    LoadRecord,
    ShuntRecord,
    TransformerRecord,
)
from tensa.engines.language.holding import holding
from tensa.engines.language.plain import NO_RECORD_GROUPS, SWITCHED_SHUNTS
from tensa.engines.sienna.edit_log import AddElementOp, NeutralOp, SetFieldOp
from tensa.engines.to_earth import branch_to_earth, line_scale, switched_blocks

if TYPE_CHECKING:
    from tensa.engines.sienna.bridge import JuliaBridge

#: Where the elements an edit can name are in the document.
_LISTS = ("loads", "generators", "lines", "transformers", "shunts")


def with_edits(document: CaseDocument, ops: Iterable[NeutralOp]) -> CaseDocument:
    """``document`` with the edits of a session made, as a document of its own.

    The fields of the edit log are the document's own (``p_mw``, ``in_service``), so an edit is
    a change of the document and the System is built from what comes out. An element that is
    taken out takes its load profile along, and a unit that is given a voltage on a bus none is
    held at holds it from then on.
    """
    ops = list(ops)
    if not ops:
        return document
    edited = document.model_copy(deep=True)
    for op in ops:
        if isinstance(op, AddElementOp):
            _add(edited, op)
        elif isinstance(op, SetFieldOp):
            record = next(
                record for name in _LISTS for record in getattr(edited, name) if record.key == op.key
            )
            setattr(record, op.field, op.value)
            if op.field == "v_set_pu":
                for bus in edited.buses:
                    if bus.number == record.bus and bus.type == "pq":
                        bus.type = "pv"
        else:
            edited.loads = [load for load in edited.loads if load.key != op.key]
            edited.shunts = [shunt for shunt in edited.shunts if shunt.key != op.key]
            if edited.series is not None:
                edited.series.load = [row for row in edited.series.load if row.applies_to != op.key]
    return edited


def _add(document: CaseDocument, op: AddElementOp) -> None:
    """A load or a shunt an edit adds. Its id is the one its key ends in."""
    kind, _, rest = op.key.partition(":")
    ident = rest.partition("-")[2]
    if kind == "load":
        document.loads.append(LoadRecord(key=op.key, id=ident, **op.fields))
    else:
        document.shunts.append(ShuntRecord(key=op.key, id=ident, **op.fields))


def build_session(
    bridge: JuliaBridge, document: CaseDocument, scratch: Path, unsimulated: str = "leave_out"
) -> tuple[Any, dict[str, Any]]:
    """The Julia session of the System of ``document``, and what the build says of it.

    ``unsimulated`` is what becomes of a dynamic model PowerSystems has a type for and the
    simulation no equations: ``"leave_out"`` for a session, ``"keep"`` for a file.
    """
    return bridge.build_case(document_json(document), rules_json(document), scratch, unsimulated)


def document_json(document: CaseDocument) -> str:
    """The document as the text Julia reads."""
    return document.model_dump_json(by_alias=True)


def rules_json(document: CaseDocument) -> str:
    """What the rules every engine shares say of the document, as Julia reads it.

    ``volts`` has the voltage of each unit that holds one, ``notes`` what is said of that, and
    ``earth`` what each branch has to earth at its two ends behind its ratio: the conductance
    and the susceptance, per unit of the system base. ``switched`` is the fixed part of each
    switched shunt that no shunt of the document stands for, in the same terms, with its bus,
    and ``network_groups`` the groups whose elements act on the network.
    """
    held = holding(document)
    base = document.base_mva or 0.0
    vn = {bus.number: bus.vn_kv for bus in document.buses}
    earth = {}
    # Julia refuses a document without a base, with the reason.
    branches: list[LineRecord | TransformerRecord] = [*document.lines, *document.transformers]
    for branch in branches if base else []:
        ends = branch_to_earth(branch, _scale(branch, vn, base), base)
        earth[branch.key] = [[end.real / base, end.imag / base] for end in ends]
    return json.dumps(
        {
            "volts": held.volts,
            "notes": held.notes,
            "earth": earth,
            "switched": _switched(document, base, vn) if base else {},
            "network_groups": sorted(NO_RECORD_GROUPS),
        }
    )


def _switched(document: CaseDocument, base: float, vn: Mapping[int, float | None]) -> dict[str, Any]:
    """The switched shunts by key: the bus and the fixed part, or null where the document has a
    shunt of that key, which stands for it."""
    numbers = {bus.key: bus.number for bus in document.buses}
    shunts = {shunt.key for shunt in document.shunts}
    found: dict[str, Any] = {}
    for device in document.devices:
        bus = numbers.get(str(device.refs.get("bus")))
        if device.kind not in SWITCHED_SHUNTS or bus is None:
            continue
        found[device.key] = None
        if device.key not in shunts:
            fixed, _ = switched_blocks(device, base, vn[bus])
            found[device.key] = {"bus": bus, "y": [fixed.real / base, fixed.imag / base]}
    return found


def _scale(branch: LineRecord | TransformerRecord, vn: Mapping[int, float | None], base: float) -> float:
    """What takes an impedance of the branch on its own base to the system base."""
    rated = vn[branch.from_bus]
    if isinstance(branch, LineRecord):
        return line_scale(branch, rated, base)
    step = branch.vn_from_kv / rated if branch.vn_from_kv and rated else 1.0
    return base / (branch.rate_mva or base) * step**2


def operations_rows(document: CaseDocument) -> list[dict[str, Any]]:
    """The ramp rates of the units by key, in MW per minute, for the operations studies."""
    return [
        {
            "key": unit.key,
            "ramp_up_mw_per_min": unit.op.ramp_up_mw_per_min,
            "ramp_down_mw_per_min": unit.op.ramp_down_mw_per_min,
        }
        for unit in document.generators
        if unit.op is not None
    ]


def write_sienna_file(
    document: CaseDocument, path: Path, *, bridge: JuliaBridge | None = None
) -> list[str]:
    """Write ``document`` as the JSON file PowerSystems reads (``System(path)``).

    PowerSystems puts its time series and its metadata in files beside it, named after it, and
    they belong with it. The answer is what the System has no place for or holds another way,
    in words; the file carries all of that as well, in the ``ext`` of its components, so that
    :func:`~tensa.engines.sienna.read.read_sienna_file` gives the document back.

    The caller has checked ``path`` against the workspace. Raises :class:`CaseSaveError` for a
    name that does not end in ``.json`` or a folder that is not there, and
    :class:`~tensa.core.errors.SiennaError` for a document PowerSystems cannot hold.
    """
    if path.suffix.lower() != ".json":
        raise CaseSaveError(f"a file of PowerSystems ends in .json, and {path.name} does not")
    if not path.parent.is_dir():
        raise CaseSaveError(f"there is no folder for {path.name}")
    if bridge is None:
        from tensa.engines.sienna.bridge import JuliaBridge

        bridge = JuliaBridge()
    # On the same drive as the file, so that each part can be moved there in one step. Julia
    # can hold the time series file open for a while, which Windows does not let go of.
    with tempfile.TemporaryDirectory(
        prefix=".sienna-", dir=path.parent, ignore_cleanup_errors=True
    ) as folder:
        made = Path(folder) / "file"
        made.mkdir()
        scratch = Path(folder) / "series"
        scratch.mkdir()
        answer = bridge.export_case(
            document_json(document), rules_json(document), made / path.name, scratch
        )
        parts = sorted(made.iterdir(), key=lambda part: part.name == path.name)
        if not any(part.name == path.name for part in parts):
            raise CaseSaveError(f"PowerSystems wrote no {path.name}")
        # The file itself last: it names the others.
        for part in parts:
            os.replace(part, path.parent / part.name)
    said = {row["key"] for row in answer.get("unsupported") or []}
    left_out = [
        f"{key} is not in the System: {why}"
        for key, why in (answer.get("left_out") or {}).items()
        if key not in said
    ]
    return [*map(str, answer["notes"]), *map(str, answer["dynamics_notes"]), *left_out]


__all__ = [
    "build_session",
    "document_json",
    "rules_json",
    "operations_rows",
    "with_edits",
    "write_sienna_file",
]
