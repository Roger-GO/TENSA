"""Loading, reloading, rebuilding, creating and saving the case."""

from __future__ import annotations

import contextlib
import logging
import os
import tempfile
import zipfile
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Literal, cast

from tensa.core.case_events import CaseEvent, events_in_case
from tensa.core.codegen_cache import wait_for_background_warm
from tensa.core.disturbance import DisturbanceSpec
from tensa.core.dyr_columns import put_back_dyr_columns
from tensa.core.dyr_writer import write_dyr
from tensa.core.edit_log import Op, apply_op, step_of
from tensa.core.errors import (
    CaseLoadError,
    CaseSaveError,
    ElementValidationError,
    NoCaseLoadedError,
    SystemAlreadyLoadedError,
)
from tensa.core.line_base import put_back_line_base
from tensa.core.rated_voltage import buses_without_rated_voltage
from tensa.core.unit_data import UnitKey, read_units, write_units
from tensa.core.wrapper.base import _sanitize_message
from tensa.core.wrapper.disturbances import DisturbanceMixin
from tensa.core.wrapper.results import TopologySnapshot
from tensa.core.wrapper.topology import TopologyMixin
from tensa.engines.angle_limits import AngleLimit, read_angle_limits, write_angle_limits

if TYPE_CHECKING:
    from andes.system import System

    from tensa.core.wrapper import Wrapper
    from tensa.engines.case_facts import GeneratorOpFact
    from tensa.engines.identity import CaseIdentity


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
        ss = self._load_system(case_path, resolved_addfiles)

        self._ss = ss
        self._case_path = case_path
        # The identity the keys are assigned from (``tensa.engines.identity``):
        # read for the formats the reader knows, and never a reason to fail the
        # load. A reload calls this with the path the session already holds and
        # keeps the identity and the book, so the keys of a session do not
        # change; another file, or this one changed on disk since, starts a
        # fresh book (identifiers read from the old content would be assigned
        # to the new one's elements).
        stamp = self._case_stamp(case_path)
        if self._keyed_case != stamp:
            self._identity = self._read_identity(case_path)
            from tensa.engines.keys import KeyBook

            self._key_book = KeyBook()
            self._key_notes_logged = 0
            self._keyed_case = stamp
        self._addfiles = resolved_addfiles
        self._buses_without_vn = buses_without_rated_voltage(ss, case_path)
        self._case_events = events_in_case(ss)
        self._setup_failed = False
        # Loading from a real case file makes that file the base again: the
        # edits recorded against the prior System are gone with it.
        self._edit_log = []
        self._redo_log = []
        self._file_units = self._read_file_units(case_path)
        self._file_angles = self._read_file_angles(case_path)
        # Disturbances added against the prior System reference are gone —
        # the new System has none. Callers that need to keep them across a
        # reload must capture them via ``list_disturbances()`` BEFORE
        # ``reload_case`` and then ``replay_disturbances()`` AFTER.
        self._disturbance_log = []
        self._client_events = []
        self._restored_events = []
        # SE measurements (Unit 13) are scoped to the previous System's
        # device idxes; load/reload invalidates them. The user must
        # call /se/measurements/generate again on the new System.
        self._se_measurements = None
        return self._topology_snapshot_locked()

    @staticmethod
    def _case_stamp(case_path: Path) -> tuple[Path, int, int]:
        """What tells one content of a case file from another: its path, its
        modification time in nanoseconds and its size. A file that cannot be
        read for them (it is about to fail the load anyway) stamps as -1, -1."""
        try:
            stat = case_path.stat()
        except OSError:
            return (case_path, -1, -1)
        return (case_path, stat.st_mtime_ns, stat.st_size)

    @staticmethod
    def _read_identity(case_path: Path) -> CaseIdentity | None:
        """The identity of ``case_path``, or ``None`` when it cannot be read.

        Only ``.raw`` and ``.m`` files have an identity reader; anything else
        (xlsx, json, dyr) keys its elements by order. A failure of the reader
        is a warning, never a failed load.
        """
        import logging

        from tensa.engines.identity import read_identity

        if case_path.suffix.lower() not in (".raw", ".m"):
            return None
        try:
            return read_identity(case_path)
        except Exception as exc:  # noqa: BLE001 - never fail a load over keys
            logging.getLogger("tensa.notice").warning(
                "keys: the identity of %s could not be read (%s); "
                "keys are assigned by order",
                case_path.name,
                exc,
            )
            return None

    def _read_file_units(self, case_path: Path) -> dict[UnitKey, GeneratorOpFact]:
        """What the file says of its generators' costs and ramps, by the element of each.

        A ``.m`` file has it in its own columns, and an ``.xlsx`` or ``.json`` that TENSA
        saved on a sheet of its own (``tensa.core.unit_data``).

        Read while the System is the file and nothing else, when the keys of its
        generators are those of the file's rows. A file whose data cannot be read is a
        warning, never a failed load.
        """
        from tensa.engines.case_facts import CaseFactsError, read_case_facts
        from tensa.engines.keys import generator_key

        try:
            if case_path.suffix.lower() != ".m":
                return read_units(case_path)
            facts = read_case_facts(case_path)
        except (OSError, ValueError, CaseFactsError) as exc:
            logging.getLogger("tensa.notice").warning(
                "the generation costs in %s could not be read: %s", case_path.name, exc
            )
            return {}
        book = self.keys()
        entries = (
            (book.entry_of(generator_key(fact.bus, fact.gen_id)), fact)
            for fact in facts.generator_ops
        )
        return {(entry.model, str(entry.idx)): fact for entry, fact in entries if entry}

    def _read_file_angles(self, case_path: Path) -> dict[str, AngleLimit]:
        """The limits the file has of the angle across its branches, by the idx of each."""
        from tensa.engines.case_facts import CaseFactsError, read_case_facts
        from tensa.engines.keys import branch_key

        try:
            if case_path.suffix.lower() != ".m":
                return read_angle_limits(case_path)
            facts = read_case_facts(case_path)
        except (OSError, ValueError, CaseFactsError) as exc:
            logging.getLogger("tensa.notice").warning(
                "the angle limits in %s could not be read: %s", case_path.name, exc
            )
            return {}
        if not facts.angle_limits:
            return {}
        book = self.keys()
        entries = (
            (book.entry_of(branch_key(*branch)), limit)
            for branch, limit in facts.angle_limits.items()
        )
        return {str(entry.idx): limit for entry, limit in entries if entry}

    @staticmethod
    def _load_system(
        case_path: Path, addfiles: list[Path] | None, *, notify: bool = True
    ) -> System:
        """Read a case into a new System, before ``setup()``.

        Touches nothing on the wrapper, so a caller can build a System and
        decide afterwards whether to keep it. Raises ``CaseLoadError``.

        The values of the ``.dyr`` records ANDES reads in an order other than
        PSS/E's are put back (``tensa.core.dyr_columns``); with ``notify``
        each correction is said on ``tensa.notice``. So is the base of the lines
        of a file that is not on 100 MVA (``tensa.core.line_base``).
        """
        import andes  # heavy import — kept lazy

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
        except Exception as exc:  # noqa: BLE001 — wrap and re-raise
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
        put_back_dyr_columns(ss, addfiles, notify=notify)
        return ss

    def reload_case(self) -> TopologySnapshot:
        """Re-load the current case to return to pre-setup state.

        Honest about cost: this calls ``andes.load(setup=False)`` again — full
        re-parse. ANDES has no public mechanism to skip the parse and only
        revert ``is_setup``; ``System.reset()`` always re-calls setup, and
        ``System.reload()`` always re-parses.

        A case file's reload is the file again: the edits made since it was
        loaded (``self._edit_log``) are gone with the System they were made on.

        Blank-session reload (no underlying case file): re-create
        ``andes.System()`` and replay every entry recorded in
        ``self._edit_log``, since the log is all a blank session has. Failed
        replays leave the wrapper in a partial state and raise
        ``ElementValidationError`` — caller can retry ``create_blank()`` to
        start over.

        Either way the committed disturbances are gone: the new System has
        none, so the log of them is emptied with it.
        """
        if self._case_path is None:
            if not self._edit_log:
                raise NoCaseLoadedError(
                    "no case has been loaded; call load_case() or create_blank() first"
                )
            return self._reload_blank_locked()
        return self.load_case(
            self._case_path,
            addfiles=[str(a) for a in self._addfiles] if self._addfiles else None,
        )

    def _reload_blank_locked(self) -> TopologySnapshot:
        """Re-create the blank System and replay every recorded edit."""
        log = logging.getLogger("tensa.wrapper.replay")
        wait_for_background_warm()
        ss = self._empty_system()
        replay = list(self._edit_log)  # snapshot — replays may mutate
        self._ss = ss
        self._setup_failed = False
        self._edit_log = []
        # As ``load_case`` does for a case file: the disturbances committed on
        # the prior System are not on this one. Left in the log, the next
        # delete, undo or redo would add them to the System it builds.
        self._disturbance_log = []
        self._client_events = []
        self._restored_events = []
        self._se_measurements = None
        for op in replay:
            try:
                apply_op(ss, op)
            except Exception as exc:  # noqa: BLE001
                log.warning(
                    "replay rejected by ANDES on model=%r: %s",
                    op.model,
                    _sanitize_message(str(exc)),
                )
                raise ElementValidationError(
                    f"replay failed at model {op.model!r}: "
                    f"{_sanitize_message(str(exc))}"
                ) from exc
            self._edit_log.append(op)
        return self._topology_snapshot_locked()

    def _build_system(self, ops: Sequence[Op]) -> System:
        """A new pre-setup System: the case file, or an empty one, with ``ops`` applied.

        Touches nothing on the wrapper. A caller builds the System it wants
        and swaps it in with ``_adopt_system`` once that worked, so a failure
        here leaves the session as it was. Raises ``ElementValidationError``
        naming the entry that could not be replayed.
        """
        if self._case_path is not None:
            # The load said what it put back of the file when it was first read.
            ss = self._load_system(self._case_path, self._addfiles, notify=False)
        else:
            wait_for_background_warm()
            ss = self._empty_system()
        for op in ops:
            try:
                apply_op(ss, op)
            except Exception as exc:  # noqa: BLE001
                step = step_of(op)
                raise ElementValidationError(
                    f"could not replay the {step.op} of {step.model} "
                    f"{step.idx!r}: {_sanitize_message(str(exc))}"
                ) from exc
        return ss

    def _adopt_system(
        self,
        ss: System,
        *,
        edit_log: Sequence[Op],
        redo_log: Sequence[Op],
        disturbances: Sequence[DisturbanceSpec],
        restored_events: Sequence[CaseEvent],
    ) -> None:
        """Make ``ss`` (from ``_build_system``) the session's System.

        ``disturbances`` are the pending ones the session keeps: each is added
        to ``ss`` again, since a System that was built afresh has none. If
        ANDES refuses one, the session is put back as it was and the error
        raised.
        """
        before = (
            self._ss,
            self._setup_failed,
            self._edit_log,
            self._redo_log,
            self._case_events,
            self._disturbance_log,
            self._client_events,
            self._restored_events,
            self._se_measurements,
        )
        self._ss = ss
        self._setup_failed = False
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
            (
                self._ss,
                self._setup_failed,
                self._edit_log,
                self._redo_log,
                self._case_events,
                self._disturbance_log,
                self._client_events,
                self._restored_events,
                self._se_measurements,
            ) = before
            raise

    def save_case(
        self, format: Literal["xlsx", "json", "raw", "m"], filename: str
    ) -> Path:
        """Write the current System to a workspace file.

        Four formats:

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
        write is refused for a ``.raw`` and a ``.m`` file, which number their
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
        if format not in ("xlsx", "json", "raw", "m"):  # pragma: no cover — Literal
            raise ElementValidationError(
                f"unsupported save format {format!r}; supported: xlsx, json, raw, m"
            )
        overwrites_open_case = self._is_open_case_file(target)
        if overwrites_open_case and (self._disturbance_log or self._restored_events):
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
            prefix=f".{target.stem}.save-", suffix=f".{format}", dir=str(target.parent)
        )
        os.close(fd)
        tmp_path = Path(tmp_name)
        # What the written file does not hold of the case, said once it is in place.
        notes: list[str] = []
        dyr_path: Path | None = None
        dyr_notes: list[str] = []
        dyr_skipped: list[str] = []
        try:
            # ANDES's writers call ``confirm_overwrite`` → ``input()`` when the
            # file exists; the temp always exists (mkstemp created it), so force
            # ``overwrite=True`` to avoid the TTY-less worker raising EOFError.
            if format == "xlsx":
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
            if format == "xlsx" and not zipfile.is_zipfile(str(tmp_path)):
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
            self._file_units = self.units()
            self._file_angles = self.angle_limits()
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

    def _empty_system(self) -> System:
        """A new System with nothing in it, which reads the files its devices name (the
        profile of a ``TimeSeries``) from the workspace, where a save puts the case."""
        import andes  # heavy import, kept lazy

        ss = andes.System()
        if self._workspace is not None:
            ss.files.case_path = str(self._workspace)
        return ss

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

        wait_for_background_warm()
        self._ss = self._empty_system()
        self._case_path = None
        self._addfiles = None
        self._setup_failed = False
        self._edit_log = []
        self._redo_log = []
        self._client_events = []
        self._restored_events = []
        self._disturbance_log = []
        self._case_events = events_in_case(self._ss)
        self._buses_without_vn = frozenset()
        self._se_measurements = None
        # A blank system has no file, so no identity, and a fresh book.
        from tensa.engines.keys import KeyBook

        self._identity = None
        self._file_units = {}
        self._file_angles = {}
        self._key_book = KeyBook()
        self._key_notes_logged = 0
        self._keyed_case = None
        return self._topology_snapshot_locked()
