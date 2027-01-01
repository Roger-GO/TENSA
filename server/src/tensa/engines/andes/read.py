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
from tensa.engines.andes.bases import published
from tensa.engines.andes.build import device_records, event_devices_of, with_the_rest
from tensa.engines.andes.case_doc import LoadedSystem, network_document
from tensa.engines.andes.events import EventDevice, events_of
from tensa.engines.andes.files import (
    take_the_keys_of,
    with_the_rest_of,
    with_units_that_hold_nothing,
)
from tensa.engines.andes.keys import assign_andes_keys
from tensa.engines.angle_limits import AngleLimit, read_angle_limits
from tensa.engines.case_doc import CaseDocument, DeviceRecord
from tensa.engines.case_facts import CaseFactsError, GeneratorOpFact, read_case_facts
from tensa.engines.identity import CaseIdentity, read_identity
from tensa.engines.keys import KeyBook, branch_key, generator_key
from tensa.engines.language import kinds
from tensa.engines.language.held import Handle, HeldCase, follow_keys, free_key, open_case
from tensa.engines.language.psse import read_records, split_records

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
    """The open case of a file one of ANDES's readers takes.

    The dynamic data beside a PSS/E ``.raw`` are read by TENSA (``language/psse.py``), which
    keeps every model a record is of. ANDES's reader knows some forty, and gives an exciter it
    has no model for the constants of another without a word.

    An xlsx or JSON file of ANDES has some constants on the base ANDES computes with, and they are
    put on that of the published model (``bases.py``). A PSS/E record has them there already.
    """
    dynamics = [path for path in addfiles or () if path.suffix.lower() == ".dyr"]
    if not dynamics:
        return case_of_system(published(load_system(case_path, addfiles)), case_path, addfiles or ())
    rest = [path for path in addfiles or () if path not in dynamics]
    ss = published(load_system(case_path, rest))
    return _with_records(ss, case_of_system(ss, case_path, addfiles or ()), dynamics)


def _text_of(path: Path) -> str:
    try:
        content = path.read_bytes()
    except OSError as exc:
        raise CaseLoadError(str(path), str(exc)) from exc
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("latin-1")


def _with_records(ss: Any, read: ReadCase, files: Sequence[Path]) -> ReadCase:
    """``read`` with the dynamic elements of its ``.dyr`` files."""
    before = read.held.document
    units = {unit.key for unit in before.generators}
    taken = set(read.held.handles)
    counts: dict[str, int] = {}

    def key_for(kind: str, on: str) -> str:
        counts[kind] = counts.get(kind, 0) + 1
        key = free_key(taken, kind, f"{kind}_{counts[kind]}", on if on in units else None)
        taken.add(key)
        return key

    # A record of one file can be connected to a machine of another.
    texts = [without_events(_text_of(path)) for path in files]
    found = read_records("\n".join(text for text, _ in texts), before, key_for)
    shown = ", ".join(path.name for path in files)
    for problem in found.problems:
        _notice.warning("%s: %s", shown, problem)
    notes = [*before.notes, *(f"{shown}: {problem}" for problem in found.problems)]
    document = before.model_copy(update={"devices": [*before.devices, *found.devices]})
    handles = {**read.held.handles, **_numbered(ss, read.held.handles, found.devices)}
    keys = {(name, str(idx)): key for key, (name, idx) in handles.items()}
    acting = [
        EventDevice(kind=kind, idx=f"{kind}_{number}", params=params)
        for number, (kind, params) in enumerate((one for _, events in texts for one in events), 1)
    ]
    told, names = _numbered_events(events_of(acting, document, keys, notes))
    held = open_case(document.model_copy(update={"events": told, "notes": notes}), handles | names)
    follow_keys(read.book, held)
    return ReadCase(held, read.book, read.identity)


#: The records ANDES has of its own in a dynamic file, and the names of their values.
_EVENTS_OF_ANDES = {"TOGGLE": ("Toggle", ("model", "dev", "t")), "FAULT": ("Fault", ("bus", "tf", "tc", "xf", "rf"))}


def without_events(text: str) -> tuple[str, list[tuple[str, dict[str, Any]]]]:
    """A ``.dyr`` file less the events ANDES has records for in it, and those events."""
    kept: list[str] = []
    events: list[tuple[str, dict[str, Any]]] = []
    for tokens in split_records(text):
        name = tokens[1].upper() if len(tokens) > 1 else ""
        if name in _EVENTS_OF_ANDES:
            kind, params = _EVENTS_OF_ANDES[name]
            given = [tokens[0], *tokens[2:]]
            events.append((kind, {own: _number_of(value) for own, value in zip(params, given, strict=False)}))
        else:
            kept.append(" ".join(f"'{token}'" for token in tokens) + " /")
    return "\n".join(kept), events


def _number_of(token: str) -> float | int | str:
    for kind in (int, float):
        with contextlib.suppress(ValueError):
            return kind(token)
    return token


