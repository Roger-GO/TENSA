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

from tensa.core.wrapper.case import EMPTY_CASE

if TYPE_CHECKING:
    from tensa.core.wrapper import Wrapper
    from tensa.engines.language.held import HeldCase


@contextmanager
def named_after(wrapper: Wrapper, filename: str) -> Iterator[None]:
    """Give the open system the name of the file if it has none of its own yet. A save that
    fails leaves it as it was."""
    held, base, before = wrapper._held, wrapper._base, wrapper._held_before
    if held is None or held.document.name != EMPTY_CASE.name:
        yield
        return

    def named(case: HeldCase) -> HeldCase:
        if case.document.name != EMPTY_CASE.name:
            return case
        document = case.document.model_copy(update={"name": Path(filename).stem})
        return type(case)(document, case.handles)

    wrapper._held = named(held)
    wrapper._base = None if base is None else named(base)
    # An edit that is taken back does not take the name with it.
    wrapper._held_before = deque((named(case) for case in before), maxlen=before.maxlen)
    try:
        yield
    except BaseException:
        wrapper._held, wrapper._base, wrapper._held_before = held, base, before
        raise


def open_what_was_saved(wrapper: Wrapper, file: Path, form: str) -> bool:
    """Make ``file``, just written in the format ``form``, the open case if the session has
    none. Answers whether it is."""
    if wrapper._case_path is not None or wrapper._held is None:
        return False
    if form not in ("tensa", "xlsx", "json"):
        return False
    # ANDES's own files are written from the System, with the disturbances it holds.
    if form != "tensa" and (
        wrapper.save_notes or wrapper._disturbance_log or wrapper._restored_events
    ):
        return False
    wrapper._case_path = file
    wrapper._addfiles = None
    wrapper._base = wrapper._held
    wrapper._held_before.clear()
    wrapper._read_from = (wrapper._file_stamp(file),)
    wrapper._edit_log = []
    wrapper._redo_log = []
    return True


__all__ = ["named_after", "open_what_was_saved"]
