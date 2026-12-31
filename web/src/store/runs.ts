/**
 * TDS runs slice. Keyed by ``run_id`` (server-assigned, arrives in the
 * ``stream_start`` WebSocket message). Each entry holds the streamed
 * frames as typed-array columns:
 *
 * - ``t``: ``Float64Array`` of timestamps (seconds since sim start)
 * - ``columns``: ``Record<string, Float64Array>`` for each variable column
 *   (``Bus_<idx>_v``, ``Gen_<idx>_omega``, ``Line_<idx>_p``, ...). The
 *   exact set is decided by the ``vars`` flag in ``start_tds`` and surfaced
 *   in the ``stream_start.metadata.var_columns`` list.
 *
 * The storage is **columnar typed-array**, not an array of objects, for
 * the reasons documented in the v0.2 plan ("Decoded frame storage —
 * typed-array columnar layout"): JS object overhead would 5–10× the memory
 * cost. Geometric growth (double on overflow, starting at 256 rows) keeps
 * append amortized-O(1).
 *
 * **Frame buffer cap** (single source of truth per the v0.2 plan): the cap
 * lives here as a total-memory budget over all retained runs. On insert,
 * if the running total exceeds the cap:
 *
 * 1. Evict completed runs' frames first (oldest completed first).
 * 2. If no completed runs exist, drop the oldest 10% of the active run's
 *    frames + emit a ``connectionStatus: "lagged"`` event so the UI can
 *    surface a non-modal toast.
 *
 * **Retention policy** (Unit 9, v2.0): keep at most ``retentionLimit``
 * total runs retained (default 5, max 20) — the active run counts in
 * the cap. The active run is never *evicted* by the retention policy
 * (it always survives), so when ``retention=N`` and the user is mid-run,
 * we keep up to ``N - 1`` completed runs + 1 active. Still-streaming
 * runs (state=='starting'/'streaming') are also shielded from eviction
 * — the cap is enforced over completed (done/error/aborted) runs only,
 * and the cap is ``retention - <count of active+streaming>``. So are the
 * runs the researcher pinned to the overlay or named: the history then
 * holds more than the cap rather than dropping a run being compared.
 *
 * Per-run memory budget = total budget / retentionLimit (default
 * 200 MB / 5 = 40 MB per run). The per-run budget is informational
 * — the cap-eviction loop above operates on the total budget; the
 * retention policy provides the count cap.
 *
 * On ``removeRun`` (the History drawer's Delete) and ``clearFinishedRuns``
 * (its Clear runs): evict the run's buffers fully. Clear run
 * from view is not one of them: it releases the active run
 * (``clearActiveRun``), and the finished run stays for comparison.
 * On a fresh ``startRun`` while the retention limit would be exceeded:
 * evict the oldest completed run.
 *
 * **Overlay state** (Unit 9, v2.0): ``overlayRunIds`` tracks which runs
 * the user has pinned for multi-run plot overlay. The active run is the
 * "anchor" for SLD animation (``activeRunId``), independent of the
 * overlay set. The overlay set is purely a plot-side concern; selectors
 * elsewhere keep using ``activeRunId``. The plot draws the pinned runs and
 * the active run with them, pinned or not
 * (``components/plots/overlayRuns.ts``): a pin is what keeps a run on the
 * plot once it is no longer the active one.
 *
 * Lifecycle: cleared when the session is discarded (cross-slice cascade in
 * ``store/index.ts``). A session that is lost and recovered keeps the finished
 * runs and drops the ones still streaming (``dropUnfinishedRuns``). The
 * finished runs are also kept across a reload of the page:
 * ``store/resultsPersistence.ts`` writes them to the browser's IndexedDB as
 * they finish and puts them back (``restoreRuns``) when the page loads. A run
 * that was still streaming when the page was left is not kept.
 */
import { create } from 'zustand';
import type { KeyEntrySchema } from '@/api/queries/compare';
import type { UnitBases } from '@/lib/units';

/** Run lifecycle state (mirrors plan: starting → streaming → done/error/aborted). */
export type RunState = 'starting' | 'streaming' | 'done' | 'error' | 'aborted';

/** WebSocket connection status as observed by ``RunStream``. */
export type RunConnectionStatus = 'connected' | 'reconnecting' | 'disconnected' | 'lagged';

/**
 * Per-run state. ``t`` and each ``columns`` entry are typed arrays whose
 * **logical length** is ``seq_count`` — they may be over-allocated (geometric
 * growth) so callers MUST slice/use ``seq_count`` rather than reading
 * ``.length``.
 */
/** When, and the two units by name, which is kept because the run outlives the case. */
export interface RunOutOfStep {
  t: number;
  ahead: string;
  behind: string;
}

