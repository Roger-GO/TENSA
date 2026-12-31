"""The first save of a system that was built from scratch.

Such a system has no file, so a save of it is not a copy of anything: the file that is written
becomes the open case, as in any other program. Later saves write to it, a reload goes back to
it, and the system, which had no name of its own, has that of the file.

It is so only for a file that holds all of the system and can be written again: a TENSA
workbook always, and one of ANDES (``xlsx``, ``json``) when nothing was left out of it. A
``raw`` or an ``m`` file numbers the elements afresh, so that one stays an export and the
system still has no file.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

from tensa.core.case_edits import EMPTY_CASE, file_stamp

if TYPE_CHECKING:
    from tensa.core.case_files import CaseFiles
    from tensa.engines.language.held import HeldCase


@contextmanager
def named_after(case: CaseFiles, filename: str) -> Iterator[None]:
    """Give the open system the name of the file if it has none of its own yet. A save that
    fails leaves it as it was."""
    held, base, before = case._held, case._base, case._held_before
    if held is None or held.document.name != EMPTY_CASE.name:
        yield
        return

    def named(system: HeldCase) -> HeldCase:
        if system.document.name != EMPTY_CASE.name:
            return system
        document = system.document.model_copy(update={"name": Path(filename).stem})
        return type(system)(document, system.handles)

    case._held = named(held)
    case._base = None if base is None else named(base)
    # An edit that is taken back does not take the name with it.
    case._held_before = deque((named(system) for system in before), maxlen=before.maxlen)
    try:
        yield
    except BaseException:
        case._held, case._base, case._held_before = held, base, before
        raise


def open_what_was_saved(case: CaseFiles, file: Path, form: str) -> bool:
    """Make ``file``, just written in the format ``form``, the open case if the session has
    none. Answers whether it is."""
    if case._case_path is not None or case._held is None:
        return False
    if form not in ("tensa", "xlsx", "json"):
        return False
    # ANDES's own files have the disturbances an ANDES session holds in them, and say what of
    # those of another they leave out.
    waiting = ("_disturbance_log", "_pending_disturbances", "_restored_events")
    if form != "tensa" and (case.save_notes or any(getattr(case, name, None) for name in waiting)):
        return False
    case._case_path = file
    case._addfiles = None
    case._base = case._held
    case._held_before.clear()
    case._read_from = (file_stamp(file),)
    case._edit_log = []
    case._redo_log = []
    return True


__all__ = ["named_after", "open_what_was_saved"]