def _numbered(
    ss: Any, handles: Mapping[str, Handle], devices: Sequence[DeviceRecord]
) -> dict[str, Handle]:
    """The handle of each device of a dynamic file, with the number ANDES's reader gives it: its
    place among all of its group, the kinds in the order of that reader. An edit or an event
    kept from an earlier visit names a device by it."""
    import andes
    import yaml  # type: ignore[import-untyped]
    from andes.io.psse import sort_psse_models

    records = yaml.safe_load((Path(andes.__file__).parent / "io" / "psse-dyr.yaml").read_text("utf-8"))
    order = {name: place for place, name in enumerate(sort_psse_models(records, ss))}
    count: dict[str, int] = {}
    for kind, _ in handles.values():
        group = str(kinds()[kind]["group"])
        count[group] = count.get(group, 0) + 1
    numbered: dict[str, Handle] = {}
    for device in sorted(devices, key=lambda one: order.get(one.kind, len(order))):
        group = str(kinds()[device.kind]["group"])
        count[group] = count.get(group, 0) + 1
        numbered[device.key] = (device.kind, f"{device.kind}_{count[group]}")
    return numbered


def _with_free_balance(ss: Any, document: CaseDocument, book: KeyBook) -> CaseDocument:
    """``document`` without the output of a ``Slack`` that has a ``PV`` beside it.

    ANDES starts from that value and has the ``Slack`` alone meet the balance, so it is no output
    the unit is to give. That holds of a ``PV`` that is off too, which may be put in service. Two
    of a kind on a bus share the balance, as two units with one do.
    """
    given = set(ss.PV.bus.v)
    free = {
        book.key_of("Slack", ss.Slack.idx.v[at])
        for at in range(ss.Slack.n)
        if ss.Slack.bus.v[at] in given
    }
    units = [
        unit.model_copy(update={"p_mw": None}) if unit.key in free else unit
        for unit in document.generators
    ]
    return document.model_copy(update={"generators": units}) if free else document


def case_of_system(
    ss: Any, case_path: Path | None = None, addfiles: Sequence[Path] = (), book: KeyBook | None = None
) -> ReadCase:
    """The open case that a System which is not set up holds, and nothing was added to since."""
    from tensa.core.wrapper.topology import snapshot_of

    identity = _identity_of(case_path)
    saved = case_path is not None and case_path.suffix.lower() in (".xlsx", ".json")
    of_devices: dict[tuple[str, str], str] = {}
    if case_path is not None and saved:
        book = book or KeyBook()
        of_devices = take_the_keys_of(ss, case_path, book)
    book = assign_andes_keys(ss, identity, book, of_devices)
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
        voltages=_voltages_found(ss, case_path, addfiles),
    )
    document = _with_free_balance(ss, network_document(loaded), book)
    keys: dict[tuple[str, int | str], str] = {}
    handles: dict[str, Handle] = {}
    for name, model in ss.models.items():
        for idx in model.idx.v[: model.n]:
            key = book.key_of(name, idx)
            if key is not None:
                keys[(name, idx)] = key
                handles[key] = (name, idx)
    if case_path is not None and saved:
        document = with_units_that_hold_nothing(document, case_path, handles)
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
    held = open_case(document.model_copy(update={"events": events, "notes": notes}), kept | names)
    if case_path is not None and saved:
        # The part beside the file says what the case reads as once it is opened.
        whole = with_the_rest_of(held.document, case_path)
        if whole is not held.document:
            held = open_case(whole, kept | names)
    return ReadCase(held, book, identity)


def _voltages_found(
    ss: Any, case_path: Path | None, addfiles: Sequence[Path]
) -> dict[int | str, float]:
    """The voltages of the power flow of a file with loads that ANDES splits by the voltage.

    ANDES's power flow has every load at its stated power and a ``ZIP`` splits that power at the
    voltage found, so that voltage is part of what the file says of the load. The power flow is
    solved on a System of its own. Empty where there is no such load or no solution.
    """
    if case_path is None or not any(ss.ZIP.u.v):
        return {}
    beside = load_system(case_path, addfiles, notify=False)
    try:
        beside.setup()
        beside.PFlow.config.tol = 1e-10
        beside.PFlow.run()
    except Exception:  # noqa: BLE001 - a case can be one that is still to be completed
        return {}
    if not beside.PFlow.converged:
        return {}
    return dict(zip(beside.Bus.idx.v, map(float, beside.Bus.v.v), strict=True))


def _split_acts(document: CaseDocument, key: str) -> bool:
    load = key.removesuffix("/zip")
    return any(record.key == load and record.zip is not None for record in document.loads)


def _events(
    ss: Any, document: CaseDocument, keys: Mapping[tuple[str, str], str], notes: list[str]
) -> tuple[list[dict[str, Any]], dict[str, Handle]]:
    """The events of the document, and the handle of the device each came from."""
    return _numbered_events(events_of(event_devices_of(ss), document, keys, notes))


def _numbered_events(
    happening: Sequence[tuple[EventDevice, dict[str, Any]]],
) -> tuple[list[dict[str, Any]], dict[str, Handle]]:
    events: list[dict[str, Any]] = []
    handles: dict[str, Handle] = {}
    for number, (device, told) in enumerate(happening, 1):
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