export interface RunRecord {
  runId: string;
  startedAt: number;
  /** Final sim time (seconds) requested via ``start_tds.tf``. */
  tf: number;
  /** Latest frame's t (seconds). 0 before the first frame arrives. */
  tCurrent: number;
  /**
   * Number of rows decoded so far. Equals the count of frames-worth-of-rows;
   * doubles as ``last_seq`` for resume bookkeeping (see ``RunStream``).
   * NOTE: this is **rows**, not WS binary messages — a single binary message
   * can carry multiple rows when the server batches.
   */
  seqCount: number;
  t: Float64Array;
  /** Variable columns, parallel arrays of length ``seqCount``. */
  columns: Record<string, Float64Array>;
  /** Column names in stream-metadata order (excluding ``t``). */
  columnNames: readonly string[];
  /**
   * The bases the run's per-unit values convert to actual units with (a
   * bus's rated kV, the system frequency), as the case had them when the run
   * started. Kept on the run, not read from the open case, because a run
   * outlives its case: a finished run stays for comparison after another case
   * is loaded, and its bus idx may now name another bus. Absent when the run
   * was started without them; its values then stay per unit.
   */
  bases?: UnitBases;
  /**
   * Which run of the session this is: 1 for the first one started, counting up
   * in the order they started. A later run never takes the number of one that
   * was dropped from the history, so "TDS #3" names one run until the runs are
   * cleared. Absent on a record that never went through ``startRun``; its label
   * then falls back to the short run id (see ``runLabel``).
   */
  ordinal?: number;
  /**
   * What the run did to the system in a few words ("fault bus 7"), taken from
   * the disturbances scheduled when it started. Absent when there were none.
   */
  scenario?: string;
  /**
   * The time (s) at which the run first disturbs the system: the earliest of
   * the disturbances scheduled when it started and of the case's own events.
   * What came before it is the steady state, so the response metrics can be
   * read from here on. Absent when nothing disturbs the run.
   */
  disturbedAt?: number;
  /**
   * The case the run was computed on: its file name without directory or
   * extension (``ieee14``). Kept on the run for the same reason as ``bases``:
   * an export of a kept run must name its own case, not the one open now.
   * Absent for a system with no file behind it, and on a run recorded before
   * this was kept.
   */
  caseName?: string;
  state: RunState;
  connection: RunConnectionStatus;
  /**
   * Set true when the UI initiated abort. The runs store has no opinion
   * about this flag — it exists so the UI can distinguish "user-aborted"
   * from "numerical instability" when state becomes done with
   * ``final_t < tf`` (see Unit 7 of the plan).
   */
  abortedLocally: boolean;
  /** Optional human-facing reason when ``state === "error"``. */
  errorReason: string | null;
  /** What the engine says of a run that ended before its end time, where it knows. */
  endMessage?: string;
  /**
   * Where the machines fell out of step, or null where they did not (`lib/outOfStep.ts`).
   * Absent while the run goes on and where it recorded no rotor angles.
   */
  outOfStep?: RunOutOfStep | 'asked' | null;
  /**
   * Whether the run's ``done`` envelope reported ``converged: true``.
   * ``null``/``undefined`` until the run completes (or for legacy
   * records seeded without the field). ``false`` means the solver
   * halted early (e.g., numerical instability at ``tCurrent < tf``) —
   * the run "finished" on the wire but is NOT a clean completion, so
   * status UI should read it as "Halted" rather than "Done".
   */
  converged?: boolean | null;
  /**
   * Optional researcher-supplied label for this run (Unit 20, v2.0).
   * Surfaced by the ``RunLegendChip``, the plot legend and the history
   * list when present; falls back to the default label ("TDS #3 - fault
   * bus 7", see ``runLabel``) otherwise. Kept with the run across a reload.
   */
  displayName?: string;
  /**
   * Optional researcher-picked stroke colour override (Unit 20, v2.0).
   * Any valid CSS colour string. When set, ``runIdToColor`` returns
   * this value instead of the hash-derived hue, and the ``TimeSeriesPlot``
   * + ``RunLegendChip`` swatches both pick it up automatically. Kept with
   * the run across a reload.
   */
  colorOverride?: string;
  /**
   * The engine the run was computed with, recorded when the run started.
   * Absent on a run kept before engines were recorded.
   */
  engine?: string;
  /**
   * The session's key listing as ``GET /sessions/{id}/keys`` answered it,
   * recorded when the run ended, so a later comparison can send it back
   * with the run's traces. Absent on a run kept before keys were recorded.
   */
  keys?: KeyEntrySchema[];
}

/** Default initial capacity for typed arrays (one row each on first append). */
const INITIAL_CAPACITY = 256;

/**
 * Default total-memory cap (bytes) for retained run buffers. 200 MB per
 * the v0.2 plan; tunable via :func:`useRunsStore.setState({memoryBudgetBytes})`.
 */
export const DEFAULT_MEMORY_BUDGET_BYTES = 200 * 1024 * 1024;

/**
 * Default count of completed runs to retain (v2.0 multi-run overlay,
 * KTD-8). The active/streaming run is always counted on top of this.
 */
export const DEFAULT_RETENTION_LIMIT = 5;

/** Hard cap on user-configurable retention. Caps memory-pressure surface. */
export const MAX_RETENTION_LIMIT = 20;

