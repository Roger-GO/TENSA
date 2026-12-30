"""A case file that ANDES's readers take, as TENSA's own document.

PSS/E ``.raw`` and ``.dyr``, MATPOWER ``.m`` and ANDES's own ``.xlsx`` and ``.json`` are read by
ANDES into a System, which is written down as a case document and then let go. The document,
with the handle (model and idx) ANDES gave each element, is the open case.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tensa.core.codegen_cache import wait_for_background_warm
from tensa.core.dyr_columns import put_back_dyr_columns
from tensa.core.errors import CaseLoadError
from tensa.core.line_base import put_back_line_base
from tensa.core.rated_voltage import buses_without_rated_voltage
from tensa.core.unit_data import UnitKey, read_units
from tensa.engines.andes.build import device_records, event_devices_of, with_the_rest
from tensa.engines.andes.case_doc import LoadedSystem, network_document
from tensa.engines.andes.events import events_of
from tensa.engines.andes.keys import assign_andes_keys
from tensa.engines.angle_limits import AngleLimit, read_angle_limits
from tensa.engines.case_doc import CaseDocument
from tensa.engines.case_facts import CaseFactsError, GeneratorOpFact, read_case_facts
from tensa.engines.identity import CaseIdentity, read_identity
from tensa.engines.keys import KeyBook, branch_key, generator_key
from tensa.engines.language.held import Handle, HeldCase, open_case

if TYPE_CHECKING:
    from andes.system import System

_notice = logging.getLogger("tensa.notice")


@dataclass
class ReadCase:
    """What a file gave: the open case, and the keys of its elements with where each is from."""

    held: HeldCase
    book: KeyBook = field(default_factory=KeyBook)
    identity: CaseIdentity | None = None


def load_system(case_path: Path, addfiles: Sequence[Path] | None, *, notify: bool = True) -> System:
    """Read a case into a new System, before ``setup()``. Raises ``CaseLoadError``.

    The values of the ``.dyr`` records ANDES reads in an order other than
    PSS/E's are put back (``tensa.core.dyr_columns``); with ``notify``
    each correction is said on ``tensa.notice``. So is the base of the lines
    of a file that is not on 100 MVA (``tensa.core.line_base``).
    """
    import andes  # heavy import, kept lazy

    if not case_path.exists():
        raise CaseLoadError(str(case_path), "file does not exist")

    # A 0-byte file (e.g. a save that was interrupted before the atomic
    # write landed) is not a valid case; ANDES would raise a cryptic
    # "File is not a zip file". Catch it early with an actionable message.
    with contextlib.suppress(OSError):
        if case_path.stat().st_size == 0:
            raise CaseLoadError(
                str(case_path),
                "the file is empty or corrupt — re-save the case "
                "(an interrupted save can leave a 0-byte file)",
            )

    # Building the System is what makes ANDES generate code it lacks, so wait for
    # the server's background generation instead of running a second one.
    wait_for_background_warm()
    try:
        ss = andes.load(
            str(case_path),
            addfile=[str(a) for a in addfiles] if addfiles else None,
            setup=False,
            no_output=True,
            default_config=True,
        )
    except CaseLoadError:
        raise
    except Exception as exc:  # noqa: BLE001 - wrap and re-raise
        detail = str(exc)
        if "not a zip" in detail.lower() or "badzipfile" in detail.lower():
            detail = (
                "the file is empty or corrupt — re-save the case "
                "(an interrupted save can leave a 0-byte/invalid file)"
            )
        raise CaseLoadError(str(case_path), detail) from exc

    if ss is None:
        raise CaseLoadError(str(case_path), "andes.load returned None")
    put_back_line_base(ss, case_path, notify=notify)
    put_back_dyr_columns(ss, list(addfiles) if addfiles else None, notify=notify)
    return ss


def read_with_andes(case_path: Path, addfiles: Sequence[Path] | None = None) -> ReadCase:
    """The open case of a file one of ANDES's readers takes."""
    ss = load_system(case_path, addfiles)
    return case_of_system(ss, case_path, addfiles or ())


