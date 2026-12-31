"""Writing the open case to a file.

A file holds the case, not a system of an engine: TENSA's own workbook and the files of PSS/E and
MATPOWER are written from the document. ANDES's two formats are written from a System of ANDES
that is built of the case for it.
"""

from __future__ import annotations

import contextlib
import logging
import math
import os
import tempfile
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from tensa.core.case_disturbances import CaseDisturbances
from tensa.core.case_edits import FileStamp, file_stamp
from tensa.core.errors import CaseSaveError, ElementValidationError
from tensa.core.unit_data import UnitKey, unit_fact, write_units
from tensa.engines.angle_limits import AngleLimit, angle_limits, write_angle_limits
from tensa.engines.case_doc import CaseDocument

if TYPE_CHECKING:
    from tensa.engines.case_facts import GeneratorOpFact
    from tensa.engines.language.held import HeldCase


@dataclass(frozen=True)
class Solution:
    """The power flow of a case, by key, whichever engine found it.

    ``volts`` has the voltage of each bus and its angle in degrees, ``output`` the power of each
    generator in MW and MVAr, and ``blocks`` what each switched shunt draws with the blocks that
    are in. ``engine`` is the one that found it.
    """

    volts: dict[str, tuple[float, float]]
    output: dict[str, tuple[float, float]] = field(default_factory=dict)
    blocks: dict[str, tuple[float, float]] = field(default_factory=dict)
    engine: str = "andes"