/**
 * Drop-fraction applied to the active run when no completed runs are
 * available for eviction. 10% per the v0.2 plan.
 */
const ACTIVE_RUN_EVICT_FRACTION = 0.1;

export interface AppendFramePayload {
  /** Time column for this frame's rows. */
  t: Float64Array;
  /** Variable columns for this frame's rows (parallel to ``t``). */
  columns: Record<string, Float64Array>;
}

export interface StartRunPayload {
  runId: string;
  tf: number;
  /**
   * Variable column names in stream-metadata order. The store pre-allocates
   * one ``Float64Array`` per name so subsequent appends don't have to
   * branch on first-touch.
   */
  columnNames: readonly string[];
  /** The case's unit bases at the time the run starts; see ``RunRecord.bases``. */
  bases?: UnitBases;
  /** What the run does to the system, in words; see ``RunRecord.scenario``. */
  scenario?: string;
  /** When the run first disturbs the system; see ``RunRecord.disturbedAt``. */
  disturbedAt?: number;
  /** The case the run is computed on; see ``RunRecord.caseName``. */
  caseName?: string;
  /** The engine that computes it. */
  engine?: string;
}

/** A run that is told whole once it has ended, by an engine that streams none or in a study. */
export interface EndedRunPayload extends Omit<StartRunPayload, 'columnNames'> {
  samples: AppendFramePayload;
  state: Extract<RunState, 'done' | 'aborted'>;
  converged: boolean;
  /** Why it ended before its end time, where the engine says. */
  message?: string;
  outOfStep?: RunOutOfStep | null;
  /** Whether it becomes the run on the plot and the diagram; one that does not is overlaid. */
  shown: boolean;
}

function newRun(payload: StartRunPayload, ordinal: number): RunRecord {
  const { runId, tf, columnNames, bases, scenario, disturbedAt, caseName, engine } = payload;
  const columns: Record<string, Float64Array> = {};
  for (const name of columnNames) columns[name] = new Float64Array(0);
  return {
    runId,
    startedAt: Date.now(),
    tf,
    tCurrent: 0,
    seqCount: 0,
    t: new Float64Array(0),
    columns,
    columnNames: [...columnNames],
    ...(bases === undefined ? {} : { bases }),
    ordinal,
    ...(scenario === undefined ? {} : { scenario }),
    ...(disturbedAt === undefined ? {} : { disturbedAt }),
    ...(caseName === undefined ? {} : { caseName }),
    ...(engine === undefined ? {} : { engine }),
    state: 'starting',
    connection: 'connected',
    abortedLocally: false,
    errorReason: null,
    converged: null,
  };
}

/** Runs kept from before a reload, and what went with them; see ``restoreRuns``. */
export interface RestoreRunsPayload {
  /** Finished runs, oldest first. */
  runs: readonly RunRecord[];
  /** The run counter as it stood, so a new run does not reuse a number. */
  runCount?: number;
  /** The runs that were pinned to the overlay. */
  overlayRunIds?: Iterable<string>;
  /** The retention limit the user had set. */
  retentionLimit?: number;
}

export interface RunsState {
  /** Map run_id → record. Insertion order = chronological start order. */
  runs: Record<string, RunRecord>;
  /** Memory budget for typed-array storage across all retained runs. */
  memoryBudgetBytes: number;
  /**
   * Active run id (the one currently streaming or most recently created).
   * UI components subscribe to ``runs[activeRunId]`` for plot + SLD
   * overlay anchor.
   */
  activeRunId: string | null;
  /**
   * Set of runIds the user has pinned for multi-run plot overlay. The
   * TimeSeriesPlot renders one series family per id in this set. The
   * SLD animation overlay is NOT driven by this set (it always tracks
   * ``activeRunId`` per KTD-8).
   *
   * Empty set + non-null ``activeRunId`` = "implicit single-run mode";
   * the plot defaults to rendering the active run only (the empty set
   * is interpreted as "no explicit overlay; plot the active run"). When
   * the user pins one or more runs, the active run is no longer
   * implicit — only ids actually in the set are rendered.
   */
  overlayRunIds: ReadonlySet<string>;
  /**
   * How many runs have started since the runs were last cleared. The next run
   * is numbered one more (``RunRecord.ordinal``); it only counts up, so a run
   * dropped from the history leaves its number unused.
   */
  runCount: number;
  /**
   * Maximum number of completed runs to retain. Active/streaming runs
   * are always retained on top of this. User-configurable via
   * ``setRetentionLimit`` (clamped to ``[1, MAX_RETENTION_LIMIT]``).
   */
  retentionLimit: number;

  /**
   * Register a new run on receipt of ``stream_start``. Pre-allocates typed
   * arrays sized to :data:`INITIAL_CAPACITY` per column. Applies the
   * retention policy first so the new run isn't itself a candidate for
   * eviction.
   */
  startRun: (payload: StartRunPayload) => void;
  /** Keep a run that is told whole, once it has ended. */
  addEndedRun: (payload: EndedRunPayload) => void;
  /** Give a run that was started its samples, all of them at once. */
  fillRun: (runId: string, samples: AppendFramePayload) => void;

