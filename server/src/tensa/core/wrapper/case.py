"""Loading, reloading, rebuilding, creating and saving the case."""

from __future__ import annotations

import contextlib
import logging
import os
import tempfile
import zipfile
from collections import deque
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Literal, cast

from tensa.core.case_events import CaseEvent, events_in_case
from tensa.core.codegen_cache import wait_for_background_warm
from tensa.core.disturbance import DisturbanceSpec
from tensa.core.dyr_writer import write_dyr
from tensa.core.edit_log import Op, step_of
from tensa.core.errors import (
    CaseSaveError,
    ElementValidationError,
    NoCaseLoadedError,
    SystemAlreadyLoadedError,
)
from tensa.core.unit_data import write_units
from tensa.core.wrapper.base import FileStamp, _sanitize_message
from tensa.core.wrapper.disturbances import DisturbanceMixin
from tensa.core.wrapper.results import TopologySnapshot
from tensa.core.wrapper.topology import TopologyMixin
from tensa.engines.angle_limits import write_angle_limits
from tensa.engines.case_doc import CaseDocument

if TYPE_CHECKING:
    from andes.system import System

    from tensa.core.wrapper import Wrapper
    from tensa.engines.language.held import Handle, HeldCase

#: The system a session starts from when it opens no file.
EMPTY_CASE = CaseDocument(name="untitled", base_mva=100.0, freq_hz=60.0)


def _without_vn(held: HeldCase) -> frozenset[int | str]:
    """The buses the case gives no rated voltage, for which ANDES fills in its own."""
    return frozenset(
        held.handles[bus.key][1] for bus in held.document.buses if bus.vn_kv is None
    )


