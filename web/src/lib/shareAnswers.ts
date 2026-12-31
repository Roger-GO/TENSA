/**
 * The answers of a run on chosen engines, put where those of a run on one engine are: a power
 * flow on the diagram and in the tables, the modes in the Eigenvalues tab, a time-domain run
 * in the plot. The first engine that answers is shown and the others are kept beside it, for
 * the person to pick from (`components/results/ResultSource.tsx`). Where none has an answer,
 * the Analyses tab opens, which says why.
 *
 * Its own chunk: nothing on the first screen has such an answer.
 */
import type { AnalysisOutcome } from '@/api/analysisTypes';
import { parseRunId, type EigResult, type PflowResult } from '@/api/types';
import { elementNamesOf } from '@/lib/elementNames';
import { withUnitNames } from '@/lib/outOfStep';
import { aboutOf, recordKeys, runAboutNow } from '@/lib/runAbout';
import { endOfRun } from '@/lib/runEnd';
import { HAS_OWN_PLACE, markShared } from '@/lib/sharedAnswers';
import { useAnalysesStore, type AnalysisRun } from '@/store/analyses';
import { useAnalyzeStore } from '@/store/analyze';
import { useCaseStore } from '@/store/case';
import { useLayoutStore } from '@/store/layout';
import { usePflowStore } from '@/store/pflow';
import { usePflowHistoryStore } from '@/store/pflowHistory';
import { seriesName } from '@/store/plot';
import { useRunsStore, type AppendFramePayload } from '@/store/runs';
import { useSessionStore } from '@/store/session';

/** By analysis: the run its answers were last taken of, and the engines taken. */
const taken = new Map<string, { id: number; engines: Set<string>; told: boolean }>();

function sharePflow(result: PflowResult, first: boolean): void {
  const solved = markShared({ ...result, run_id: parseRunId(result.run_id) });
  if (first) usePflowStore.getState().setLastRun(solved);
  else usePflowStore.getState().keep(solved);
  usePflowHistoryStore.getState().record(solved, {
    caseName: runAboutNow().caseName ?? 'New system',
    names: elementNamesOf(useCaseStore.getState().topology ?? undefined),
  });
}

function shareEig(result: EigResult, first: boolean): void {
  if (first) useAnalyzeStore.getState().setEigResult(markShared(result));
  else useAnalyzeStore.getState().keepEig(markShared(result));
}

/** The series of a results document, by the names a streamed run has them under. */
export function samplesOf(document: NonNullable<AnalysisOutcome['document']>): AppendFramePayload {
  const columns: Record<string, Float64Array> = {};
  // Every series of a run is on the times of its steps.
  const t = Float64Array.from(document.series?.[0]?.t ?? []);
  for (const { quantity, of, t: times, y } of document.series ?? []) {
    if (y.length !== t.length || times[0] !== t[0] || times.at(-1) !== t.at(-1)) continue;
    columns[seriesName(quantity, of)] = Float64Array.from(y, (value) => value ?? NaN);
  }
  return { t, columns };
}

function shareTds(outcome: AnalysisOutcome, run: AnalysisRun, first: boolean): boolean {
  if (outcome.document === null) return false;
  const samples = samplesOf(outcome.document);
  if (samples.t.length === 0) return false;
  const runId = `analysis-${run.at.toString(36)}-${outcome.engine}`;
  const asked = run.request.options?.['t_end'];
  const completed = outcome.document.status === 'completed';
  const apart = outcome.out_of_step ?? null;
  useRunsStore.getState().addEndedRun({
    ...aboutOf(run.id),
    runId,
    engine: outcome.engine,
    tf: typeof asked === 'number' ? asked : samples.t.at(-1)!,
    samples,
    state: 'done',
    converged: completed,
    outOfStep: apart === null ? null : withUnitNames(apart),
    // An engine says first why it ended early.
    ...(completed || apart !== null || outcome.notes[0] === undefined
      ? {}
      : { message: outcome.notes[0] }),
    shown: first,
  });
  const { sessionId } = useSessionStore.getState();
  if (sessionId !== null) recordKeys(sessionId, runId);
  if (first) useLayoutStore.getState().showResultsTab('plot');
  const ended = useRunsStore.getState().runs[runId];
  const end =
    first && ended !== undefined ? endOfRun(ended, useCaseStore.getState().topology) : null;
  if (end !== null) usePflowStore.getState().setLastRun(end);
  return true;
}

/** Put one answer in its place; false where there is nothing to show of it. */
function share(outcome: AnalysisOutcome, run: AnalysisRun, first: boolean): boolean {
  const { routine } = run.request;
  if (routine === 'tds') return shareTds(outcome, run, first);
  if (outcome.result === null || outcome.result === undefined) return false;
  if (routine === 'pflow') sharePflow(outcome.result as unknown as PflowResult, first);
  else if (routine === 'eig') shareEig(outcome.result as unknown as EigResult, first);
  else return false;
  return true;
}

/** Take the answers that have come and were not taken yet. One of another case is left. */
export function shareAnswers(): void {
  for (const [routine, run] of Object.entries(useAnalysesStore.getState().runs)) {
    if (run === undefined || run.stale) continue;
    let of = taken.get(routine);
    if (of?.id !== run.id) {
      of = { id: run.id, engines: new Set(), told: false };
      taken.set(routine, of);
    }
    for (const outcome of run.response.outcomes) {
      if (of.engines.has(outcome.engine)) continue;
      if (share(outcome, run, of.engines.size === 0)) of.engines.add(outcome.engine);
    }
    if (of.told || of.engines.size > 0 || run.waiting.length > 0) continue;
    of.told = true;
    if (HAS_OWN_PLACE.has(routine)) useLayoutStore.getState().showResultsTab('engines');
  }
}