  /** Append rows from one decoded Arrow batch. Triggers cap-eviction if needed. */
  appendFrame: (runId: string, payload: AppendFramePayload) => void;

  /**
   * Mark a run done (the WS ``done`` envelope arrived). ``finalT`` and
   * ``converged`` come from the ``done`` message; ``converged: false``
   * means the solver halted before ``tf`` (the run record keeps
   * ``state: "done"`` but UI should present it as halted). Omitting
   * ``converged`` leaves the record's flag as ``null`` (unknown).
   */
  markRunDone: (runId: string, finalT: number, converged?: boolean, message?: string) => void;

  /** Mark a run error. ``reason`` is surfaced in the error banner. */
  markRunError: (runId: string, reason: string) => void;

  /** Mark a run aborted (the UI sets this after server confirms abort). */
  markRunAborted: (runId: string) => void;

  /** Update connection status for a run. ``"lagged"`` is set internally on cap eviction. */
  setRunConnection: (runId: string, status: RunConnectionStatus) => void;

  /** Set the abortedLocally flag (used by UI before ``markRunAborted``). */
  setAbortedLocally: (runId: string, value: boolean) => void;

  /**
   * Drop a run completely (frame buffers freed). Used by the History drawer's
   * Delete on a row. Also clears the run from ``overlayRunIds`` if pinned. Clear
   * run from view does not call it: that keeps the run (see
   * ``clearActiveRun``).
   */
  removeRun: (runId: string) => void;

  /**
   * Drop every finished run (done, error, aborted), freeing their frame
   * buffers, and keep a run that is still starting or streaming, and the active
   * run. The History drawer's Clear runs. A run still streaming is spared
   * because its stream keeps appending to it. The active run is spared because
   * it is the one on the plot and the diagram. It is released by the next run or
   * by Clear run from view (``clearActiveRun``) and goes with the Clear runs after. Like every other removal, it leaves the
   * numbering alone (``runCount``).
   */
  clearFinishedRuns: () => void;

  /** Clear every run (called by the session-clear cascade in store/index.ts). */
  clearRuns: () => void;

  /**
   * Drop the runs that were still starting or streaming and release the active
   * run, keeping every finished one. What a lost session leaves behind: its
   * streams are dead and the System its active run stepped is gone, but the
   * finished runs are results, and they are the user's to keep.
   */
  dropUnfinishedRuns: () => void;

  /**
   * Put back finished runs kept from before a reload. They go in front of
   * whatever has started since (they are older), a run already in the store
   * wins over its copy, and none of them becomes the active run: the session
   * that stepped them is gone. A run that had not finished is not accepted.
   * The retention policy is not applied here, so what was kept comes back
   * whole; the next run that starts applies it as usual.
   */
  restoreRuns: (payload: RestoreRunsPayload) => void;

  /**
   * Stop treating a run as the active one without dropping any run. The runs
   * stay for plots, overlay and export; only the run that gates the Run buttons
   * and drives the diagram overlay is released. The case-change cascade uses it:
   * the model the active run left in a dynamic state is gone with the old case,
   * but the results are the researcher's to keep and compare.
   */
  clearActiveRun: () => void;

  /**
   * Replace the overlay set wholesale. Caller may pass any iterable of
   * run ids; the store dedups + filters down to ids actually present in
   * the runs map (so a stale id from the History drawer can't pin a
   * vanished run).
   */
  setOverlayRuns: (ids: Iterable<string>) => void;

  /**
   * Add a single run to the overlay set. No-op when the run isn't in
   * the runs map (defensive: prevents stale ids from leaking into the
   * overlay).
   */
  addOverlayRun: (runId: string) => void;

  /** Remove a single run from the overlay set. Idempotent. */
  removeOverlayRun: (runId: string) => void;

  /**
   * Set the retention limit (clamped to ``[1, MAX_RETENTION_LIMIT]``).
   * Re-applies the retention policy immediately so a tightening of the
   * limit evicts excess completed runs.
   */
  setRetentionLimit: (n: number) => void;

  /**
   * Set the per-run human-facing label (Unit 20, v2.0). Trimmed
   * automatically; an empty / whitespace-only value clears the override
   * back to the auto-generated default. No-op when the run id is
   * unknown.
   */
  setRunDisplayName: (runId: string, name: string) => void;

  /**
   * Set the per-run stroke colour override (Unit 20, v2.0). Pass
   * ``null`` or an empty string to clear back to the hash-derived
   * colour. Caller is responsible for validating the colour string
   * (the swatch picker rejects malformed hex inline). No-op when the
   * run id is unknown.
   */
  setRunColorOverride: (runId: string, color: string | null) => void;

