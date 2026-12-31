"""The profiles a client uploads, for the ``TimeSeries`` elements that read them."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tensa.core.errors import ElementValidationError, NoCaseLoadedError, SetupFailedError


def store_profile(workspace: Path | None, filename: str, content_bytes: bytes) -> str:
    """Write an uploaded profile to ``<workspace>/profiles/``, and answer its path.

    The file is a workbook under a name of its own, so two uploads of one name do not meet. A
    CSV becomes a workbook with one sheet named ``profile``. ``filename`` only tells which of
    the two it is. Raises ``ElementValidationError`` for a file that is neither or cannot be
    read, and ``NoCaseLoadedError`` where there is no workspace to put it in.
    """
    import csv as _csv
    import io
    import uuid

    from tensa.core.wrapper.base import _sanitize_message

    if workspace is None:
        raise NoCaseLoadedError(
            "profile upload requires a workspace; the substrate "
            "was launched without one"
        )
    ext = Path(filename).suffix.lower()
    if ext not in (".csv", ".xlsx"):
        raise ElementValidationError(
            f"unsupported profile extension {ext!r}; "
            "only .csv and .xlsx are accepted"
        )

    profiles_dir = workspace / "profiles"
    try:
        profiles_dir.mkdir(mode=0o700, exist_ok=True)
    except OSError as exc:
        raise SetupFailedError(
            f"failed to create profiles directory: "
            f"{_sanitize_message(str(exc))}"
        ) from exc
    target = profiles_dir / f"{uuid.uuid4().hex}.xlsx"

    if ext == ".xlsx":
        try:
            target.write_bytes(content_bytes)
        except OSError as exc:
            raise SetupFailedError(
                f"failed to write profile file: "
                f"{_sanitize_message(str(exc))}"
            ) from exc
    else:
        # CSV → XLSX via openpyxl. Single-sheet workbook named
        # "profile" so the ``add_timeseries(sheet=...)`` argument
        # has a stable default the UI can pre-fill.
        try:
            import openpyxl  # type: ignore[import-untyped,unused-ignore]
        except ImportError as exc:  # pragma: no cover — listed in deps
            raise SetupFailedError(
                "openpyxl is required for CSV profile transcoding "
                "but is not installed"
            ) from exc
        try:
            text = content_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ElementValidationError(
                f"profile CSV is not UTF-8 decodable: "
                f"{_sanitize_message(str(exc))}"
            ) from exc
        try:
            reader = _csv.reader(io.StringIO(text))
            rows = list(reader)
        except _csv.Error as exc:
            raise ElementValidationError(
                f"profile CSV parse failed: "
                f"{_sanitize_message(str(exc))}"
            ) from exc
        if not rows:
            raise ElementValidationError(
                "profile CSV is empty; need at least a header row"
            )
        wb = openpyxl.Workbook()
        ws = wb.active
        assert ws is not None
        ws.title = "profile"
        for row in rows:
            # Best-effort numeric coercion so xlsx cells aren't all
            # strings — pandas (which ANDES uses to read xlsx) will
            # round-trip the right dtypes when we hand it real
            # numbers.
            coerced: list[Any] = []
            for cell in row:
                try:
                    coerced.append(float(cell))
                except (TypeError, ValueError):
                    coerced.append(cell)
            ws.append(coerced)
        try:
            wb.save(str(target))
        except OSError as exc:
            raise SetupFailedError(
                f"failed to write transcoded profile xlsx: "
                f"{_sanitize_message(str(exc))}"
            ) from exc

    return str(target)
