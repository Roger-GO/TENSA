"""The sheets of its own that TENSA puts in a case file, for what ANDES has no model for.

ANDES writes and reads an ``.xlsx`` as a sheet a model, and a ``.json`` as a list of rows a
model. What it keeps nothing of (the cost of a unit in ``tensa.core.unit_data``, the angle
limits of a branch in ``tensa.engines.angle_limits``) goes in the same file under a name that
begins with :data:`PREFIX`, so a saved case holds all of the case. ANDES skips a sheet it knows
no model for, with a warning a row, which :class:`_OwnSheets` keeps out of the messages.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

PREFIX = "TENSA_"


def write_sheet(path: Path, name: str, rows: Sequence[Mapping[str, Any]]) -> None:
    """Put the rows, which all have the same columns, in a case file that ANDES wrote,
    ``.xlsx`` or ``.json``. No rows leave the file as it is."""
    if not rows:
        return
    if path.suffix.lower() == ".json":
        held = json.loads(path.read_text(encoding="utf-8"))
        held[name] = [dict(row) for row in rows]
        path.write_text(json.dumps(held, indent=2), encoding="utf-8")
        return
    from openpyxl import load_workbook

    book = load_workbook(path)
    # ANDES writes the method "=" of an Alter as a formula, and saving a book drops what its
    # formulas came to. A case file has no formula of its own.
    for cells in book:
        for cell in (cell for row in cells.iter_rows() for cell in row if cell.data_type == "f"):
            cell.data_type = "s"
    sheet = book.create_sheet(name)
    sheet.append(list(rows[0]))
    for row in rows:
        sheet.append(list(row.values()))
    book.save(path)


def read_sheet(path: Path, name: str) -> list[Mapping[str, Any]]:
    """The rows a case file TENSA saved has under ``name``; none for a file without them."""
    kind = path.suffix.lower()
    if kind == ".json":
        text = path.read_text(encoding="utf-8")
        return (json.loads(text).get(name) or []) if f'"{name}"' in text else []
    if kind != ".xlsx":
        return []
    from openpyxl import load_workbook

    book = load_workbook(path, read_only=True, data_only=True)
    try:
        if name not in book.sheetnames:
            return []
        lines = list(book[name].iter_rows(values_only=True))
    finally:
        book.close()
    names = [str(column) for column in lines[0]] if lines else []
    return [dict(zip(names, line, strict=False)) for line in lines[1:]]


class _OwnSheets(logging.Filter):
    """Takes out ANDES's warning that a sheet of TENSA's own is no model of ANDES."""

    def filter(self, record: logging.LogRecord) -> bool:
        return f"<{PREFIX}" not in record.getMessage()


logging.getLogger("andes.system.facade").addFilter(_OwnSheets())


__all__ = ["PREFIX", "read_sheet", "write_sheet"]
