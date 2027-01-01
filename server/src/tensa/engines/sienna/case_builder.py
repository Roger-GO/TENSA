"""A PowerSystems System made of a case document, for a session or as a file.

The Julia side is ``julia/TensaSiennaCase.jl``, which takes the document as JSON and names
everything by its fields. This module is what stands before it: the call through :class:`~tensa.engines.sienna.bridge.JuliaBridge`, and the
file ``to_json`` writes put where it was asked for. Julia itself writes in a folder of its own
only, so a write that fails leaves the file that was there.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tensa.core.errors import CaseSaveError
from tensa.engines.case_doc import CaseDocument, LineRecord, TransformerRecord
from tensa.engines.keys import named
from tensa.engines.language.holding import holding
from tensa.engines.language.plain import NO_RECORD_GROUPS, SWITCHED_SHUNTS
from tensa.engines.language.psse import ratings_of_their_own
from tensa.engines.left_out import PARTS, parameters_left_out
from tensa.engines.one_reference import with_one_reference
from tensa.engines.starting import starting_voltages
from tensa.engines.to_earth import branch_scale, branch_to_earth, switched_blocks

if TYPE_CHECKING:
    from tensa.engines.sienna.bridge import JuliaBridge


#: Said of a file of a case with models PowerSystems lacks, which ``_keep_document!`` keeps in it.
_KEPT_BESIDE = (
    "What is left out of the System is kept beside it in the file. TENSA reads it back, and "
    "another program that opens the file does not see it."
)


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

    ``volts`` has the voltage of each unit that holds one, ``starts`` the magnitude and the angle
    in degrees each bus starts at (``starting.py``), ``balance`` the units that meet the
    balance of a reference bus, ``notes`` what is said of that, and
    ``earth`` what each branch has to earth at its two ends behind its ratio: the conductance
    and the susceptance, per unit of the system base. ``switched`` is the fixed part of each
    switched shunt that no shunt of the document stands for, in the same terms, with its bus,
    ``network_groups`` the groups whose elements act on the network, and ``other_references``
    the reference buses beside the one a connected part keeps where it is only a reference.
    """
    held = holding(document)
    one, _names = with_one_reference(document)
    base = document.base_mva or 0.0
    vn = {bus.number: bus.vn_kv for bus in document.buses}
    earth = {}
    # Julia refuses a document without a base, with the reason.
    branches: list[LineRecord | TransformerRecord] = [*document.lines, *document.transformers]
    for branch in branches if base else []:
        ends = branch_to_earth(branch, branch_scale(branch, vn, base), base)
        earth[branch.key] = [[end.real / base, end.imag / base] for end in ends]
    return json.dumps(
        {
            "volts": held.volts,
            "starts": {
                str(number): start for number, start in starting_voltages(document).items()
            }
            if base
            else {},
            "balance": sorted(held.balance),
            "notes": held.notes,
            "earth": earth,
            "switched": _switched(document, base, vn) if base else {},
            "network_groups": sorted(NO_RECORD_GROUPS),
            "other_references": [
                bus.number
                for bus, kept in zip(document.buses, one.buses, strict=True)
                if bus.type != kept.type
            ],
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


#: The parts of a case (:data:`~tensa.engines.left_out.PARTS`) that are in the ``ext`` of a
#: component alone, by the fields ``_keep!`` of ``TensaSiennaCase.jl`` puts there.
_IN_EXT = (
    "owners", "area_slack", "source_impedance", "subtransient", "rated_power_factor",
)


def _only_in_ext(document: CaseDocument) -> list[str]:
    """What the file has beside its System, where TENSA alone looks for it."""
    held = [
        f"{what} ({named(keys)})"
        for part, what, having in PARTS
        if part in _IN_EXT and (keys := having(document))
    ]
    held += [f"{what} ({named(keys)})" for what, keys in ratings_of_their_own(document).items()]
    if parameters := parameters_left_out(document):
        held.append(parameters)
    if not held:
        return []
    return [
        "PowerSystems has no place for these values of the case. The file keeps them beside its "
        f"components, where TENSA reads them back and another program does not look: {'; '.join(held)}."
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
    if answer.get("left_out"):
        left_out.append(_KEPT_BESIDE)
    return [*map(str, answer["notes"]), *map(str, answer["dynamics_notes"]), *_only_in_ext(document), *left_out]


__all__ = [
    "build_session",
    "document_json",
    "rules_json",
    "write_sienna_file",
]
