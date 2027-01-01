"""The System of ANDES beside a snapshot, and the power flow solved again after one."""

from __future__ import annotations

import logging
from collections.abc import Callable

from tensa.core.case_snapshots import SnapshotRecord
from tensa.core.errors import AndesAppError
from tensa.core.wrapper.base import _sanitize_message
from tensa.core.wrapper.pflow import PflowMixin

_log = logging.getLogger("tensa.wrapper.snapshot")


class SnapshotMixin(PflowMixin):
    """What ANDES has a part in when a session is saved and restored.

    A snapshot has the case, the disturbances of the next run and the layout
    (``tensa.core.case_snapshots``). A dill file beside it has the System too, as its last run
    left it, for the version of ANDES that wrote it.
    """

    def _dill_writer(self) -> Callable[[str], None]:
        from andes.utils.snapshot import save_ss

        ss = self._require_loaded()

        def write(path: str) -> None:
            save_ss(path, ss)

        return write

    def _has_simulated(self) -> bool:
        return self._has_system() and bool(self._require_loaded().TDS.initialized)

    def _solve_again(self) -> None:
        self.run_pflow()

    def _restore_dill(self, record: SnapshotRecord) -> tuple[bool, str | None]:
        import andes
        from andes.utils.snapshot import load_ss

        from tensa.core.snapshot import versions_compatible

        metadata, path = record.metadata, record.dill_path
        current = str(getattr(andes, "__version__", "unknown"))
        if not path.exists():
            return False, (
                f"dill blob {path.name} not found alongside the metadata (the snapshot was saved "
                "without one); falling back to replay+PF"
            )
        if not versions_compatible(metadata.andes_version, current):
            return False, (
                f"snapshot was written against ANDES {metadata.andes_version}; current install is "
                f"{current} — dill format is version-locked, falling back to replay+PF"
            )
        # The System before stays bound until the new one has been looked at: the file handles it
        # closes when it goes have been seen to take the worker's pipe with them.
        before = self._system
        try:
            system = load_ss(str(path))
            set_up = bool(system.is_setup)
        except Exception as exc:  # noqa: BLE001 - whatever a file of another making raises
            _log.warning(
                "snapshot %r dill path failed: %s; falling back to replay+PF",
                record.name,
                _sanitize_message(str(exc)),
            )
            return False, f"dill load failed ({type(exc).__name__}); falling back to replay+PF"
        self._open_again(metadata)
        try:
            for one in record.disturbances:
                self._take_disturbance(one)
        except AndesAppError as exc:
            return False, f"the disturbances do not fit the case: {exc}; falling back to replay+PF"
        self._ss = system
        # It is there to be read as the run left it, and the next one starts from the case.
        self._moved = set_up
        del before
        if set_up:
            self.note_run()
        self._keep_solution(system)
        return True, None


__all__ = ["SnapshotMixin"]
