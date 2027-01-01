"""PMU placement and export."""

from __future__ import annotations

from tensa.core.errors import SetupFailedError
from tensa.core.wrapper.base import WrapperBase


class PmuMixin(WrapperBase):
    """The CSV of what the PMUs measured in the last time-domain run.

    A PMU has two states, ``am`` for the angle and ``vm`` for the voltage of its bus, each behind
    a low-pass filter with the time constant ``Ta`` or ``Tv``.
    """

    def export_pmu_csv(self) -> str:
        """Build a long-form CSV of every PMU's am/vm trajectories from
        the most recent TDS run — Unit 14.

        Columns:
        - ``t`` — simulation time (seconds), one row per integration step
          (full TDS rate; NOT decimated).
        - ``<pmu_idx>_am`` — phase angle measurement (radians) for each PMU.
        - ``<pmu_idx>_vm`` — voltage magnitude measurement (pu) for each PMU.

        PMU idx values appear in the header in the order ANDES holds them
        on ``ss.PMU.idx.v``. Two columns per PMU (am, vm).

        Pre-conditions:
        - A case must be loaded and setup must have been committed (TDS
          requires it). Raises ``NoCaseLoadedError`` (→ 409) otherwise.
        - At least one TDS step must have completed — i.e., ``ss.dae.ts``
          must have populated time-series data. An empty ``ts.t`` array
          surfaces as an empty CSV body (header only) so the caller can
          distinguish "no PMUs placed" (header has only ``t``) from "PMUs
          placed but no TDS run" (header carries the columns, body has
          zero rows).
        - At least one PMU must be present. When the System has zero
          PMUs the CSV body is just the ``t`` column with one row per
          recorded step. Callers should typically gate the export
          button on ``list_pmus()`` returning a non-empty list.

        The CSV is built in-memory (not streamed) — at full TDS rate a
        20-second IEEE 39 run with 5 PMUs is ~50 KB, well under the
        Pipe-send threshold.
        """
        import csv
        import io

        ss = self._as_it_was_run("time-domain run")
        if ss is None or not ss.is_setup:
            raise SetupFailedError(
                "PMU export requires a TDS run; setup() has not been "
                "committed on this session"
            )

        pmu = getattr(ss, "PMU", None)
        pmu_idx_v = list(
            getattr(getattr(pmu, "idx", None), "v", []) if pmu is not None else []
        )

        # ``dae.ts`` exposes ``t`` (1-D) and ``x`` (2-D, [steps, n_states])
        # arrays once unpacked. ``unpack`` is safe to call repeatedly —
        # it's the documented bridge from the dict-based per-step storage
        # to the numpy-array post-run view.
        ts = ss.dae.ts
        # Trigger unpack into numpy arrays (warn_empty=False so an
        # uncalled-TDS session doesn't spam the log; we surface the
        # empty case as a header-only CSV instead).
        ts.unpack_np(attr=None, warn_empty=False)
        t_arr = list(getattr(ts, "t", []))

        # Collect (am.a, vm.a) addresses per PMU. ANDES's ``State.a``
        # array holds the integer addresses into ``dae.x`` for that
        # state's per-device entries (so ``am.a[i]`` is the column in
        # ``dae.ts.x`` for the i-th PMU's am state).
        am_addrs: list[int] = []
        vm_addrs: list[int] = []
        if pmu is not None and pmu_idx_v:
            am_addrs = [int(a) for a in getattr(pmu.am, "a", [])]
            vm_addrs = [int(a) for a in getattr(pmu.vm, "a", [])]

        # Build the column header. Two columns per PMU: <idx>_am, <idx>_vm.
        header: list[str] = ["t"]
        for pidx in pmu_idx_v:
            header.append(f"{pidx}_am")
            header.append(f"{pidx}_vm")

        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(header)

        x_matrix = getattr(ts, "x", None)
        # ``x`` shape: (n_steps, n_states). Empty when no TDS step has
        # fired (or the run was aborted at t=0). Either way ship the
        # header-only body and let the caller decide.
        n_steps = len(t_arr)
        for i in range(n_steps):
            row: list[str] = [f"{float(t_arr[i]):.10g}"]
            x_row = x_matrix[i] if x_matrix is not None and i < len(x_matrix) else None
            for j in range(len(pmu_idx_v)):
                am_val: float
                vm_val: float
                if (
                    x_row is not None
                    and j < len(am_addrs)
                    and j < len(vm_addrs)
                    and am_addrs[j] < len(x_row)
                    and vm_addrs[j] < len(x_row)
                ):
                    am_val = float(x_row[am_addrs[j]])
                    vm_val = float(x_row[vm_addrs[j]])
                else:
                    am_val = 0.0
                    vm_val = 0.0
                row.append(f"{am_val:.10g}")
                row.append(f"{vm_val:.10g}")
            writer.writerow(row)

        return buf.getvalue()