class CaseFiles(CaseDisturbances):
    """The open case of a session with the file it came from, and how it is written to one."""

    #: The folder the session works in.
    _workspace: Path | None
    #: The file the open case was read from, and the dynamic files it was opened with.
    _case_path: Path | None
    _addfiles: list[Path] | None
    #: The stamps of those files when they were read; ``None`` when they are to be read again.
    _read_from: tuple[FileStamp, ...] | None
    #: What the file of the last ``save_case`` does not hold of the case, for the answer to the save.
    save_notes: list[str]
    #: Whether the file last written says otherwise than the case when TENSA reads it back.
    file_differs: bool

    #: The last power flow that converged, with the case it is of.
    _solved_case: tuple[HeldCase, Solution] | None = None

    def keep_solution(self, found: Solution) -> None:
        """Keep the power flow an engine found of the case as it stands."""
        self._solved_case = (self.held, found)

    def solution(self) -> Solution | None:
        """The last power flow, where it is of the case as it stands."""
        if self._solved_case is None or self._solved_case[0] is not self._held:
            return None
        return self._solved_case[1]

    def case_document(self) -> CaseDocument:
        """The open case as every engine is told it, which is the case alone: nothing a run found
        is in it, so an answer does not depend on what ran before."""
        from tensa.engines.language.plain import plain_document

        return plain_document(self.held.document)

    def _rename(self, held: HeldCase) -> None:
        """Have the open case be ``held``, the same system under another name, which takes
        nothing from what has run on it."""
        if self._solved_case is not None and self._solved_case[0] is self._held:
            self._solved_case = (held, self._solved_case[1])
        self._held = held

    def _with_what_waits(self) -> HeldCase:
        """The case with the disturbances of its next run as events of its own, which is what a
        file that has a place for events is written from."""
        from tensa.engines.language.held import open_case

        held = self.held
        if not self._pending:
            return held
        silent = [event for event in held.document.events if event not in self._own_events()]
        events = [*self.happening()[0], *silent]
        return open_case(held.document.model_copy(update={"events": events}), held.handles)

    def _blocks_as_solved(self, solved: CaseDocument) -> list[str]:
        """The switched shunts a file of the solved state has at another position than the case."""
        given = {shunt.key: (shunt.g_mw, shunt.b_mvar) for shunt in self.case_document().shunts}
        moved = [s.key for s in solved.shunts if given.get(s.key) != (s.g_mw, s.b_mvar)]
        if not moved:
            return []
        return [f"{', '.join(moved)}: saved with the blocks the last power flow switched in"]

    def _as_solved(self) -> CaseDocument:
        """That, with what the power flow found when one has converged: the voltages, the outputs
        and the blocks of the switched shunts that are in."""
        from tensa.engines.language.plain import plain_document

        found = self.solution()
        if found is None:
            return self.case_document()
        document = plain_document(self.held.document, blocks=found.blocks)

        def at(record: Any, values: Mapping[str, tuple[float, float]], *names: str) -> Any:
            solved = values.get(record.key)
            if solved is None or not record.in_service or not all(map(math.isfinite, solved)):
                return record
            return record.model_copy(update=dict(zip(names, solved, strict=True)))

        return document.model_copy(
            update={
                "buses": [at(bus, found.volts, "v_pu", "angle_deg") for bus in document.buses],
                "generators": [
                    at(unit, found.output, "p_mw", "q_mvar") for unit in document.generators
                ],
            }
        )

    def units(self) -> dict[UnitKey, GeneratorOpFact]:
        """What each static generator costs and how it may move, by its model and its idx as
        text."""
        if self._held is None:
            return {}
        handles = self._held.handles
        return {
            (handles[unit.key][0], str(handles[unit.key][1])): fact
            for unit in self._held.document.generators
            if (fact := unit_fact(unit)) is not None
        }

    def angle_limits(self) -> dict[str, AngleLimit]:
        """The limits of the angle across a branch, by the idx of the ``Line`` as text."""
        if self._held is None:
            return {}
        return {
            str(self._held.handles[key][1]): limit
            for key, limit in angle_limits(self._held.document).items()
            if limit != (None, None)
        }

    def save_case(
        self, format: Literal["tensa", "xlsx", "json", "raw", "m"], filename: str
    ) -> Path:
        """Write the open case to a workspace file.

        Five formats:

        - ``tensa``: TENSA's own workbook (``tensa.engines.language.saved``), an
          ``.xlsx`` with everything the case document holds, whether an engine has a
          use for it or not. The one format nothing is left out of.
        - ``xlsx`` — ANDES native, via ``andes.io.xlsx.write``.
        - ``json`` — ANDES JSON, via ``andes.io.json.write``.
        - ``raw``: PSS/E v33, written from the case document
          (``tensa.engines.doc_raw``), which is also what the other
          engines read, with the voltages and outputs of the power flow
          when one has converged. A ``.raw`` holds no dynamic data, so the dynamic
          models of the case are written beside it, same stem, as a
          ``.dyr`` (``tensa.engines.language.psse.write_records``) when the
          case has a dynamic element PSS/E has a record for. The path of that file
          and what the writer left out are logged on ``tensa.notice``,
          which the reply's messages carry.
        - ``m``: MATPOWER v2, written from the case document as well
          (``tensa.engines.doc_matpower``), with the same power flow in it. It
          holds the network and the costs. What it leaves out of the case is
          logged on ``tensa.notice`` once it is saved.

        Writing over the file the case was loaded from makes that file the new
        base of the session: it now holds the edits made since the load, so
        ``_edit_log`` and ``_redo_log`` are emptied (an undo or a delete would
        otherwise reload the file and apply those edits a second time). That
        write keeps the kind of file it was (``xlsx`` over a TENSA workbook writes
        a TENSA workbook). It is refused for a file of another program that TENSA does
        not write in place, and for an ANDES file when ANDES has no model for a
        part of the case. It is refused for a ``.raw`` and a ``.m`` file, which number their
        elements by their order: after a delete the file would hold other
        numbers than the System, and the next rebuild from it would act on
        other elements. It is refused as well
        while the System holds disturbances a client committed or a restore
        replayed, because they would become part of the case file.

        Returns the absolute path of the written file. Caller (the route
        handler) is responsible for canonicalizing ``filename`` against
        the workspace and rejecting traversal.
        """
        held = self.held
        target = Path(filename)
        if format not in ("tensa", "xlsx", "json", "raw", "m"):  # pragma: no cover — Literal
            raise ElementValidationError(
                f"unsupported save format {format!r}; supported: tensa, xlsx, json, raw, m"
            )
        overwrites_open_case = self._is_open_case_file(target)
        if overwrites_open_case and format in ("xlsx", "json"):
            from tensa.engines.open_file import program_of

            program = program_of(target)
            if program == "TENSA" and format == "xlsx":
                format = "tensa"
            elif program != "ANDES":
                raise CaseSaveError(
                    f"{target.name} is a file of {program}, and TENSA would write one of ANDES "
                    "in its place. Save the system under a new name"
                )
        left_out: list[str] = []
        ss: Any = None
        if format in ("xlsx", "json"):
            from tensa.engines.andes.build import build_system

            # The disturbances of the session go into a new file, where they are the case's own.
            whole = self._with_what_waits()
            built = build_system(whole.document, whole.handles)
            ss = built.system
            left_out = [*built.left_out, *built.notes]
            if left_out and overwrites_open_case:
                raise CaseSaveError(
                    f"a file of ANDES cannot hold all of the case ({'; '.join(left_out[:3])}"
                    f"{'; and more' if len(left_out) > 3 else ''}). Save it as a TENSA workbook"
                )
        # A TENSA workbook and a file of another program hold the case. ANDES's own
        # formats are written from the System, with the disturbances it holds.
        if (
            format in ("xlsx", "json")
            and overwrites_open_case
            and self._pending
        ):
            raise CaseSaveError(
                "the system holds disturbances for a run, and saving over "
                f"{target.name} would make them part of that case. Save it under "
                "a new name, or reload the case first"
            )

        if overwrites_open_case and format in ("raw", "m"):
            raise CaseSaveError(
                f"{target.name} is the open case, and a .{format} file cannot hold all of "
                "it: its elements are numbered afresh when it is read. Save the system "
                "under a new name, or as .xlsx"
            )

        # ATOMIC WRITE. The ANDES xlsx/json writers are NOT atomic: they create
        # the target at 0 bytes and only flush content at close(), so any failure
        # between open and close (ANDES choking on a from-scratch System, a worker
        # kill, etc.) leaves a 0-byte file that masquerades as a real case and
        # fails to load with "File is not a zip file". Write to a temp file in the
        # SAME directory (so os.replace is atomic on one filesystem), validate it
        # is non-empty + a valid container, then atomically rename onto target.
        # On any failure the temp is removed and a CaseSaveError (422) is raised;
        # an existing valid file at ``target`` is never clobbered by a failed write.
        # The temp file keeps the real ``.{format}`` extension (the ANDES/pandas
        # xlsx writer validates the extension and rejects e.g. ``.tmp``) but a
        # leading ``.`` so it is a hidden dotfile — ``list_workspace_files``
        # excludes names starting with ``.``, so the in-flight temp never shows
        # up in the case picker even during the sub-millisecond write window.
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{target.stem}.save-",
            suffix=".xlsx" if format == "tensa" else f".{format}",
            dir=str(target.parent),
        )
        os.close(fd)
        tmp_path = Path(tmp_name)
        # What the written file does not hold of the case, said once it is in place.
        notes: list[str] = [f"not in the file as it is in the case: {text}" for text in left_out]
        dyr_path: Path | None = None
        dyr_notes: list[str] = []
        beside: list[str] = []
        try:
            # ANDES's writers call ``confirm_overwrite`` → ``input()`` when the
            # file exists; the temp always exists (mkstemp created it), so force
            # ``overwrite=True`` to avoid the TTY-less worker raising EOFError.
            if format == "tensa":
                from tensa.engines.analyses import workbook_readiness
                from tensa.engines.language.saved import save_workbook

                readiness = workbook_readiness(self.case_document())
                save_workbook(self._with_what_waits(), tmp_path, readiness=readiness)
            elif format in ("xlsx", "json"):
                from tensa.engines.andes.files import write_andes_file

                notes += write_andes_file(ss, tmp_path, held.document, held.handles)
            elif format == "raw":
                from tensa.engines.doc_raw import RAW_HOLDS_NO, write_raw_document
                from tensa.engines.language.psse import write_records

                document = self._as_solved()
                notes = [*write_raw_document(document, tmp_path), *self._blocks_as_solved(document)]
                # The dynamics beside the network, same stem, when the
                # System has a dynamic device the writer writes. Written
                # and validated the way the .raw is: a temporary file,
                # then moved into place, nothing exposed on failure.
                dyr_tmp = tmp_path.with_suffix(".dyr")
                records = write_records(document)
                dyr_notes = records.said()
                if records.written:
                    notes = [n for n in notes if n != RAW_HOLDS_NO["dynamics"]]
                    dyr_tmp.write_text(records.text, encoding="utf-8")
                    dyr_path = target.with_suffix(".dyr")
            else:  # m
                from tensa.engines.doc_matpower import write_matpower_document

                document = self._as_solved()
                notes = write_matpower_document(document, tmp_path, name=target.stem)
                notes += self._blocks_as_solved(document)

            if format in ("xlsx", "json"):
                write_units(tmp_path, self.units())
                write_angle_limits(tmp_path, self.angle_limits())
                from tensa.engines.andes.files import write_the_rest

                beside, lost = write_the_rest(tmp_path, self.held.document, notes)
                notes += lost

            # Validate the artifact BEFORE exposing it. A 0-byte or truncated
            # write must never become a "saved case".
            if not tmp_path.exists() or tmp_path.stat().st_size == 0:
                raise CaseSaveError(
                    f"the {format} writer produced an empty file "
                    "(the System may be incomplete — add buses/lines/generators "
                    "and ensure power flow can solve before saving)"
                )
            if format in ("tensa", "xlsx") and not zipfile.is_zipfile(str(tmp_path)):
                raise CaseSaveError(
                    "the xlsx writer produced a corrupt (non-zip) file"
                )
            if format == "m":
                # A MATPOWER file is a MATLAB function; ``m2mpc`` skips that
                # line when reading back. A file whose first non-blank line is
                # not one is not a valid ``.m``.
                first_line = next(
                    (
                        line.strip()
                        for line in tmp_path.read_text(
                            encoding="utf-8"
                        ).splitlines()
                        if line.strip()
                    ),
                    "",
                )
                if not first_line.startswith("function"):
                    raise CaseSaveError(
                        "the m writer produced a file that is not a MATLAB "
                        "function (the first line does not start with "
                        "'function')"
                    )

            os.replace(str(tmp_path), str(target))
            if dyr_path is not None:
                os.replace(str(tmp_path.with_suffix(".dyr")), str(dyr_path))
        except CaseSaveError:
            with contextlib.suppress(OSError):
                tmp_path.unlink()
            with contextlib.suppress(OSError):
                tmp_path.with_suffix(".dyr").unlink()
            raise
        except Exception as exc:  # noqa: BLE001 — wrap so no raw writer error leaks
            with contextlib.suppress(OSError):
                tmp_path.unlink()
            with contextlib.suppress(OSError):
                tmp_path.with_suffix(".dyr").unlink()
            from tensa.core.wrapper.base import _sanitize_message

            raise CaseSaveError(_sanitize_message(str(exc))) from exc
        notice = logging.getLogger("tensa.notice")
        self.save_notes = [*notes, *dyr_notes, *beside]
        self.file_differs = bool(notes or dyr_notes)
        if dyr_path is not None:
            notice.warning(
                "%s: the dynamic models were written beside it as %s",
                target.name,
                dyr_path.name,
            )
        for note in self.save_notes:
            notice.warning("%s: %s", target.name, note)
        if overwrites_open_case:
            self._open(self._held)
            self._note_the_file(target)
        return target

    def _note_the_file(self, target: Path) -> None:
        """Keep what the file of the open case is, as it was just written. One that has the
        disturbances of the next run as events of its own holds more than the case here does, so
        a reload reads it."""
        files = (target, *(self._addfiles or []))
        self._read_from = None if self._pending else tuple(file_stamp(file) for file in files)

    def _is_open_case_file(self, target: Path) -> bool:
        """Whether ``target`` is the file the loaded case was read from."""
        if self._case_path is None:
            return False
        try:
            return os.path.samefile(target, self._case_path)
        except OSError:  # one of the two does not exist
            return False
