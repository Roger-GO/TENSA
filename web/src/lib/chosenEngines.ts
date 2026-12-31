/**
 * The engines an analysis is set to run on.
 *
 * No session has an engine. An analysis runs on the engines last chosen for it
 * in the Analysis tab, and on one that can run it before any was chosen. The tab,
 * the run buttons, the requests and the commands all ask here, so they agree on it.
 */
import { useMemo } from 'react';
import type { AnalysisReadiness, AnalysisRoutine } from '@/api/analysisTypes';
import type { EngineList, PflowRunRequest } from '@/api/types';
import { startingEngines, unmetNeeds, withoutWaiting } from '@/components/analyses/options';
import { enginesWithOp } from '@/lib/engines';
import { useAnalysesStore, type AnalysesState } from '@/store/analyses';
import { useSessionStore } from '@/store/session';

type Choice = Pick<AnalysesState, 'engines' | 'carried' | 'answered'>;

/** The names the server takes; the page has them from its list. */
type EngineName = NonNullable<PflowRunRequest['engine']>;

const NOTHING_WAITS: ReadonlyMap<string, string> = new Map();

/** The engines here that have a routine of their own for `routine`, in the server's order. */
export function enginesWithRoutine(
  engines: EngineList | null | undefined,
  routine: string,
): string[] {
  return (engines?.engines ?? [])
    .filter((entry) => entry.available && entry.routines.includes(routine))
    .map((entry) => entry.name);
}

/**
 * The engines `routine` is set to. `analysis` is its row in the server's list, which says
 * what an engine lacks here; without it the list of engines says who has the routine.
 */
export function chosenEnginesFrom(
  routine: AnalysisRoutine,
  analysis: AnalysisReadiness | null,
  engines: EngineList | null | undefined,
  { engines: chosen, carried, answered }: Choice,
): string[] {
  const waiting = analysis === null ? NOTHING_WAITS : unmetNeeds(analysis);
  const remembered = chosen[routine];
  return startingEngines(
    analysis?.engines ??
      enginesWithRoutine(engines, routine).map((engine) => ({ engine, available: true })),
    carried.includes(routine) ? withoutWaiting(remembered, waiting) : remembered,
    answered.engines,
    (engines?.engines ?? []).filter((entry) => entry.slow_start).map((entry) => entry.name),
    waiting,
  );
}

const listedAs = (listed: readonly AnalysisReadiness[] | null, routine: AnalysisRoutine) =>
  listed?.find((entry) => entry.routine === routine) ?? null;

/** The engines `routine` is set to run on; `analysis` where the caller has its row at hand. */
export function useChosenEngines(routine: AnalysisRoutine, analysis?: AnalysisReadiness): string[] {
  const engines = useSessionStore((s) => s.engines);
  const listed = useAnalysesStore((s) => listedAs(s.listed, routine));
  const chosen = useAnalysesStore((s) => s.engines);
  const carried = useAnalysesStore((s) => s.carried);
  const answered = useAnalysesStore((s) => s.answered);
  const row = analysis ?? listed;
  return useMemo(
    () => chosenEnginesFrom(routine, row, engines, { engines: chosen, carried, answered }),
    [routine, row, engines, chosen, carried, answered],
  );
}

/** `useChosenEngines` at the moment of the call, for a request or a command. */
export function chosenEnginesNow(routine: AnalysisRoutine): string[] {
  const state = useAnalysesStore.getState();
  return chosenEnginesFrom(
    routine,
    listedAs(state.listed, routine),
    useSessionStore.getState().engines,
    state,
  );
}

/**
 * The engine whose own routine a run goes to: the one chosen, where only one is and it has
 * the routine. Null for several engines, or one that has the analysis only as a study.
 */
export function runEngineOf(
  routine: string,
  chosen: readonly string[],
  engines: EngineList | null | undefined,
): string | null {
  const [engine] = chosen;
  if (engine === undefined || chosen.length > 1) return null;
  return enginesWithRoutine(engines, routine).includes(engine) ? engine : null;
}

export function useRunEngine(routine: AnalysisRoutine): string | null {
  const chosen = useChosenEngines(routine);
  const engines = useSessionStore((s) => s.engines);
  return runEngineOf(routine, chosen, engines);
}

export function runEngineNow(routine: AnalysisRoutine): string | null {
  return runEngineOf(routine, chosenEnginesNow(routine), useSessionStore.getState().engines);
}

/**
 * Whether a run of `routine` goes to the form that is drawn from the list of options: several
 * engines are chosen, or one that has no routine of its own for it. False where none is chosen.
 */
export function runsAsStudy(
  routine: AnalysisRoutine,
  chosen: readonly string[],
  engines: EngineList | null | undefined,
): boolean {
  return chosen.length > 0 && runEngineOf(routine, chosen, engines) === null;
}

/** The field that names the engine of a run, or none before the engines are known. */
export function engineField(engine: string | null): { engine?: EngineName } {
  return engine === null ? {} : { engine: engine as EngineName };
}

/**
 * The engine that is to do `op`: the first of the chosen ones that has it, and any that has
 * it where none of them does. Null when no engine here has it.
 */
export function engineForOp(
  engines: EngineList | null | undefined,
  chosen: readonly string[],
  op: string,
): string | null {
  const able = enginesWithOp(engines, op);
  return chosen.find((engine) => able.includes(engine)) ?? able[0] ?? null;
}

export function engineForOpNow(routine: AnalysisRoutine, op: string): string | null {
  return engineForOp(useSessionStore.getState().engines, chosenEnginesNow(routine), op);
}