def case_of_system(
    ss: Any, case_path: Path | None = None, addfiles: Sequence[Path] = (), book: KeyBook | None = None
) -> ReadCase:
    """The open case that a System which is not set up holds, and nothing was added to since."""
    from tensa.core.wrapper.topology import snapshot_of

    identity = _identity_of(case_path)
    book = assign_andes_keys(ss, identity, book)
    loaded = LoadedSystem(
        ss=ss,
        snapshot=snapshot_of(
            ss, buses_without_rated_voltage(ss, case_path) if case_path is not None else frozenset()
        ),
        book=book,
        path=case_path,
        addfiles=addfiles,
        identity=identity,
        units=_units_of(case_path, book),
        angles=_angles_of(case_path, book),
    )
    document = network_document(loaded)
    keys: dict[tuple[str, int | str], str] = {}
    handles: dict[str, Handle] = {}
    for name, model in ss.models.items():
        for idx in model.idx.v[: model.n]:
            key = book.key_of(name, idx)
            if key is not None:
                keys[(name, idx)] = key
                handles[key] = (name, idx)
    devices, loose = device_records(ss, keys)
    document = with_the_rest(document.model_copy(update={"devices": devices}), ss, handles)
    notes = [*document.notes, *loose]
    by_text = {(name, str(idx)): key for (name, idx), key in keys.items()}
    events, names = _events(ss, document, by_text, notes)
    gone = [key for key, (name, _) in handles.items() if name == "ZIP" and not _split_acts(document, key)]
    if gone:
        notes.append(
            "these splits of a load by the voltage (ZIP) are out of service, and are left out: "
            + ", ".join(gone)
        )
    kept = {key: handle for key, handle in handles.items() if key not in gone}
    document = document.model_copy(update={"events": events, "notes": notes})
    return ReadCase(open_case(document, kept | names), book, identity)


def _split_acts(document: CaseDocument, key: str) -> bool:
    load = key.removesuffix("/zip")
    return any(record.key == load and record.zip is not None for record in document.loads)


def _events(
    ss: Any, document: CaseDocument, keys: Mapping[tuple[str, str], str], notes: list[str]
) -> tuple[list[dict[str, Any]], dict[str, Handle]]:
    """The events of the document, and the handle of the device each came from."""
    events: list[dict[str, Any]] = []
    handles: dict[str, Handle] = {}
    for number, (device, told) in enumerate(events_of(event_devices_of(ss), document, keys, notes), 1):
        key = f"event:{number}"
        event = {"key": key, **told}
        if device.name is not None:
            event["name"] = device.name
        if not device.in_service:
            event["in_service"] = False
        events.append(event)
        handles[key] = (device.kind, device.idx)
    return events, handles


def _identity_of(case_path: Path | None) -> CaseIdentity | None:
    """The identity of ``case_path``, or ``None`` when it cannot be read.

    Only ``.raw`` and ``.m`` files have an identity reader; anything else
    (xlsx, json, dyr) keys its elements by order. A failure of the reader
    is a warning, never a failed load.
    """
    if case_path is None or case_path.suffix.lower() not in (".raw", ".m"):
        return None
    try:
        return read_identity(case_path)
    except Exception as exc:  # noqa: BLE001 - never fail a load over keys
        _notice.warning(
            "keys: the identity of %s could not be read (%s); keys are assigned by order",
            case_path.name,
            exc,
        )
        return None


def _units_of(case_path: Path | None, book: KeyBook) -> dict[UnitKey, GeneratorOpFact]:
    """What the file says of its generators' costs and ramps, by the element of each.

    A ``.m`` file has it in its own columns, and an ``.xlsx`` or ``.json`` that TENSA
    saved on a sheet of its own (``tensa.core.unit_data``). A file whose data cannot be
    read is a warning, never a failed load.
    """
    if case_path is None:
        return {}
    try:
        if case_path.suffix.lower() != ".m":
            return read_units(case_path)
        facts = read_case_facts(case_path)
    except (OSError, ValueError, CaseFactsError) as exc:
        _notice.warning("the generation costs in %s could not be read: %s", case_path.name, exc)
        return {}
    entries = (
        (book.entry_of(generator_key(fact.bus, fact.gen_id)), fact) for fact in facts.generator_ops
    )
    return {(entry.model, str(entry.idx)): fact for entry, fact in entries if entry}


def _angles_of(case_path: Path | None, book: KeyBook) -> dict[str, AngleLimit]:
    """The limits the file has of the angle across its branches, by the idx of each."""
    if case_path is None:
        return {}
    try:
        if case_path.suffix.lower() != ".m":
            return read_angle_limits(case_path)
        facts = read_case_facts(case_path)
    except (OSError, ValueError, CaseFactsError) as exc:
        _notice.warning("the angle limits in %s could not be read: %s", case_path.name, exc)
        return {}
    entries = (
        (book.entry_of(branch_key(*branch)), limit) for branch, limit in facts.angle_limits.items()
    )
    return {str(entry.idx): limit for entry, limit in entries if entry}


__all__ = ["ReadCase", "case_of_system", "load_system", "read_with_andes"]
