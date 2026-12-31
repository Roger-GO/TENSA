"""Snapshots."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from tensa.core.case_events import event_from_spec
from tensa.core.case_snapshots import CaseSnapshots
from tensa.core.case_snapshots import SnapshotRecord as _SnapshotRecord
from tensa.core.wrapper.base import _sanitize_message
from tensa.core.wrapper.case import CaseMixin
from tensa.core.wrapper.pflow import solve_pflow

__all__ = ["SnapshotMixin", "_SnapshotRecord"]


class SnapshotMixin(CaseMixin, CaseSnapshots):
    """Save, restore, list and delete snapshots of a session."""

    def save_snapshot(
        self,
        name: str,
        *,
        force: bool = False,
        include_dill: bool = False,
        layout: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Save the current System state as a snapshot — Unit 7.

        Composes up to two artefacts on disk:

        - ``<name>.json`` — sidecar metadata: ANDES + tensa versions,
          case filename + sha256, recorded ``_disturbance_log``,
          ``has_pflow`` / ``has_tds`` flags. The disturbance log is the
          default restore path's source of truth (Unit 6.5). The diagram's
          layout goes in it too: ``layout`` when the caller sends the one it
          is showing, else the one saved beside the case file, if any.
        - ``<name>.dill`` — ANDES's ``andes.utils.snapshot.save_ss`` blob,
          only when ``include_dill=True``. Carries the complete System
          state (DAE arrays, PF / TDS state) for the opt-in dill restore.
          Version-locked to the current ANDES install, and costly: a couple
          of seconds and 2-3 MB per save, which is why it is not written
          by default.

        ``force=False`` (default) refuses to overwrite an existing
        snapshot under the same name, raising
        :class:`SnapshotCollisionError` (mapped to HTTP 409 by the route
        layer). ``force=True`` overwrites silently, and drops the dill blob
        of the snapshot it replaces when ``include_dill`` is false.
        """
        ss = self._require_loaded()
        dill_writer: Callable[[str], None] | None = None
        if include_dill:
            # ANDES's save_ss is dill-based; lazy-import keeps the wrapper's
            # own import cost paid only by callers that ask for the blob.
            from andes.utils.snapshot import save_ss

            def _save_dill(path: str) -> None:
                save_ss(path, ss)

            dill_writer = _save_dill
        tds = getattr(ss, "TDS", None)
        return self._write_snapshot(
            name,
            force=force,
            layout=layout,
            log=[spec.model_dump() for spec in self._disturbance_log],
            has_pflow=bool(getattr(ss.PFlow, "converged", False)),
            has_tds=bool(getattr(tds, "initialized", False)),
            dill_writer=dill_writer,
        )

    def restore_snapshot(
        self, name: str, *, use_dill_optimization: bool = False
    ) -> dict[str, Any]:
        """Restore a previously-saved snapshot — Unit 7.

        Replay-first restore:

        1. Read the sidecar JSON. With ``use_dill_optimization`` and an
           ANDES major.minor that differs from the current install (or no
           dill blob on disk), the dill path is skipped and
           ``fallback_reason`` is recorded for the response.
        2. Default path (replay): ``reload_case`` (drops ``is_setup`` and
           clears the in-memory ``_disturbance_log``) → re-add the JSON's
           recorded disturbances → ``_ensure_setup`` + ``run_pflow`` (when
           the snapshot was taken after a converged PF) to re-converge to
           the same operating point. Works on any ANDES version.
        3. Opt-in path (``use_dill_optimization=True``, version OK, dill
           present): ``andes.utils.snapshot.load_ss`` substitutes a System
           with the captured PF / TDS state, so nothing is reloaded or
           replayed and ``_ensure_setup`` + ``run_pflow`` are skipped. The
           JSON's disturbance log becomes the wrapper's ``_disturbance_log``
           (the blob already carries those disturbances). Any failure along
           the way falls back to the default path.

        Either way the snapshot's diagram layout, when it holds one, is
        written back beside the case file and returned as ``layout``.

        Raises :class:`SnapshotNotFoundError` (404) when the named
        snapshot does not exist; :class:`SnapshotMetadataError` (422)
        on a corrupted sidecar.
        """
        from tensa.core.snapshot import RestoreSnapshotResult, versions_compatible

        # Read, bounded and parsed up front so a malformed log is refused
        # before the live System is touched.
        record = self._read_snapshot_record(name)
        validated = record.name
        dill_path = record.dill_path
        metadata = record.metadata
        specs = record.disturbances

        import andes

        current_version = str(getattr(andes, "__version__", "unknown"))
        version_ok = versions_compatible(metadata.andes_version, current_version)
        dill_available = dill_path.exists()

        used_dill = False
        fallback_reason: str | None = None

        if use_dill_optimization and not dill_available:
            fallback_reason = (
                f"dill blob {dill_path.name} not found alongside the "
                "metadata (the snapshot was saved without one); "
                "falling back to replay+PF"
            )
        elif use_dill_optimization and not version_ok:
            fallback_reason = (
                f"snapshot was written against ANDES "
                f"{metadata.andes_version}; current install is "
                f"{current_version} — dill format is version-locked, "
                "falling back to replay+PF"
            )

        if use_dill_optimization and version_ok and dill_available:
            # Opt-in path: load_ss builds the whole System, so the live one is
            # simply replaced. Nothing is reloaded or replayed beforehand; if
            # the load fails the live System is still in place and the replay
            # path below starts from it as usual.
            from andes.utils.snapshot import load_ss

            # Part B (defense in depth): the dill path has been observed to
            # corrupt the worker's multiprocessing pipe fd — the old System being
            # GC'd closes a file descriptor that collides with the worker's pipe,
            # killing the worker with ``OSError: [Errno 9] Bad file descriptor``.
            # Part A is the real safety net (worker death → clean recoverable
            # error); here we harden the path so ANY exception across the
            # load, the System swap, AND a post-load sanity access falls back
            # to the replay path instead of leaving the wrapper in a torn
            # state. The try therefore spans more than ``load_ss`` alone: a
            # corruption that surfaces only when the swapped-in System is first
            # touched (or when the old System is dropped) must still fall back.
            previous_ss = self._ss
            try:
                ss_loaded = load_ss(str(dill_path))
                # Swap in the dill-loaded System, then sanity-touch it so a
                # structurally broken restore surfaces NOW (and falls back)
                # instead of on the next routine call. ``is_setup`` is a cheap
                # attribute read that forces the object graph to be at least
                # walkable. Keeping ``previous_ss`` bound (no ``del``) means the
                # except arm can always restore it.
                self._ss = ss_loaded
                _ = getattr(ss_loaded, "is_setup", None)
                used_dill = True
            except Exception as exc:  # noqa: BLE001
                # Defensive: a corrupted dill (or a torn swap) should fall back,
                # not crash. Put the previous System back so the replay path
                # below starts from a consistent wrapper.
                fallback_reason = (
                    "dill load failed "
                    f"({type(exc).__name__}); falling back to replay+PF"
                )
                self._ss = previous_ss
                used_dill = False
                logging.getLogger("tensa.wrapper.snapshot").warning(
                    "snapshot %r dill path failed: %s; "
                    "falling back to replay+PF",
                    validated,
                    _sanitize_message(str(exc)),
                )

            if used_dill:
                # Same bookkeeping ``load_case`` does for a new System, with
                # the recorded disturbances adopted as the log: the blob
                # already holds them, so re-adding them would double them up.
                self._setup_failed = False
                self._se_measurements = None
                if metadata.case is not None:
                    self._open_snapshot_case(metadata.case)
                self._disturbance_log = list(specs)
                self._client_events = []
                self._restored_events = [event_from_spec(spec) for spec in specs]

        replayed = len(specs)
        if not used_dill:
            # Default path: reload (clears ``_disturbance_log`` + ``is_setup``),
            # replay the snapshot's disturbances onto the fresh pre-setup
            # System, then setup + PF. PF is idempotent; if the user only
            # wanted the disturbance list back (snapshot was saved pre-PF) the
            # meta's has_pflow=False tells us to stop before setup.
            held = None if metadata.case is None else self._open_snapshot_case(metadata.case)
            if held is None:
                self.reload_case()
            else:
                self._adopt_system(
                    self._system_of(held),
                    held=held,
                    edit_log=self._edit_log,
                    redo_log=self._redo_log,
                    disturbances=[],
                    restored_events=[],
                )
            self._restored_events = []
            for spec in specs:
                self.add_disturbance(spec)
                self._restored_events.append(event_from_spec(spec))
            if metadata.has_pflow:
                self._ensure_setup()
                ss = self._require_loaded()
                solve_pflow(ss)

        return RestoreSnapshotResult(
            used_dill=used_dill,
            metadata=metadata,
            fallback_reason=fallback_reason,
            disturbances_replayed=replayed,
        ).__dict__ | {
            "metadata": metadata.summary(),
            "layout": self._restore_snapshot_layout(metadata),
        }