  /**
   * Record the key listing of the case on a run that just started, so a later
   * comparison can build its results document. No-op when the run id is unknown.
   */
  setRunKeys: (runId: string, keys: KeyEntrySchema[]) => void;
  setOutOfStep: (runId: string, outOfStep: RunOutOfStep | 'asked' | null) => void;
}

// ---- internal helpers -----------------------------------------------------

/**
 * Grow a typed array to at least ``minCapacity``, doubling each step. The
 * current logical length is preserved; the new array's tail is uninitialized
 * (which is fine — callers always overwrite from index ``length`` upward).
 */
function growFloat64(arr: Float64Array, minCapacity: number): Float64Array {
  let cap = arr.length === 0 ? INITIAL_CAPACITY : arr.length;
  while (cap < minCapacity) cap *= 2;
  const next = new Float64Array(cap);
  next.set(arr);
  return next;
}

/**
 * Returns the byte size of a run's typed-array storage. The over-allocated
 * tail counts — that's the actual heap footprint, not the logical length.
 */
function runBytes(run: RunRecord): number {
  let bytes = run.t.byteLength;
  for (const name of Object.keys(run.columns)) {
    bytes += run.columns[name]!.byteLength;
  }
  return bytes;
}

/**
 * Total typed-array storage across all retained runs (over-allocated tails
 * counted — that's the actual heap footprint, not just logical length).
 */
function totalBytes(runs: Record<string, RunRecord>): number {
  let bytes = 0;
  for (const id of Object.keys(runs)) bytes += runBytes(runs[id]!);
  return bytes;
}

/**
 * Drop the leading ``dropRows`` rows of every column in a run, in place.
 * Returns a NEW ``RunRecord`` with shrunken arrays (typed arrays are
 * immutable in length, so this allocates fresh ones at exactly
 * ``seqCount - dropRows`` capacity to release the freed bytes back to the
 * GC).
 */
function evictHead(run: RunRecord, dropRows: number): RunRecord {
  const remaining = Math.max(0, run.seqCount - dropRows);
  const t = new Float64Array(remaining);
  t.set(run.t.subarray(dropRows, run.seqCount));
  const columns: Record<string, Float64Array> = {};
  for (const name of run.columnNames) {
    const col = run.columns[name]!;
    const next = new Float64Array(remaining);
    next.set(col.subarray(dropRows, run.seqCount));
    columns[name] = next;
  }
  return { ...run, t, columns, seqCount: remaining };
}

/**
 * Apply the cap-eviction policy after a fresh insert. Returns the next
 * runs map. Mutates nothing on the input. May set the active run's
 * ``connection`` to ``"lagged"`` when active-run eviction kicks in.
 */
function applyCapEviction(
  runs: Record<string, RunRecord>,
  budget: number,
  activeRunId: string | null,
): Record<string, RunRecord> {
  let total = totalBytes(runs);
  if (total <= budget) return runs;

  let next: Record<string, RunRecord> = { ...runs };

  // Step 1: drop completed runs' frames first (oldest first).
  // Insertion order in JS objects is preserved for string keys.
  const completed = Object.keys(next).filter(
    (id) => next[id]!.state !== 'starting' && next[id]!.state !== 'streaming' && id !== activeRunId,
  );
  for (const id of completed) {
    if (total <= budget) break;
    const dropped = next[id]!;
    delete next[id];
    total -= runBytes(dropped);
  }

  // Step 2: still over? Drop oldest 10 % of the active run's rows and
  // mark the run as ``"lagged"`` so the UI surfaces a toast.
  if (total > budget && activeRunId !== null && next[activeRunId]) {
    const active = next[activeRunId]!;
    const dropRows = Math.max(1, Math.floor(active.seqCount * ACTIVE_RUN_EVICT_FRACTION));
    const shrunk = evictHead(active, dropRows);
    next = { ...next, [activeRunId]: { ...shrunk, connection: 'lagged' } };
  }

  return next;
}

/**
 * Predicate: a run is "completed" for retention-policy purposes when
 * its lifecycle state has settled. ``starting`` / ``streaming`` runs
 * are still active and are NEVER evicted by the retention policy.
 */
function isCompletedState(state: RunState): boolean {
  return state === 'done' || state === 'error' || state === 'aborted';
}

/**
 * Apply the retention policy: drop the oldest completed runs until the
 * total retained count is ``<= retention``. The active run + any
 * starting/streaming runs are NEVER candidates for eviction; they
 * count toward the cap but can't be removed. A run the researcher
 * pinned to the overlay or gave a name is shielded the same way: they
 * are curating it (a "Baseline no fault" to compare later runs with),
 * and a cap that dropped it without a word would undo that. So the
 * eligible-for-eviction pool is "completed AND not active AND neither
 * pinned nor named" — we evict from this pool (oldest first, by
 * insertion order) until total <= retention. The memory budget
 * (``applyCapEviction``) still bounds what is held, whatever the pins.
 *
 * Insertion order = chronological order (preserved for string keys in
 * JS objects). Returns a NEW runs map; mutates nothing on the input.
 */
