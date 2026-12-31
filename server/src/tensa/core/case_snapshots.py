"""Snapshots of the open case.

A snapshot is a JSON file under the workspace with the case, the disturbances of the next run and
the layout of the diagram (``tensa.core.snapshot``). It belongs to no engine, and one written when
it did is read as any other.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tensa.core.case_disturbances import spec_of, specs_of
from tensa.core.case_files import CaseFiles
from tensa.core.disturbance import DisturbanceSpec
from tensa.core.errors import NoCaseLoadedError, SetupFailedError

if TYPE_CHECKING:
    from tensa.core.snapshot import SnapshotMetadata
    from tensa.engines.keys import KeyBook
    from tensa.engines.language.held import HeldCase


class CaseSnapshots(CaseFiles):
    """Write, read, list and delete the snapshots of a session."""

    #: The keys of the open case (``OpenCase`` gives it).
    _key_book: KeyBook

    def _read_disturbance(self, data: dict[str, Any]) -> DisturbanceSpec | dict[str, Any]:
        """One disturbance of a snapshot: as the disturbance route takes it, or that of a study
        document."""
        from tensa.core.snapshot import SnapshotMetadataError

        if isinstance(data.get("neutral"), dict):
            return dict(data["neutral"])
        spec = spec_of(data)
        if spec is None:
            raise SnapshotMetadataError(
                f"snapshot disturbance has unknown kind: {data.get('kind')!r}"
            )
        return spec

    def _take_disturbance(self, one: DisturbanceSpec | dict[str, Any]) -> None:
        """Hold a disturbance of a snapshot or a bundle, and list it as one that came with it."""
        if isinstance(one, dict):
            self.add_neutral_disturbance(one)
        else:
            self.add_disturbance(one)
        self._restored_events = [*self._restored_events, self._event_of(self._pending[-1])]

    # What a program of an engine keeps beside the snapshot, and what is solved again after it.

    def _dill_writer(self) -> Callable[[str], None]:
        """What writes the System of a run beside the snapshot."""
        raise SetupFailedError("there is no System to keep in a dill file")

    def _has_simulated(self) -> bool:
        """Whether a run of the case as it stands was simulated in time."""
        return False

    def _solve_again(self) -> None:
        """Solve the power flow of the case that was restored, which its snapshot had."""

    def save_snapshot(
        self,
        name: str,
        *,
        force: bool = False,
        include_dill: bool = False,
        layout: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Write a snapshot of the session: the case with its edits, the disturbances of the next
        run and the layout of the diagram, which is ``layout`` where the caller sends the one it
        shows and else the one saved beside the case file.

        ``include_dill`` writes the System of ANDES beside it as well (``andes.utils.snapshot``),
        with the state its last run left it in. It is locked to the version of ANDES, and costs
        a couple of seconds and a few MB. An existing snapshot of the name is replaced with
        ``force`` alone, its dill file with it.
        """
        self.held  # noqa: B018 - no case is the first refusal
        return self._write_snapshot(
            name,
            force=force,
            layout=layout,
            log=specs_of(self._pending),
            has_pflow=self.solution() is not None,
            has_tds=self._has_simulated(),
            dill_writer=self._dill_writer() if include_dill else None,
        )

    def restore_snapshot(
        self, name: str, *, use_dill_optimization: bool = False
    ) -> dict[str, Any]:
        """Open the case of a snapshot, with its disturbances pending again, and solve the power
        flow where the snapshot was taken after one. Its layout is written back beside the case
        file and answered as ``layout``.

        Raises ``SnapshotNotFoundError`` for one that is not there and ``SnapshotMetadataError``
        for one that cannot be read, before the open case is touched.
        """
        from tensa.core.snapshot import RestoreSnapshotResult

        record = self._read_snapshot_record(name)
        metadata = record.metadata
        used_dill, fallback = False, None
        if use_dill_optimization:
            used_dill, fallback = self._restore_dill(record)
        if not used_dill:
            self._open_again(metadata)
            for one in record.disturbances:
                self._take_disturbance(one)
            if metadata.has_pflow:
                self._solve_again()
        return RestoreSnapshotResult(
            used_dill=used_dill,
            metadata=metadata,
            fallback_reason=fallback,
            disturbances_replayed=len(record.disturbances),
        ).__dict__ | {
            "metadata": metadata.summary(),
            "layout": self._restore_snapshot_layout(metadata),
        }

    def _restore_dill(self, record: SnapshotRecord) -> tuple[bool, str | None]:
        """Take the System kept beside a snapshot as that of the case, or say why not."""
        return False, "there is no System to keep in a dill file"

    def _open_again(self, metadata: SnapshotMetadata) -> None:
        """Make the case of a snapshot the open one, in its state before any run."""
        if metadata.case is None:  # one of a TENSA that kept the edits of the file alone
            self.reload_case()
            return
        self._open_snapshot_case(metadata.case)
        self.reload_case(keep_edits=True)

    def reload_case(self, *, keep_edits: bool = False) -> Any:
        """The case again, before any run (``OpenCase`` has it)."""
        raise NotImplementedError

    def _write_snapshot(
        self,
        name: str,
        *,
        force: bool,
        layout: dict[str, Any] | None,
        log: list[dict[str, Any]],
        has_pflow: bool,
        has_tds: bool,
        dill_writer: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        """Write a snapshot of the open case, with ``log`` as the disturbances of the next run.

        Raises :class:`SnapshotCollisionError` for a name that is taken, unless ``force``.
        """
        from tensa import __version__ as tensa_version
        from tensa import andes_version
        from tensa.core.snapshot import (
            SnapshotCollisionError,
            SnapshotMetadata,
            snapshot_dir,
            snapshot_paths,
            validate_snapshot_name,
            write_snapshot_files,
        )
        from tensa.core.wrapper.base import _sanitize_message
        from tensa.engines.language.held import as_dict

        held = self.held
        if self._workspace is None:
            raise NoCaseLoadedError(
                "snapshot save requires a workspace; the substrate "
                "was launched without one"
            )
        validated = validate_snapshot_name(name)
        snapshot_layout = self._layout_for_snapshot(layout)
        case_filename = self._case_path.name if self._case_path is not None else None
        # Ensure the directory exists before the snapshot files are written.
        snapshot_dir(self._workspace, case_filename)
        dill_path, json_path = snapshot_paths(self._workspace, case_filename, validated)
        if not force and (dill_path.exists() or json_path.exists()):
            raise SnapshotCollisionError(
                f"snapshot {validated!r} already exists; pass force=true "
                "to overwrite or pick a different name"
            )

        # Compute case sha256 for the metadata's integrity audit.
        case_sha256: str | None = None
        if self._case_path is not None and self._case_path.exists():
            # Best-effort: a case that is missing now can still be snapshotted, since the
            # snapshot holds the case; the audit then has no hash to compare with.
            with contextlib.suppress(OSError):
                case_sha256 = hashlib.sha256(self._case_path.read_bytes()).hexdigest()

        try:
            metadata = SnapshotMetadata(
                andes_version=andes_version(),
                tensa_version=str(tensa_version),
                case_filename=case_filename,
                case_sha256=case_sha256,
                disturbance_log=log,
                saved_at=datetime.now(UTC).isoformat(),
                has_pflow=has_pflow,
                has_tds=has_tds,
                layout=snapshot_layout,
                case=as_dict(held),
            )
            dill_bytes, json_bytes = write_snapshot_files(
                dill_path=dill_path,
                json_path=json_path,
                dill_writer=dill_writer,
                metadata=metadata,
            )
        except SnapshotCollisionError:
            raise
        except Exception as exc:  # noqa: BLE001
            # Best-effort cleanup so a half-written snapshot doesn't get
            # surfaced by the listing endpoint.
            for p in (dill_path, json_path):
                with contextlib.suppress(OSError):
                    if p.exists():
                        p.unlink()
            raise SetupFailedError(
                f"snapshot save failed: {_sanitize_message(str(exc))}"
            ) from exc

        return {
            "name": validated,
            "metadata": metadata.summary(),
            "dill_bytes": dill_bytes,
            "metadata_bytes": json_bytes,
        }

    def _layout_for_snapshot(self, layout: dict[str, Any] | None) -> dict[str, Any] | None:
        """The layout a snapshot being saved should hold, as a plain dict.

        ``layout`` is what the caller says the diagram shows; it is validated
        and held to the layout's cap here as well as by the route, since the
        worker takes requests from more than one caller. Without it, the
        layout saved beside the case file is used, and a session with neither
        saves none.
        """
        from tensa.core.layout import (
            LayoutError,
            check_layout_size,
            parse_layout,
            read_layout_sidecar,
        )
        from tensa.core.snapshot import SnapshotMetadataError

        if layout is not None:
            try:
                sent = parse_layout(layout)
                check_layout_size(sent)
            except LayoutError as exc:
                raise SnapshotMetadataError(f"the snapshot's layout is not valid: {exc}") from exc
            return sent.model_dump()
        if self._case_path is None:
            return None
        stored = read_layout_sidecar(self._case_path)
        return stored.model_dump() if stored is not None else None

    def _restore_snapshot_layout(self, metadata: SnapshotMetadata) -> dict[str, Any] | None:
        """Put a restored snapshot's layout back beside the case file.

        Returns the layout (validated, in the current schema version) for the
        reply, so a client can redraw from it, or ``None`` when the snapshot
        holds none or holds one that no longer validates or is over the
        layout's cap. A session with no case file has nowhere to keep it, so
        it only goes in the reply. A layout that cannot be written is logged:
        the restore itself worked.
        """
        from tensa.core.layout import (
            LayoutError,
            check_layout_size,
            parse_layout,
            write_layout_sidecar,
        )
        from tensa.core.wrapper.base import _sanitize_message

        if metadata.layout is None:
            return None
        log = logging.getLogger("tensa.wrapper.snapshot")
        try:
            layout = parse_layout(metadata.layout)
            check_layout_size(layout)
        except LayoutError as exc:
            log.warning("snapshot layout ignored: %s", exc)
            return None
        if self._case_path is not None:
            try:
                write_layout_sidecar(self._case_path, layout)
            except (OSError, LayoutError) as exc:
                log.warning(
                    "could not put the snapshot's layout back beside %s: %s",
                    self._case_path.name,
                    _sanitize_message(str(exc)),
                )
        return layout.model_dump()

    def _read_snapshot_record(self, name: str) -> SnapshotRecord:
        """Read a snapshot without touching the open case.

        Validates the name, locates the files under the loaded case's snapshot
        directory, bounds the disturbance log and reads each of it
        (:meth:`_read_disturbance`). Raises :class:`SnapshotNotFoundError` for one that is not
        there and :class:`SnapshotMetadataError` for one that cannot be read.
        """
        from tensa.core.snapshot import (
            DISTURBANCE_LOG_CAP,
            SnapshotMetadataError,
            read_snapshot_metadata,
            snapshot_paths,
            validate_existing_snapshot_name,
        )

        if self._workspace is None:
            raise NoCaseLoadedError(
                "snapshot restore requires a workspace; the substrate "
                "was launched without one"
            )
        validated = validate_existing_snapshot_name(name)
        if self._held is None and self._case_path is None:
            raise NoCaseLoadedError(
                "snapshot restore requires a loaded case to scope the "
                "snapshot directory; load a case first"
            )

        case_filename = (
            self._case_path.name if self._case_path is not None else None
        )
        dill_path, json_path = snapshot_paths(
            self._workspace, case_filename, validated
        )
        metadata = read_snapshot_metadata(json_path)
        if len(metadata.disturbance_log) > DISTURBANCE_LOG_CAP:
            raise SnapshotMetadataError(
                f"snapshot {validated!r} has "
                f"{len(metadata.disturbance_log)} disturbances; cap is "
                f"{DISTURBANCE_LOG_CAP}"
            )
        return SnapshotRecord(
            name=validated,
            dill_path=dill_path,
            metadata=metadata,
            disturbances=[self._read_disturbance(raw) for raw in metadata.disturbance_log],
        )

    def list_snapshots(self) -> list[dict[str, Any]]:
        """Return the listing of snapshots for the current case.

        Empty list (NOT an error) when no snapshots have been saved
        against this case yet, when no case has been loaded, or when
        the substrate has no workspace configured. The route layer
        ships an empty array in those cases so the UI's "Load
        snapshot…" menu can render its empty state without a
        round-trip dance.
        """
        from tensa.core.snapshot import list_snapshots_on_disk

        if self._workspace is None:
            return []
        case_filename = (
            self._case_path.name if self._case_path is not None else None
        )
        # When no case is loaded AND no blank session has been built,
        # there's nothing meaningful to list — return empty.
        if self._held is None and self._case_path is None:
            return []
        entries = list_snapshots_on_disk(self._workspace, case_filename)
        return [
            {
                "name": e.name,
                "saved_at": e.saved_at,
                "has_pflow": e.has_pflow,
                "has_tds": e.has_tds,
                "has_dill": e.has_dill,
                "andes_version": e.andes_version,
                "disturbance_count": e.disturbance_count,
            }
            for e in entries
        ]

    def delete_snapshot(self, name: str) -> None:
        """Delete a snapshot by name. No-op-safe — re-deleting a
        previously-deleted snapshot raises :class:`SnapshotNotFoundError`.
        """
        from tensa.core.snapshot import delete_snapshot_files

        if self._workspace is None:
            raise NoCaseLoadedError(
                "snapshot delete requires a workspace; the substrate "
                "was launched without one"
            )
        case_filename = (
            self._case_path.name if self._case_path is not None else None
        )
        delete_snapshot_files(self._workspace, case_filename, name)

    def _open_snapshot_case(self, case: dict[str, Any]) -> HeldCase:
        """Make the case a snapshot holds the open one, with no edits to take back.

        Where it is the open case as it stands, the session keeps its edits. The file is as it
        was, so the next reload reads it again.
        """
        from tensa.engines.language.held import follow_keys, from_dict

        held = from_dict(case)
        if self._held is not None and held.document == self._held.document:
            return self._held
        self._open(held)
        follow_keys(self._key_book, held)
        self._read_from = None
        return held


@dataclass(frozen=True)
class SnapshotRecord:
    """A snapshot's sidecar read and validated: the disturbances are parsed
    and the log is within its cap, so nothing here can fail later."""

    name: str
    dill_path: Path
    metadata: SnapshotMetadata
    disturbances: list[DisturbanceSpec | dict[str, Any]]
