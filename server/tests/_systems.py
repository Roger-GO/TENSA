"""Comparing two Systems of ANDES, for the tests that hold one to the case document."""

from __future__ import annotations

import math
from collections.abc import Iterator
from pathlib import Path
from typing import Any

#: What an engine wrote about a case, which is not the case.
_NOT_THE_CASE = ("Summary", "Output")
#: From here a limit is none at all.
_NO_LIMIT = 999.0


def case_files(largest: int = 1_500_000) -> list[Path]:
    """The case files TENSA and ANDES ship, by name, up to a size in bytes."""
    import andes

    import tensa

    roots = (
        Path(tensa.__file__).parent / "examples" / "cases",
        Path(andes.__file__).parent / "cases",
    )
    found = [
        file
        for root in roots
        for pattern in ("*.xlsx", "*.raw", "*.m", "*.json")
        for file in root.rglob(pattern)
        if file.stat().st_size <= largest
    ]
    return sorted(found, key=lambda file: (file.name, str(file)))


def dynamics_of(file: Path) -> list[Path]:
    """The dynamic data file that goes with a ``.raw``."""
    return sorted(file.parent.glob(f"{file.stem}*.dyr"))[:1] if file.suffix == ".raw" else []


def _plain(value: Any) -> Any:
    value = value.tolist() if hasattr(value, "tolist") else value
    return None if isinstance(value, float) and math.isnan(value) else value


def _same(left: Any, right: Any) -> bool:
    if left == right:
        return True
    if not isinstance(left, int | float) or not isinstance(right, int | float):
        return False
    both_open = min(abs(left), abs(right)) >= _NO_LIMIT and left * right > 0
    return both_open or math.isclose(left, right, rel_tol=1e-9, abs_tol=1e-11)


def differences(want: Any, got: Any) -> Iterator[str]:
    """What ``got`` has otherwise than ``want``: a device more or fewer, a param of one.

    The name of a device is left out, since ANDES gives one to a device that has none, and so
    are the params a device takes from another one when the System is set up.
    """
    from andes.core.param import ExtParam

    for name, model in want.models.items():
        other = got.models[name]
        if name in _NOT_THE_CASE:
            continue
        if other.n != model.n:
            yield f"{name}: {model.n} devices, not {other.n}"
            continue
        at = {str(idx): position for position, idx in enumerate(other.idx.v)}
        for position, idx in enumerate(model.idx.v):
            if str(idx) not in at:
                yield f"{name} {idx} is missing"
                continue
            for own, param in model.params.items():
                if own == "name" or isinstance(param, ExtParam):
                    continue
                left = _plain(param.v[position])
                right = _plain(other.params[own].v[at[str(idx)]])
                if not _same(left, right):
                    yield f"{name} {idx}: {own} is {left!r}, not {right!r}"
