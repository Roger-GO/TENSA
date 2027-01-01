"""Opening a reproducibility bundle in a session."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tensa.core.case_snapshots import CaseSnapshots
from tensa.core.errors import DisturbanceValidationError, NoCaseLoadedError


class CaseBundles(CaseSnapshots):
    """Import a reproducibility bundle: its case, then its disturbances."""

    def load_case(self, path: Any, addfiles: Any = None) -> Any:
        """Open a case file (``OpenCase`` has it)."""
        raise NotImplementedError

    def import_bundle(
        self,
        zip_bytes: bytes,
        *,
        force_resolve: bool = False,
        use_bundle_case: bool = True,
        accept_version_mismatch: bool = True,
    ) -> dict[str, Any]:
        """Import a reproducibility bundle — Unit 10.

        Two-phase orchestration:

        1. :func:`validate_bundle` decodes the manifest, verifies the
           case file is present, computes any conflicts (sha mismatch,
           ANDES version mismatch, addfile missing). If conflicts exist
           and ``force_resolve=False``, returns a plan dict so the
           route layer can short-circuit with a 409 + the conflict
           list for the UI to render.
        2. When ``force_resolve=True`` (or no conflicts surfaced):
           :func:`extract_bundle` writes the case file(s) into the
           workspace honouring the resolution choices, then
           :meth:`load_case` opens it, and the disturbances of the bundle are
           those of the next run.

        Returns a dict with keys:

        - ``status``: ``"plan"`` (conflicts surfaced; nothing committed)
          or ``"committed"`` (case + disturbances loaded successfully).
        - ``plan``: serialised :class:`BundleImportPlan` (always
          present, so the UI can echo manifest metadata even on commit).
        - ``warnings``: list of free-form strings from the extraction +
          replay steps. Populated on commit; empty on plan.
        - ``case_filename``, ``addfile_filenames``: post-commit only.
        - ``disturbances_replayed``: post-commit only; count of specs
          that act on something the case has.
        - ``layout_restored``: post-commit only; whether the bundle held a
          diagram layout that is now saved beside the case.
        """
        from tensa import andes_version
        from tensa.core.bundle import (
            BundleResolveChoices,
            bundle_plan_to_dict,
            extract_bundle,
            read_bundle_disturbances,
            validate_bundle,
        )

        if self._workspace is None:
            raise NoCaseLoadedError(
                "bundle import requires a workspace; the substrate "
                "was launched without one"
            )

        plan = validate_bundle(
            zip_bytes,
            workspace=self._workspace,
            current_andes_version=andes_version(),
        )

        plan_dict = bundle_plan_to_dict(plan)

        # Plan-only branch: surface the conflicts so the UI's
        # BundleConflictResolver can render the side-by-side diff.
        if plan.has_conflicts and not force_resolve:
            return {
                "status": "plan",
                "plan": plan_dict,
                "warnings": [],
            }

        # Commit branch — never reached when blocked even with
        # force_resolve, because extract_bundle re-checks ``plan.blocked``
        # and raises BundleValidationError("bundle-blocked") which the
        # worker boundary turns into a 422.
        resolve = BundleResolveChoices(
            use_bundle_case=use_bundle_case,
            accept_version_mismatch=accept_version_mismatch,
        )
        extraction = extract_bundle(
            zip_bytes,
            workspace=self._workspace,
            resolve=resolve,
            plan=plan,
        )

        primary_path = Path(extraction["primary_path"])
        addfile_paths = [Path(p) for p in extraction["addfile_paths"]]
        warnings = list(extraction.get("warnings") or [])

        # A load leaves nothing pending, so the disturbances come after it.
        self.load_case(primary_path, addfiles=addfile_paths or None)

        replay_specs = read_bundle_disturbances(zip_bytes)
        replayed = 0
        for raw in replay_specs:
            try:
                self._take_disturbance(self._read_disturbance(raw))
                replayed += 1
            except DisturbanceValidationError as exc:
                # It names what the case has not, after an edit for instance. The case is open and
                # the list can be looked at, so this is a warning.
                warnings.append(f"disturbance {raw} rejected on new System: {exc}")

        return {
            "status": "committed",
            "plan": plan_dict,
            "warnings": warnings,
            "case_filename": primary_path.name,
            "addfile_filenames": [p.name for p in addfile_paths],
            "disturbances_replayed": replayed,
            "layout_restored": bool(extraction.get("layout_restored", False)),
        }
