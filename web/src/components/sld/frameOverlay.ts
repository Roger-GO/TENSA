/**
 * The TDS-frame-driven half of the SLD overlay: the single rAF loop that
 * turns the active run's streamed frames into the per-bus animation
 * overlay, and the two pure helpers it ticks with (`pickFrameIdx`,
 * `getFrameBusOverlay`).
 *
 * Split out of `overlay.ts` so the App root (the hook's only caller) does
 * not pull the per-element PF helpers (`loading.ts`, `qLimit.ts`) into the
 * first load; the diagram, which uses those, is a lazy chunk already.
 * `overlay.ts` re-exports everything moved here, so no other importer
 * changes.
 */
import { useEffect } from 'react';
import { useQueryClient, type QueryClient } from '@tanstack/react-query';
import type { TopologySummary } from '@/api/types';
import { queryKeys } from '@/api/queries';
import { useRunsStore, type RunRecord } from '@/store/runs';
import { useSessionStore } from '@/store/session';
import { findClosestFrameIdx, parseColumnName, usePlotStore } from '@/store/plot';
import { useAnimationStore, type BusOverlayMap } from '@/store/animation';
import { assessVoltage, busIdxByKey, busLimitsByIdx, type VoltageLimits } from './voltage';

/**
 * Pure helper: pick the frame index a streaming overlay should read
 * for the given run + scrub state.
 *
 * - ``scrubT === null`` → live mode: latest frame index (``seqCount - 1``).
 *   Returns ``-1`` when the run has zero frames yet.
 * - ``scrubT !== null`` → scrub mode: nearest frame at or before scrubT.
 *   Returns ``-1`` when ``scrubT < t[0]``.
 *
 * Edge case: ``scrubT > t_max`` (user seeked past the buffered range,
 * common when scrubbing during a still-streaming run that hasn't
 * reached the requested ``tf`` yet) → returns the last buffered frame.
 * ``findClosestFrameIdx`` already handles this branch.
 */
export function pickFrameIdx(run: RunRecord, scrubT: number | null): number {
  if (run.seqCount <= 0) return -1;
  if (scrubT === null) return run.seqCount - 1;
  return findClosestFrameIdx(run.t, run.seqCount, scrubT);
}

/** A bus-voltage column of a run: its bus and the key into ``run.columns``. */
interface BusVoltageColumn {
  /** Null in a run kept from before, whose columns name the idx. */
  busKey: string | null;
  busIdx: string;
  name: string;
}

/**
 * The bus-voltage columns found in a run's column-name list, keyed by the
 * list itself. A run keeps the same ``columnNames`` array for its whole
 * life (frames never touch it), so each list is parsed once and the rAF
 * loop does not re-run the column-name regexes on every tick (1208 names
 * on the WECC case, of which only the buses matter). The store never
 * mutates a list, and the ``WeakMap`` drops the entry along with the run.
 */
const busVoltageColumnsByNames = new WeakMap<readonly string[], readonly BusVoltageColumn[]>();

function busVoltageColumns(columnNames: readonly string[]): readonly BusVoltageColumn[] {
  let columns = busVoltageColumnsByNames.get(columnNames);
  if (columns === undefined) {
    const found: BusVoltageColumn[] = [];
    for (const name of columnNames) {
      const parsed = parseColumnName(name);
      // The bus_v group now carries BOTH voltage (field 'v') and angle
      // (field 'a') columns per bus. Only the voltage magnitude drives bus
      // coloring — skip the angle column, or it would overwrite the band
      // classification depending on column iteration order.
      if (!parsed || parsed.group !== 'bus_v' || parsed.field !== 'v') continue;
      found.push({ busKey: parsed.neutral?.key ?? null, busIdx: parsed.elementIdx, name });
    }
    columns = found;
    busVoltageColumnsByNames.set(columnNames, columns);
  }
  return columns;
}

/**
 * Pure helper: extract the per-bus overlay slot for one frame index.
 *
 * Walks the run's bus voltages (found once per run, see ``busVoltageColumns``),
 * takes each to its bus by ``topology`` and classifies it against that bus's
 * limits (a bus with none gets the 0.95 / 1.05 pu default). Generator
 * / line columns are skipped (they don't drive bus coloring).
 *
 * Returns an empty map when ``frameIdx < 0`` (no buffered frame yet) so
 * callers can use a single ``map.size === 0`` check to distinguish "no
 * data" from "data, all neutral".
 *
 * Pure / synchronous / no React — testable directly.
 */
export function getFrameBusOverlay(
  run: RunRecord,
  frameIdx: number,
  topology?: TopologySummary,
): BusOverlayMap {
  if (frameIdx < 0) return new Map();
  const limits: ReadonlyMap<string, VoltageLimits> | undefined =
    topology === undefined ? undefined : busLimitsByIdx(topology);
  const idxOf = topology === undefined ? undefined : busIdxByKey(topology);
  const out = new Map<
    string,
    {
      band: 'success' | 'warning' | 'danger' | 'neutral';
      side: 'low' | 'high' | null;
      voltage: number;
    }
  >();
  // Defensive: a frame index past the logical length would read into the
  // over-allocated tail (which contains zeros). The runs-slice append loop
  // keeps every tracked column's logical length in lockstep with
  // ``seqCount``, so this branch is mainly for paranoia.
  if (frameIdx >= run.seqCount) return out;
  for (const { busKey, busIdx: named, name } of busVoltageColumns(run.columnNames)) {
    const busIdx = (busKey === null ? undefined : idxOf?.get(busKey)) ?? named;
    const col = run.columns[name];
    if (!col) continue;
    const v = col[frameIdx]!;
    const { band, side } = assessVoltage(v, limits?.get(busIdx));
    out.set(busIdx, { band, side, voltage: v });
  }
  return out;
}