function applyRetentionPolicy(
  runs: Record<string, RunRecord>,
  retention: number,
  activeRunId: string | null,
  overlay: ReadonlySet<string>,
): Record<string, RunRecord> {
  const ids = Object.keys(runs);
  if (ids.length <= retention) return runs;
  // Walk in insertion order; collect completed runs (excluding the
  // active id even if it has settled — the active flag shields it —
  // and the ones the researcher pinned or named).
  const completedIds: string[] = [];
  for (const id of ids) {
    const r = runs[id]!;
    if (id === activeRunId) continue;
    if (!isCompletedState(r.state)) continue;
    if (overlay.has(id) || r.displayName !== undefined) continue;
    completedIds.push(id);
  }
  // We need to drop ``ids.length - retention`` runs total, but only
  // completed-non-active runs that are not pinned or named are eligible.
  // If there aren't enough eligible runs to bring the total down to the
  // cap, evict as many as we can — the remainder is unavoidable (e.g.,
  // 6 still-streaming runs with retention=5 would all stay).
  const dropTarget = ids.length - retention;
  const dropCount = Math.min(dropTarget, completedIds.length);
  if (dropCount === 0) return runs;
  const next = { ...runs };
  for (let i = 0; i < dropCount; i += 1) {
    delete next[completedIds[i]!];
  }
  return next;
}

/**
 * Filter the overlay set down to ids that actually exist in the runs
 * map. Returns the same set instance when no filtering occurred (so
 * downstream ``React.useMemo`` doesn't churn).
 */
function reconcileOverlay(
  overlay: ReadonlySet<string>,
  runs: Record<string, RunRecord>,
): ReadonlySet<string> {
  let stale: string[] | null = null;
  for (const id of overlay) {
    if (!runs[id]) {
      if (stale === null) stale = [];
      stale.push(id);
    }
  }
  if (stale === null) return overlay;
  const next = new Set(overlay);
  for (const id of stale) next.delete(id);
  return next;
}

// ---- store -----------------------------------------------------------------

