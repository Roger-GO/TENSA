"""The power base of the lines and shunts ANDES reads from a ``.raw`` or a ``.m`` file.

Both formats give a line in per unit of the system base (``SBASE``, ``baseMVA``). The
readers of ANDES 2.0.0 leave ``Line.Sn`` out of what they add, so it stays at the 100 MVA
the model has for a default, and ``setup()`` then converts the impedance from 100 MVA to
the system base. With a base of 2220 MVA a reactance of 0.5 pu became 11.1 pu. A file on
100 MVA is not touched by this.

The reader of ``.m`` files does the same to the shunts: on a base of 50 MVA a bus had twice
the shunt of the file. The one of ``.raw`` files gives them their base.

``put_back_line_base`` gives every such line and shunt the system base, on a System read with
``setup=False``. A transformer of a ``.raw`` file has a base of its own, which the reader
does set. One of a ``.m`` file has none.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from tensa.core.messages import NOTICE_LOGGER

logger = logging.getLogger(NOTICE_LOGGER)


def put_back_line_base(ss: Any, case_path: str | Path, *, notify: bool = True) -> int:
    """Put the lines of a ``.raw`` or ``.m`` case, and the shunts of a ``.m`` one, on its
    system base; how many lines were moved.

    With ``notify`` a correction is said on ``tensa.notice``.
    """
    suffix = Path(case_path).suffix.lower()
    if suffix not in (".raw", ".m"):
        return 0
    base = float(ss.config.mva)
    line = ss.Line
    moved = 0
    for place, transformer in enumerate(line.trans.v):
        if suffix == ".raw" and transformer:
            continue
        if float(line.Sn.v[place]) != base:
            line.Sn.v[place] = base
            moved += 1
    shunts = 0
    if suffix == ".m":
        for place, size in enumerate(ss.Shunt.Sn.v):
            if float(size) != base:
                ss.Shunt.Sn.v[place] = base
                shunts += 1
    if shunts and notify:
        logger.warning(
            "The file is on a base of %g MVA. ANDES reads its shunts as if on 100 MVA, so TENSA "
            "gave %d of them the base of the file.",
            base,
            shunts,
        )
    if moved and notify:
        logger.warning(
            "The file is on a base of %g MVA. ANDES reads its lines as if on 100 MVA, so TENSA "
            "gave %d of them the base of the file.",
            base,
            moved,
        )
    return moved


__all__ = ["put_back_line_base"]
