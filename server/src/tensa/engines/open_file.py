"""Any case file TENSA takes, as the open case.

A file is known by what is in it, and its extension only says where to look: an ``.xlsx`` can be
TENSA's own workbook or one of ANDES, a ``.json`` a case of ANDES or a network of pandapower.
Whatever it was, what comes out is the document every engine is handed its system from.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path

from tensa.core.errors import CaseLoadError
from tensa.engines.andes.read import ReadCase, read_with_andes
from tensa.engines.case_doc import CaseDocument
from tensa.engines.language.held import HELD_MARK, book_of, from_dict, open_case
from tensa.engines.language.saved import open_workbook
from tensa.engines.language.workbook import is_tensa_workbook

VERAGRID_SUFFIXES = (".veragrid", ".gridcal")
#: How much of a ``.json`` is read to tell whose it is: each says so at its head.
_HEAD = 4096


def _pandapower(path: Path) -> CaseDocument:
    from tensa.engines.pandapower.read import read_pandapower_file

    return read_pandapower_file(path)


def _veragrid(path: Path) -> CaseDocument:
    from tensa.engines.veragrid.read import read_veragrid_file

    return read_veragrid_file(path)


def _head(path: Path) -> bytes:
    with path.open("rb") as file:
        return file.read(_HEAD)


def reader_of(path: Path) -> Callable[[Path], CaseDocument] | None:
    """What reads a file of another program than ANDES into a document, ``None`` for one that is
    TENSA's own or is read by ANDES's readers."""
    suffix = path.suffix.lower()
    if suffix in VERAGRID_SUFFIXES:
        return _veragrid
    if suffix == ".json":
        return _pandapower if b"pandapower" in _head(path) else None
    return None


def program_of(path: Path) -> str:
    """Whose format a case file is in, by name."""
    suffix = path.suffix.lower()
    if suffix in VERAGRID_SUFFIXES:
        return "VeraGrid"
    if suffix == ".raw":
        return "PSS/E"
    if suffix == ".m":
        return "MATPOWER"
    if suffix == ".xlsx":
        return "TENSA" if is_tensa_workbook(path) else "ANDES"
    head = _head(path)
    return "TENSA" if HELD_MARK.encode() in head else "pandapower" if b"pandapower" in head else "ANDES"


def read_case_file(path: Path, addfiles: Sequence[Path] | None = None) -> ReadCase:
    """The open case of ``path``, with its dynamic data files where the format takes them.

    Raises :class:`CaseLoadError` for a file that cannot be read.
    """
    if not path.exists():
        raise CaseLoadError(str(path), "file does not exist")
    try:
        if path.suffix.lower() == ".json" and HELD_MARK.encode() in _head(path):
            held = from_dict(json.loads(path.read_text(encoding="utf-8")))
            return ReadCase(held, book_of(held))
        if path.suffix.lower() == ".xlsx" and is_tensa_workbook(path):
            held = open_workbook(path)
            return ReadCase(held, book_of(held))
        read = reader_of(path)
        if read is None:
            return read_with_andes(path, addfiles)
        if addfiles:
            raise CaseLoadError(str(path), "a dynamic data file goes with a PSS/E .raw file only")
        held = open_case(read(path))
    except CaseLoadError:
        raise
    except Exception as exc:  # noqa: BLE001 - whatever a reader raises, the file is not opened
        raise CaseLoadError(str(path), str(exc)) from exc
    return ReadCase(held, book_of(held))


__all__ = ["VERAGRID_SUFFIXES", "program_of", "read_case_file", "reader_of"]