/**
 * Decide whether a run should drive the streaming overlay at all. The
 * overlay is active for ``starting`` + ``streaming`` runs (frames may
 * still be flowing in) and for any run that's been scrubbed (``scrubT``
 * is non-null — even a finished run is "active" for scrubbing).
 *
 * For ``done`` / ``error`` / ``aborted`` runs with no scrub set, we
 * stop ticking and clear the overlay so BusNode falls back to its PF
 * coloring (and the rAF loop has nothing to drive). The plan calls
 * this out explicitly: "no point animating a finished run unless
 * scrubbing, in which case scrubT drives it directly without rAF".
 */
function isOverlayActive(state: RunRecord['state'], scrubT: number | null): boolean {
  if (state === 'starting' || state === 'streaming') return true;
  if (scrubT !== null) return true;
  return false;
}

/** The topology the query cache holds; ``undefined`` until it has been fetched. */
function cachedTopology(queryClient: QueryClient): TopologySummary | undefined {
  const sessionId = useSessionStore.getState().sessionId;
  if (sessionId === null) return undefined;
  return queryClient.getQueryData<TopologySummary>(queryKeys.topology(sessionId));
}

/**
 * Single rAF loop driving the SLD streaming overlay for the active run.
 *
 * Mounted ONCE at the App root (alongside ``useSessionRecovery``). The
 * loop runs at the browser's native rAF cadence — typically 60 Hz, so
 * each tick reads the *latest* frame from the runs slice and pushes the
 * derived bus map into the animation slice. If frames arrive faster
 * than rAF (TDS streams can hit 1 kHz with batched frames), intermediate
 * frames are skipped — animation IS the latest state, not every state,
 * which matches the plan's "decoupled from frame rate" requirement.
 *
 * The loop is self-gating:
 *
 * - When there's no active run, no rAF is scheduled.
 * - When the active run is ``done`` / ``error`` / ``aborted`` AND not
 *   being scrubbed, the loop tears down (one final overlay write
 *   reflecting the last frame is left in place — no, wait, we CLEAR
 *   the overlay so BusNode reverts to the PF-result path).
 * - When the active run id changes, the previous run's overlay is
 *   cleared so a stale band doesn't linger on a screen showing a fresh
 *   run.
 *
 * Test-friendliness: the loop reads runs / plot state via
 * ``getState()`` (not React subscriptions) so the rAF callback isn't a
 * stale closure of the values at effect-mount. Identical pattern to
 * the ScrubControl's playback loop.
 */
export function useSldFrameOverlay(): void {
  // Read in the tick, not subscribed to: the limits change only when the
  // topology does, and a re-render of the App root is not worth that.
  const queryClient = useQueryClient();
  // We re-run the effect (cancel + re-arm the rAF loop) on the two
  // edges that actually matter:
  //
  // - Active run id flip → previous run's overlay must be cleared,
  //   new run's overlay starts fresh.
  // - Active run state flip → so the "finished + not scrubbed → stop
  //   ticking" branch fires when a run completes.
  //
  // Scrub-time changes are NOT a dependency. The rAF callback re-reads
  // ``scrubByRun`` via ``getState()`` on every tick, so a scrub change
  // is picked up within ~16 ms without restarting the loop. Restarting
  // on every pointermove during a drag would cancel + re-issue rAF
  // dozens of times a second.
  //
  // The "scrubbed-finished run still animates" case is also handled
  // by the in-tick read: when the user starts scrubbing a finished
  // run, ``scrubByRun[runId]`` flips from null to a number — the
  // current tick (or the first tick after the next state change)
  // sees the non-null scrub and keeps ticking. If the loop is already
  // torn down (run finished without ever being scrubbed), see the
  // ``useEffect`` below the main one for the kick-start path.
  const activeRunId = useRunsStore((s) => s.activeRunId);
  const activeRunState = useRunsStore((s) =>
    s.activeRunId ? (s.runs[s.activeRunId]?.state ?? null) : null,
  );
  // Track scrubT separately as a "should we re-arm" trigger: the
  // null ↔ non-null transition is the only one that matters (a finished
  // run that wasn't being scrubbed should kick the loop back on when
  // the user grabs the scrub cursor for the first time).
  const scrubIsNull = usePlotStore((s) =>
    activeRunId ? (s.scrubByRun[activeRunId] ?? null) === null : true,
  );

  useEffect(() => {
    if (!activeRunId) return undefined;

    let raf = 0;
    let cancelled = false;

    const tick = () => {
      if (cancelled) return;
      const run = useRunsStore.getState().runs[activeRunId];
      if (!run) {
        // Run was reset out from under us — bail.
        useAnimationStore.getState().clearOverlayForRun(activeRunId);
        return;
      }
      const liveScrub = usePlotStore.getState().scrubByRun[activeRunId] ?? null;
      if (!isOverlayActive(run.state, liveScrub)) {
        // Finished + not scrubbed → tear down the overlay so BusNode
        // returns to the PF-result coloring path. Don't reschedule.
        useAnimationStore.getState().clearOverlayForRun(activeRunId);
        return;
      }
      const frameIdx = pickFrameIdx(run, liveScrub);
      const overlay = getFrameBusOverlay(run, frameIdx, cachedTopology(queryClient));
      useAnimationStore.getState().setBusOverlayForRun(activeRunId, overlay);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);

    return () => {
      cancelled = true;
      if (raf !== 0) cancelAnimationFrame(raf);
      // Clear the active run's overlay on cleanup so a switch to
      // another run doesn't leave the previous run's bands rendered
      // until the next tick lands.
      useAnimationStore.getState().clearOverlayForRun(activeRunId);
    };
  }, [activeRunId, activeRunState, scrubIsNull, queryClient]);
}