export const useRunsStore = create<RunsState>((set, get) => ({
  runs: {},
  memoryBudgetBytes: DEFAULT_MEMORY_BUDGET_BYTES,
  activeRunId: null,
  overlayRunIds: new Set<string>(),
  runCount: 0,
  retentionLimit: DEFAULT_RETENTION_LIMIT,

  startRun: (payload) => {
    const { runId } = payload;
    const runCount = get().runCount + 1;
    const record = newRun(payload, runCount);
    // Apply retention AFTER inserting the new run + flipping the active
    // id so the previously-active run (which has just settled into the
    // "completed-non-active" pool) is correctly counted toward the
    // retention cap. The new run is shielded from eviction by passing
    // its id as ``activeRunId``. Still-streaming runs are never evicted
    // by retention regardless.
    const inserted = { ...get().runs, [runId]: record };
    const nextRuns = applyRetentionPolicy(
      inserted,
      get().retentionLimit,
      runId,
      get().overlayRunIds,
    );
    set({
      runs: nextRuns,
      activeRunId: runId,
      runCount,
      overlayRunIds: reconcileOverlay(get().overlayRunIds, nextRuns),
    });
  },

  addEndedRun: ({ samples, state, converged, message, outOfStep, shown, ...payload }) => {
    const { runId } = payload;
    const runCount = get().runCount + 1;
    const columnNames = Object.keys(samples.columns);
    const record: RunRecord = {
      ...newRun({ ...payload, columnNames }, runCount),
      t: samples.t,
      columns: samples.columns,
      seqCount: samples.t.length,
      tCurrent: samples.t.at(-1) ?? 0,
      state,
      converged,
      ...(message === undefined ? {} : { endMessage: message }),
      ...(outOfStep === undefined ? {} : { outOfStep }),
    };
    const activeRunId = shown ? runId : get().activeRunId;
    const overlay = shown ? get().overlayRunIds : new Set([...get().overlayRunIds, runId]);
    const kept = applyCapEviction(
      applyRetentionPolicy(
        { ...get().runs, [runId]: record },
        get().retentionLimit,
        activeRunId,
        overlay,
      ),
      get().memoryBudgetBytes,
      activeRunId,
    );
    set({ runs: kept, activeRunId, runCount, overlayRunIds: reconcileOverlay(overlay, kept) });
  },

  fillRun: (runId, { t, columns }) => {
    const cur = get().runs[runId];
    if (!cur) return;
    const filled: RunRecord = {
      ...cur,
      t,
      columns,
      columnNames: Object.keys(columns),
      seqCount: t.length,
      tCurrent: t.at(-1) ?? cur.tCurrent,
    };
    const kept = applyCapEviction(
      { ...get().runs, [runId]: filled },
      get().memoryBudgetBytes,
      runId,
    );
    set({ runs: kept, overlayRunIds: reconcileOverlay(get().overlayRunIds, kept) });
  },

  appendFrame: (runId, { t, columns }) => {
    const cur = get().runs[runId];
    if (!cur) {
      // Defensive: a frame arrived for a run we don't know about. Drop
      // and return — RunStream is responsible for warning at the call site.
      return;
    }
    const addedRows = t.length;
    if (addedRows === 0) return;
    const nextSeq = cur.seqCount + addedRows;

    // Grow ``t``.
    let nextT = cur.t;
    if (nextSeq > nextT.length) nextT = growFloat64(nextT, nextSeq);
    // ``set`` is the typed-array equivalent of memcpy. Free in V8.
    nextT.set(t, cur.seqCount);

    // Grow + copy each column. We iterate the ``cur.columnNames`` list (the
    // run's authoritative column set) — frames that include unknown
    // columns are simply ignored (forward-compat: a future schema field
    // that the runs store doesn't pre-allocate is still preserved on the
    // ``DecodedFrame`` and could be surfaced separately, but the runs
    // slice's columnar storage is fixed at start_tds time).
    const nextCols: Record<string, Float64Array> = { ...cur.columns };
    for (const name of cur.columnNames) {
      const incoming = columns[name];
      if (!incoming) continue;
      let arr = nextCols[name]!;
      if (nextSeq > arr.length) arr = growFloat64(arr, nextSeq);
      arr.set(incoming, cur.seqCount);
      nextCols[name] = arr;
    }

    // Latest t (last value of the t-column). For monotonic streams this
    // is also the maximum.
    const tCurrent = t[addedRows - 1] ?? cur.tCurrent;

    const updated: RunRecord = {
      ...cur,
      t: nextT,
      columns: nextCols,
      seqCount: nextSeq,
      tCurrent,
      state: cur.state === 'starting' ? 'streaming' : cur.state,
    };

    const nextRuns = applyCapEviction(
      { ...get().runs, [runId]: updated },
      get().memoryBudgetBytes,
      runId,
    );
    set({
      runs: nextRuns,
      overlayRunIds: reconcileOverlay(get().overlayRunIds, nextRuns),
    });
  },

  markRunDone: (runId, finalT, converged, message) => {
    const cur = get().runs[runId];
    if (!cur) return;
    // Apply retention policy on completion: the just-completed run now
    // counts toward the completed cap. Pass ``activeRunId`` so the
    // active run (which may be this same id) is shielded from eviction.
    const nextRuns = applyRetentionPolicy(
      {
        ...get().runs,
        [runId]: {
          ...cur,
          state: 'done',
          tCurrent: Math.max(cur.tCurrent, finalT),
          converged: converged ?? null,
          ...(message === undefined ? {} : { endMessage: message }),
        },
      },
      get().retentionLimit,
      get().activeRunId,
      get().overlayRunIds,
    );
    set({
      runs: nextRuns,
      overlayRunIds: reconcileOverlay(get().overlayRunIds, nextRuns),
    });
  },

  markRunError: (runId, reason) => {
    const cur = get().runs[runId];
    if (!cur) return;
    const nextRuns = applyRetentionPolicy(
      {
        ...get().runs,
        [runId]: { ...cur, state: 'error', errorReason: reason },
      },
      get().retentionLimit,
      get().activeRunId,
      get().overlayRunIds,
    );
    set({
      runs: nextRuns,
      overlayRunIds: reconcileOverlay(get().overlayRunIds, nextRuns),
    });
  },

  markRunAborted: (runId) => {
    const cur = get().runs[runId];
    if (!cur) return;
    const nextRuns = applyRetentionPolicy(
      {
        ...get().runs,
        [runId]: { ...cur, state: 'aborted' },
      },
      get().retentionLimit,
      get().activeRunId,
      get().overlayRunIds,
    );
    set({
      runs: nextRuns,
      overlayRunIds: reconcileOverlay(get().overlayRunIds, nextRuns),
    });
  },

  setRunConnection: (runId, status) => {
    const cur = get().runs[runId];
    if (!cur) return;
    set({
      runs: {
        ...get().runs,
        [runId]: { ...cur, connection: status },
      },
    });
  },

  setAbortedLocally: (runId, value) => {
    const cur = get().runs[runId];
    if (!cur) return;
    set({
      runs: {
        ...get().runs,
        [runId]: { ...cur, abortedLocally: value },
      },
    });
  },

  removeRun: (runId) => {
    const next = { ...get().runs };
    delete next[runId];
    const nextActive = get().activeRunId === runId ? null : get().activeRunId;
    set({
      runs: next,
      activeRunId: nextActive,
      overlayRunIds: reconcileOverlay(get().overlayRunIds, next),
    });
  },

  clearFinishedRuns: () => {
    const { runs, activeRunId } = get();
    const kept: Record<string, RunRecord> = {};
    for (const id of Object.keys(runs)) {
      const run = runs[id]!;
      if (id === activeRunId || !isCompletedState(run.state)) kept[id] = run;
    }
    if (Object.keys(kept).length === Object.keys(runs).length) return;
    set({
      runs: kept,
      overlayRunIds: reconcileOverlay(get().overlayRunIds, kept),
    });
  },

  clearRuns: () =>
    set({ runs: {}, activeRunId: null, overlayRunIds: new Set<string>(), runCount: 0 }),

  dropUnfinishedRuns: () => {
    const { runs } = get();
    const kept: Record<string, RunRecord> = {};
    for (const id of Object.keys(runs)) {
      const run = runs[id]!;
      if (isCompletedState(run.state)) kept[id] = run;
    }
    set({
      runs: kept,
      activeRunId: null,
      overlayRunIds: reconcileOverlay(get().overlayRunIds, kept),
    });
  },

  restoreRuns: ({ runs: restored, runCount, overlayRunIds, retentionLimit }) => {
    const current = get();
    const next: Record<string, RunRecord> = {};
    let highest = 0;
    for (const run of restored) {
      if (!isCompletedState(run.state) || current.runs[run.runId] !== undefined) continue;
      next[run.runId] = run;
      highest = Math.max(highest, run.ordinal ?? 0);
    }
    // The runs of this page load come after the ones it found.
    for (const id of Object.keys(current.runs)) next[id] = current.runs[id]!;
    const overlay = new Set(current.overlayRunIds);
    for (const id of overlayRunIds ?? []) {
      if (next[id] !== undefined) overlay.add(id);
    }
    const limit =
      retentionLimit !== undefined && Number.isFinite(retentionLimit)
        ? Math.max(1, Math.min(MAX_RETENTION_LIMIT, Math.floor(retentionLimit)))
        : current.retentionLimit;
    set({
      runs: next,
      runCount: Math.max(current.runCount, runCount ?? 0, highest),
      overlayRunIds: overlay,
      // A limit already changed on this page load is the newer wish.
      retentionLimit:
        current.retentionLimit === DEFAULT_RETENTION_LIMIT ? limit : current.retentionLimit,
    });
  },

  clearActiveRun: () => set({ activeRunId: null }),

  setOverlayRuns: (ids) => {
    const runs = get().runs;
    const next = new Set<string>();
    for (const id of ids) {
      if (runs[id]) next.add(id);
    }
    set({ overlayRunIds: next });
  },

  addOverlayRun: (runId) => {
    if (!get().runs[runId]) return;
    const next = new Set(get().overlayRunIds);
    next.add(runId);
    set({ overlayRunIds: next });
  },

  removeOverlayRun: (runId) => {
    if (!get().overlayRunIds.has(runId)) return;
    const next = new Set(get().overlayRunIds);
    next.delete(runId);
    set({ overlayRunIds: next });
  },

  setRetentionLimit: (n) => {
    const clamped = Math.max(1, Math.min(MAX_RETENTION_LIMIT, Math.floor(n)));
    if (clamped === get().retentionLimit) return;
    const nextRuns = applyRetentionPolicy(
      get().runs,
      clamped,
      get().activeRunId,
      get().overlayRunIds,
    );
    set({
      retentionLimit: clamped,
      runs: nextRuns,
      overlayRunIds: reconcileOverlay(get().overlayRunIds, nextRuns),
    });
  },

  setRunDisplayName: (runId, name) => {
    const cur = get().runs[runId];
    if (!cur) return;
    const trimmed = name.trim();
    // Skip the update when nothing is actually changing — keeps Zustand
    // subscribers from churning on no-op blur commits.
    const nextDisplayName = trimmed.length === 0 ? undefined : trimmed;
    if (cur.displayName === nextDisplayName) return;
    const nextRecord: RunRecord = { ...cur };
    if (nextDisplayName === undefined) delete nextRecord.displayName;
    else nextRecord.displayName = nextDisplayName;
    set({
      runs: {
        ...get().runs,
        [runId]: nextRecord,
      },
    });
  },

  setRunColorOverride: (runId, color) => {
    const cur = get().runs[runId];
    if (!cur) return;
    const next = color === null || color.trim().length === 0 ? undefined : color;
    if (cur.colorOverride === next) return;
    const nextRecord: RunRecord = { ...cur };
    if (next === undefined) delete nextRecord.colorOverride;
    else nextRecord.colorOverride = next;
    set({
      runs: {
        ...get().runs,
        [runId]: nextRecord,
      },
    });
  },

  setRunKeys: (runId, keys) => {
    const cur = get().runs[runId];
    if (!cur) return;
    set({
      runs: {
        ...get().runs,
        [runId]: { ...cur, keys },
      },
    });
  },

  setOutOfStep: (runId, outOfStep) => {
    const cur = get().runs[runId];
    if (cur) set({ runs: { ...get().runs, [runId]: { ...cur, outOfStep } } });
  },
}));

// Test-only: re-export internal helpers for the runs.test.ts assertions on
// growth / eviction math without exposing them as part of the public API.
export const __internal = {
  growFloat64,
  runBytes,
  totalBytes,
  evictHead,
  applyCapEviction,
  applyRetentionPolicy,
  reconcileOverlay,
  isCompletedState,
  INITIAL_CAPACITY,
  ACTIVE_RUN_EVICT_FRACTION,
};