class CaseMixin(TopologyMixin, DisturbanceMixin):
    """Everything that replaces or writes the System: load, reload, rebuild, adopt
    a rebuilt System, create a blank one, save the case."""

    def load_case(
        self, path: str | Path, addfiles: list[str | Path] | None = None
    ) -> TopologySnapshot:
        """Load an ANDES case file with ``setup=False`` so disturbances can be
        added before commit. Resets all wrapper state.

        Raises ``CaseLoadError`` on any failure (file not found, parse error,
        format detection failure). The wrapper survives the failure — a
        subsequent ``load_case`` call with a valid path works.
        """
        case_path = Path(path)
        resolved_addfiles: list[Path] | None = (
            [Path(a) for a in addfiles] if addfiles else None
        )
        # A reload calls this with the paths the session already holds. While the files are
        # as they were read, the case they gave is at hand, and so are the keys: they do not
        # change within a session. Files that changed are read again, with fresh keys, since
        # those read from the old content would be given to the new one's elements.
        stamp = tuple(self._file_stamp(file) for file in (case_path, *(resolved_addfiles or [])))
        if self._base is not None and self._read_from == stamp:
            from tensa.engines.language.held import follow_keys

            base = self._base
            ss = self._system_of(base, case_path.parent)
            follow_keys(self._key_book, base)
        else:
            from tensa.engines.open_file import read_case_file

            read = read_case_file(case_path, resolved_addfiles)
            base = read.held
            ss = self._system_of(base, case_path.parent, notify=True)
            self._identity = read.identity
            self._key_book = read.book
            self._key_notes_logged = 0
            self._read_from = stamp
        self._case_path = case_path
        self._addfiles = resolved_addfiles
        self._start_from(ss, base)
        # Every note of the keys is said once, here where the case is read.
        self.keys()
        return self._topology_snapshot_locked()

    def load_document(
        self,
        document: CaseDocument,
        handles: Mapping[str, Handle] | None = None,
        folder: Path | None = None,
    ) -> TopologySnapshot:
        """Open a case that is a document already. ``folder`` has the data files it names."""
        from tensa.engines.language.held import book_of, open_case

        base = open_case(document, handles)
        ss = self._system_of(base, folder, notify=True)
        self._identity = None
        self._key_book = book_of(base)
        self._key_notes_logged = 0
        self._read_from = None
        self._case_path = None
        self._addfiles = None
        self._start_from(ss, base)
        return self._topology_snapshot_locked()

    def _start_from(self, ss: System, base: HeldCase) -> None:
        """Make ``base``, and ``ss`` which was built from it, the open case with no edits.

        What was made on the System before is gone with it: the edits, the disturbances (a
        caller that keeps them over a reload reads ``list_disturbances()`` before it and calls
        ``replay_disturbances()`` after) and the measurements of a state estimation, which go
        by the devices of that System.
        """
        self._ss = ss
        self._base = base
        self._held = base
        self._held_before.clear()
        self._buses_without_vn = _without_vn(base)
        self._case_events = events_in_case(ss)
        self._setup_failed = False
        self._edit_log = []
        self._redo_log = []
        self._disturbance_log = []
        self._client_events = []
        self._restored_events = []
        self._se_measurements = None

    @staticmethod
    def _file_stamp(path: Path) -> FileStamp:
        """What tells one content of a file from another: its path, its modification time in
        nanoseconds and its size. A file that cannot be read for them (it is about to fail
        the load anyway) stamps as -1, -1."""
        try:
            stat = path.stat()
        except OSError:
            return (path, -1, -1)
        return (path, stat.st_mtime_ns, stat.st_size)

    def _system_of(
        self, held: HeldCase, folder: Path | None = None, *, notify: bool = False
    ) -> System:
        """A new System, before ``setup()``, with what ANDES has a model for in ``held``.

        ``folder`` is where the data files the case names are: that of the case file, or the
        workspace. Touches nothing on the wrapper, so a caller can build a System and decide
        afterwards whether to keep it.
        """
        from tensa.engines.andes.build import build_system

        # Building the System is what makes ANDES generate code it lacks, so wait for
        # the server's background generation instead of running a second one.
        wait_for_background_warm()
        if folder is None:
            folder = self._case_path.parent if self._case_path is not None else self._workspace
        built = build_system(held.document, held.handles, None if folder is None else str(folder))
        if notify:
            log = logging.getLogger("tensa.notice")
            for text in built.left_out:
                log.warning("not in the runs of ANDES: %s", text)
        return built.system

    def reload_case(self) -> TopologySnapshot:
        """The current case again, in its state before ``setup()``.

        A case file's reload is the file again: the edits made since it was loaded
        (``self._edit_log``) are gone with the System they were made on. A session that was
        started blank has no file, so its reload is what was built in it.

        Either way the committed disturbances are gone: the new System has none, so the log
        of them is emptied with it.
        """
        if self._case_path is not None:
            return self.load_case(
                self._case_path,
                addfiles=[str(a) for a in self._addfiles] if self._addfiles else None,
            )
        if self._base is None or self._held is None:
            raise NoCaseLoadedError(
                "no case has been loaded; call load_case() or create_blank() first"
            )
        self._adopt_system(
            self._system_of(self._held),
            held=self._held,
            edit_log=self._edit_log,
            redo_log=[],
            disturbances=[],
            restored_events=[],
        )
        return self._topology_snapshot_locked()

    def _held_after(self, ops: Sequence[Op]) -> HeldCase:
        """The case with ``ops`` made on it: the session's own log, that log and one more, or
        a part of it.

        Raises ``ElementValidationError`` naming the entry that could not be made.
        """
        from tensa.engines.language.held import apply_op

        if self._base is None or self._held is None:
            raise NoCaseLoadedError("no case has been loaded")
        ops = list(ops)
        shared = 0
        for ours, theirs in zip(self._edit_log, ops, strict=False):
            if ours is not theirs:
                break
            shared += 1
        back = len(self._edit_log) - shared
        if back == 0:
            held = self._held
        elif back <= len(self._held_before):
            held = self._held_before[-back]
        else:
            held, shared = self._base, 0
        for op in ops[shared:]:
            try:
                held = apply_op(held, op)
            except Exception as exc:  # noqa: BLE001
                step = step_of(op)
                raise ElementValidationError(
                    f"could not replay the {step.op} of {step.model} "
                    f"{step.idx!r}: {_sanitize_message(str(exc))}"
                ) from exc
        return held

    def _build_system(self, ops: Sequence[Op]) -> System:
        """A new System, before ``setup()``, of the case with ``ops`` made on it.

        Touches nothing on the wrapper. A caller builds the System it wants
        and swaps it in with ``_adopt_system`` once that worked, so a failure
        here leaves the session as it was.
        """
        return self._system_of(self._held_after(ops))

    def _follow(self, op: Op) -> None:
        """Make on the case the edit the System has just taken, and note it in the log.

        Where the case cannot take it the System is put back as it was, and the error raised.
        """
        try:
            held = self._held_after([*self._edit_log, op])
        except Exception:
            self._rebuild()
            raise
        self._held_before.append(self.held)
        self._held = held
        self._edit_log.append(op)
        self._redo_log = []

    def _rebuild(self) -> None:
        """Put a new System in the place of the session's, from the case as it is."""
        self._adopt_system(
            self._system_of(self.held),
            held=self.held,
            edit_log=self._edit_log,
            redo_log=self._redo_log,
            disturbances=self._disturbance_log,
            restored_events=self._restored_events,
        )

    def _adopt_system(
        self,
        ss: System,
        *,
        held: HeldCase,
        edit_log: Sequence[Op],
        redo_log: Sequence[Op],
        disturbances: Sequence[DisturbanceSpec],
        restored_events: Sequence[CaseEvent],
    ) -> None:
        """Make ``ss``, which was built from ``held``, the session's System.

        ``disturbances`` are the pending ones the session keeps: each is added
        to ``ss`` again, since a System that was built afresh has none. If
        ANDES refuses one, the session is put back as it was and the error
        raised.
        """
        from tensa.engines.language.held import follow_keys

        names = (
            "_ss",
            "_setup_failed",
            "_held",
            "_held_before",
            "_buses_without_vn",
            "_edit_log",
            "_redo_log",
            "_case_events",
            "_disturbance_log",
            "_client_events",
            "_restored_events",
            "_se_measurements",
        )
        before = {name: getattr(self, name) for name in names}
        back = len(self._edit_log) - len(edit_log)
        states = list(self._held_before)
        if back > 0:
            states = states[:-back]
        elif back < 0:
            states.append(self.held)
        self._ss = ss
        self._setup_failed = False
        self._held = held
        self._held_before = deque(states, maxlen=self._held_before.maxlen)
        self._buses_without_vn = _without_vn(held)
        self._edit_log = list(edit_log)
        self._redo_log = list(redo_log)
        # Read before a pending disturbance is added back: what ``ss`` holds
        # now is what the case file defines, less what a delete removed.
        self._case_events = events_in_case(ss)
        self._disturbance_log = []
        self._client_events = []
        self._restored_events = list(restored_events)
        self._se_measurements = None
        try:
            for spec in disturbances:
                self.add_disturbance(spec)
        except Exception:
            for name, value in before.items():
                setattr(self, name, value)
            raise
        follow_keys(self._key_book, held)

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
          ``.dyr`` (``tensa.core.dyr_writer.write_dyr``) when the System
          has a dynamic device the writer writes. The path of that file
          and what the writer left out are logged on ``tensa.notice``,
          which the reply's messages carry.
        - ``m``: MATPOWER v2, via the substrate's writer
          (``tensa.core.matpower_writer.write_matpower``) around ANDES's
          ``system2mpc``. It covers the power-flow data (Bus, PQ, Shunt,
          PV and Slack, Line). A ``.m`` holds no dynamic data, so
          machines, exciters and a ZIP load are not in it: save as
          ``xlsx`` or ``json`` to keep them. Slack generators precede PV
          generators in the ``gen`` section. When a bus idx is not a
          positive integer (text, say) the buses are numbered
          ``uid + 1``, so such a case comes back with integer bus
          numbers. Bus area and zone are written as zero because
          ``system2mpc`` does not export them, and the loads and shunts
          of a bus are added up into one. What the file leaves out of
          this System is logged on ``tensa.notice`` once it is saved, so
          it shows in the session's Messages log.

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
        ss = self._require_loaded()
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
        if format in ("xlsx", "json"):
            from tensa.engines.andes.build import build_system

            left_out = build_system(self.held.document, self.held.handles).left_out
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
            and (self._disturbance_log or self._restored_events)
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
        notes: list[str] = [f"ANDES's formats have no place for {text}" for text in left_out]
        dyr_path: Path | None = None
        dyr_notes: list[str] = []
        dyr_skipped: list[str] = []
        try:
            # ANDES's writers call ``confirm_overwrite`` → ``input()`` when the
            # file exists; the temp always exists (mkstemp created it), so force
            # ``overwrite=True`` to avoid the TTY-less worker raising EOFError.
            if format == "tensa":
                from tensa.engines.analyses import workbook_readiness
                from tensa.engines.andes.case_doc import build_case_document
                from tensa.engines.language.saved import save_workbook

                readiness = workbook_readiness(build_case_document(cast("Wrapper", self)))
                save_workbook(self.held, tmp_path, readiness=readiness)
            elif format == "xlsx":
                from andes.io import xlsx

                xlsx.write(ss, str(tmp_path), overwrite=True)
            elif format == "json":
                from andes.io import json as andes_json

                andes_json.write(ss, str(tmp_path), overwrite=True)
            elif format == "raw":
                from tensa.engines.andes.case_doc import build_case_document
                from tensa.engines.andes.exchange import at_operating_point, names_for_dyr
                from tensa.engines.doc_raw import RAW_HOLDS_NO, write_raw_document

                wrapper = cast("Wrapper", self)
                document = at_operating_point(wrapper, build_case_document(wrapper))
                notes = write_raw_document(document, tmp_path)
                # The dynamics beside the network, same stem, when the
                # System has a dynamic device the writer writes. Written
                # and validated the way the .raw is: a temporary file,
                # then moved into place, nothing exposed on failure.
                dyr_tmp = tmp_path.with_suffix(".dyr")
                dyr_report = write_dyr(ss, str(dyr_tmp), **names_for_dyr(wrapper, document))
                dyr_skipped = [
                    f"{s.model} {s.idx} has no PSS/E reader entry and was not written"
                    for s in dyr_report.skipped
                ]
                dyr_notes = list(dyr_report.notes)
                if dyr_report.records:
                    notes = [n for n in notes if n != RAW_HOLDS_NO["dynamics"]]
                if dyr_report.records:
                    if not dyr_tmp.exists() or dyr_tmp.stat().st_size == 0:
                        raise CaseSaveError(
                            "the dyr writer produced an empty file for a "
                            "system with dynamic models"
                        )
                    dyr_path = target.with_suffix(".dyr")
                else:
                    with contextlib.suppress(OSError):
                        dyr_tmp.unlink()
            else:  # m
                from tensa.core.matpower_writer import write_matpower

                units = self.units()
                notes = write_matpower(
                    ss,
                    str(tmp_path),
                    lambda model, idx: units.get((model, str(idx))),
                    self.angle_limits(),
                )

            if format in ("xlsx", "json"):
                write_units(tmp_path, self.units())
                write_angle_limits(tmp_path, self.angle_limits())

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
            raise CaseSaveError(_sanitize_message(str(exc))) from exc
        notice = logging.getLogger("tensa.notice")
        self.save_notes = [*notes, *dyr_skipped, *dyr_notes]
        if dyr_path is not None:
            notice.warning(
                "%s: the dynamic models were written beside it as %s",
                target.name,
                dyr_path.name,
            )
        for note in self.save_notes:
            notice.warning("%s: %s", target.name, note)
        if overwrites_open_case:
            self._base = self._held
            self._held_before.clear()
            self._read_from = tuple(
                self._file_stamp(file) for file in (target, *(self._addfiles or []))
            )
            self._edit_log = []
            self._redo_log = []
        return target

    def _is_open_case_file(self, target: Path) -> bool:
        """Whether ``target`` is the file the loaded case was read from."""
        if self._case_path is None:
            return False
        try:
            return os.path.samefile(target, self._case_path)
        except OSError:  # one of the two does not exist
            return False

    def create_blank(self, *, replace: bool = False) -> TopologySnapshot:
        """Create a brand-new empty ``andes.System()`` for this session.

        409s if a System is already loaded, unless ``replace`` says to put the new one in
        its place, which is what a load of another case does. Everything that belongs to
        the System before goes with it, so the new one starts from zero.
        """
        if self._ss is not None and not replace:
            raise SystemAlreadyLoadedError(
                "a System is already loaded; send replace to put an empty one in its "
                "place, or open a fresh session"
            )

        from tensa.engines.keys import KeyBook
        from tensa.engines.language.held import HeldCase

        base = HeldCase(EMPTY_CASE)
        self._case_path = None
        self._addfiles = None
        # A blank system has no file, so no identity, and a fresh book.
        self._identity = None
        self._key_book = KeyBook()
        self._key_notes_logged = 0
        self._read_from = None
        self._start_from(self._system_of(base), base)
        return self._topology_snapshot_locked()
