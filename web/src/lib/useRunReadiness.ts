/**
 * useRunReadiness — central Run-button gating hook (v2.0 polish, Unit 4).
 *
 * Every "Run X" button in the app (PF, TDS, EIG, CPF, SE, Sweep) needs to
 * answer the same two questions:
 *
 *   1. Is the prerequisite state present? (case loaded, session live,
 *      measurements for a state estimation, ...).
 *   2. If not, *why* — so we can surface a tooltip instead of a silent
 *      grey button (R20 of the v2.0 plan: every disabled control must
 *      explain itself).
 *
 * No answer is about a run that came before: every routine runs on the case
 * as it stands, whatever ran on it, and the ones that start from a power flow
 * solve it themselves when it is not solved.
 *
 * This hook is the single source of truth for those answers. All Run
 * buttons consume it and render a Tooltip and the reason as a line.
 *
 * Reasons map (per the plan):
 *
 *   - "Loading <file>…"                                   — a case load is in flight
 *   - "No case loaded."                                   — case.selection === null
 *   - "Connecting to the server…"                         — sessionId === null
 *   - "Wait for the time-domain run to finish, or stop it." — any other routine meanwhile
 *   - "Sweep <id> in progress (<n>/<total>); wait or
 *      abort."                                            — any routine while sweep is running
 *   - "Leave out the models its engine lacks, or …"      — an engine lacks models of the case
 *   - "Generate measurements first."                      — SE without measurement set
 *
 * Plan-divergence: the plan also lists a "Case is dirty; commit edits
 * first" reason. Today there is no real "case dirty" flag wired to any
 * Run button (TDS auto-commits its disturbances on click; PF/EIG/CPF/SE
 * don't consume the disturbance list at all). That reason is left out
 * of the hook for now — when a future unit adds a real "uncommitted
 * topology edits" gate it can land here next to the other reasons.
 */
import { enginesWithRoutine } from '@/lib/chosenEngines';
import { CHOICE_FIRST, useWaitsForChoice, waitsForChoiceNow } from '@/lib/leaveOutUnsupported';
import { midSentence } from '@/lib/midSentence';
import { isMachine, motorsOf } from '@/lib/modelGroups';
import type { EngineList } from '@/api/types';
import { useAnalysesStore } from '@/store/analyses';
import { useAnalyzeStore } from '@/store/analyze';
import { useCaseStore } from '@/store/case';
import { useSessionStore } from '@/store/session';
import { useSweepStore } from '@/store/sweep';
import { useRunsStore } from '@/store/runs';
import { hasRunUnderWay, TDS_UNDER_WAY } from '@/lib/runUnderWay';

/**
 * The set of routines that own a Run button. Each value matches the
 * ``data-testid`` family of the corresponding button so call-sites and
 * tests can refer to a single string.
 */
export type RunRoutine = 'pflow' | 'tds' | 'eig' | 'cpf' | 'se' | 'sweep';

export interface RunReadiness {
  /** True when the routine can be invoked right now. */
  ready: boolean;
  /**
   * Human-readable reason the routine can't run, or ``null`` when ready.
   * Used as the tooltip text on the disabled button. Wording matches
   * the plan's reasons map verbatim so the same string can be asserted
   * across consuming-component tests.
   */
  disabledReason: string | null;
}

/** Display label for a routine, for the sentences below. */
function routineLabel(routine: RunRoutine): string {
  switch (routine) {
    case 'pflow':
      return 'power flow';
    case 'tds':
      return 'TDS';
    case 'eig':
      return 'EIG';
    case 'cpf':
      return 'CPF';
    case 'se':
      return 'SE';
    case 'sweep':
      return 'Sweep';
  }
}

/**
 * Routines that require dynamic-model data (controllers / rotor models) to
 * run at all (R18, Unit 24). Time-domain simulation integrates the dynamic
 * DAE and eigenvalue analysis linearises it — neither is defined for a
 * static-only case. CPF and SE are static analyses (continuation power flow
 * and state estimation over the power-flow model), so they are deliberately
 * NOT gated here — gating them would wrongly block valid runs.
 */
const DYNAMIC_REQUIRED: ReadonlySet<RunRoutine> = new Set(['tds', 'eig']);

/**
 * Whether a system has dynamic-model data: a synchronous machine of any model,
 * which has states of its own, a controller (exciter, governor, PSS, converter)
 * or a motor. A system whose only dynamic model is a machine or a motor is
 * dynamic too.
 */
export function hasDynamicModels(
  topology: NonNullable<ReturnType<typeof useCaseStore.getState>['topology']>,
): boolean {
  return (
    (topology.generators ?? []).some(isMachine) ||
    (topology.controllers ?? []).length > 0 ||
    motorsOf(topology).length > 0
  );
}

/** How a routine is named for the user where no engine here has it. */
const ROUTINE_NAME: Partial<Record<RunRoutine, string>> = {
  pflow: 'Power flow',
  tds: 'Time-domain simulation',
  eig: 'Eigenvalue analysis',
  cpf: 'Continuation power flow',
  se: 'State estimation',
};

/** The analyses that run on chosen engines. A sweep runs its own power flows. */
const ENGINE_GATED: ReadonlySet<RunRoutine> = new Set(['pflow', 'tds', 'eig', 'cpf', 'se']);

/**
 * What the readiness of a routine is worked out from: the slices of the stores
 * `useRunReadiness` subscribes to, which `runReadinessNow` reads once.
 */
interface ReadinessInputs {
  selection: ReturnType<typeof useCaseStore.getState>['selection'];
  loadingPath: string | null;
  sessionId: string | null;
  seMeasurementsCount: number | null;
  /** A time-domain run is starting or streaming, which holds the session until it ends. */
  tdsRunning: boolean;
  activeSweepId: string | null;
  sweeps: ReturnType<typeof useSweepStore.getState>['sweeps'];
  topology: ReturnType<typeof useCaseStore.getState>['topology'];
  /** The engines list the session store mirrors, or null while it is not loaded. */
  engines: EngineList | null;
  /** The engines the user chose for the routine, or undefined before any was. */
  chosen: readonly string[] | undefined;
  /** One of its engines lacks models of the case, and nothing says yet to go without them. */
  waitsForChoice: boolean;
  measuresFirst?: boolean;
}

/**
 * Compute the readiness of a Run button.
 *
 * The hook subscribes to the minimum slice of each store it needs so
 * unrelated state changes don't trigger consumer re-renders. The
 * answer is derived synchronously, with no effects and no mutations.
 */
export function useRunReadiness(routine: RunRoutine): RunReadiness {
  const selection = useCaseStore((s) => s.selection);
  const loadingPath = useCaseStore((s) => s.loadingPath);
  const sessionId = useSessionStore((s) => s.sessionId);
  const seMeasurementsCount = useAnalyzeStore((s) => s.seMeasurementsCount);
  const tdsRunning = useRunsStore(hasRunUnderWay);
  const activeSweepId = useSweepStore((s) => s.activeSweepId);
  const sweeps = useSweepStore((s) => s.sweeps);
  // Store mirror of the topology query (kept in sync by `setTopology`), so the
  // readiness hook stays a pure store reader — no query side effects.
  const topology = useCaseStore((s) => s.topology);
  const chosen = useAnalysesStore((s) => (routine === 'sweep' ? undefined : s.engines[routine]));
  // Store mirror of the engines query (kept in sync by `useEnginesSync`), so
  // the readiness hook stays a pure store reader — no query side effects.
  const engines = useSessionStore((s) => s.engines);
  // A sweep runs its own power flows, and no power flow waits for a dynamic model.
  const waitsForChoice = useWaitsForChoice(routine === 'sweep' ? 'pflow' : routine);

  return readinessFrom(routine, {
    selection,
    loadingPath,
    sessionId,
    seMeasurementsCount,
    tdsRunning,
    activeSweepId,
    sweeps,
    topology,
    engines,
    chosen,
    waitsForChoice,
  });
}

/**
 * The readiness of a routine as the stores have it at the moment of the call,
 * for a command that starts a run (the Run menu, the palette, Ctrl/Cmd+Enter):
 * it asks when it is chosen, where a button asks at every render. `measuresFirst` is for a
 * state estimation that makes its measurements before it runs, and so needs none.
 */
export function runReadinessNow(routine: RunRoutine, measuresFirst = false): RunReadiness {
  const caseState = useCaseStore.getState();
  const analyze = useAnalyzeStore.getState();
  const sweep = useSweepStore.getState();
  return readinessFrom(routine, {
    selection: caseState.selection,
    loadingPath: caseState.loadingPath,
    sessionId: useSessionStore.getState().sessionId,
    seMeasurementsCount: analyze.seMeasurementsCount,
    tdsRunning: hasRunUnderWay(useRunsStore.getState()),
    activeSweepId: sweep.activeSweepId,
    sweeps: sweep.sweeps,
    topology: caseState.topology,
    // The store mirror of the engines list; a command must not start a fetch.
    engines: useSessionStore.getState().engines,
    chosen: routine === 'sweep' ? undefined : useAnalysesStore.getState().engines[routine],
    waitsForChoice: waitsForChoiceNow(routine === 'sweep' ? 'pflow' : routine),
    measuresFirst,
  });
}

function readinessFrom(routine: RunRoutine, inputs: ReadinessInputs): RunReadiness {
  const {
    selection,
    loadingPath,
    sessionId,
    seMeasurementsCount,
    tdsRunning,
    activeSweepId,
    sweeps,
    topology,
    engines,
    chosen,
    waitsForChoice,
    measuresFirst = false,
  } = inputs;

  // Order matters: the most fundamental gate (no case) shadows every
  // subsequent reason, then session, then routine-specific
  // prerequisites. This mirrors how a user thinks about the workflow
  // — "you can't run anything without a case" is a more useful tooltip
  // than "Generate measurements first" when there's no case in the first place.

  // A slow load (the first load of a case generates code for its models)
  // leaves ``selection`` null until it lands; say so instead of "No case".
  // With another case already open it also holds every run back: the session
  // is busy and the results on screen belong to the case being replaced.
  if (loadingPath !== null) {
    return blocked(`Loading ${loadingPath}…`);
  }
  if (selection === null) {
    return blocked('No case loaded.');
  }
  if (sessionId === null) {
    return blocked('Connecting to the server…');
  }

  // Sweep-in-progress shadows every other run: the substrate holds a
  // session-scoped lock for the duration of the sweep, so any other
  // POST would 409. Surface the active sweep id + progress so the
  // user knows what they're waiting on.
  if (activeSweepId !== null) {
    const sweep = sweeps[activeSweepId];
    const progress = sweep === undefined ? '' : ` (${sweep.iterations.length}/${sweep.total})`;
    return blocked(`Sweep ${activeSweepId} in progress${progress}; wait for it or stop it.`);
  }

  // Engine gate: a routine needs an engine here that has it, and one chosen for it. It does
  // not apply while the engines list is not loaded.
  if (engines !== null && ENGINE_GATED.has(routine)) {
    if (chosen === undefined && enginesWithRoutine(engines, routine).length === 0) {
      return blocked(`No engine here runs ${midSentence(ROUTINE_NAME[routine] ?? '')}.`);
    }
    if (chosen !== undefined && chosen.length === 0) {
      return blocked('Choose an engine for it first.');
    }
  }

  // Dynamic-content prerequisite (R18): TDS/EIG need dynamic-model data
  // (`hasDynamicModels`). Only fires once the topology has resolved; while
  // loading, fall through so the button isn't flicker-disabled.
  if (DYNAMIC_REQUIRED.has(routine) && topology !== null && !hasDynamicModels(topology)) {
    return blocked(
      `${routineLabel(routine)} requires dynamic-model data. Load a .dyr addfile (or add a synchronous machine) to enable.`,
    );
  }

  if (waitsForChoice) return blocked(CHOICE_FIRST);

  // A time-domain run holds the session while it streams. The run button itself is
  // the way to stop it, so it stays as it is.
  if (tdsRunning && routine !== 'tds') {
    return blocked(TDS_UNDER_WAY);
  }

  // SE needs a measurement set (the user clicked Generate Measurements).
  if (routine === 'se' && !measuresFirst) {
    if (seMeasurementsCount === null || seMeasurementsCount === 0) {
      return blocked('Generate measurements first.');
    }
  }

  return { ready: true, disabledReason: null };
}

function blocked(reason: string): RunReadiness {
  return { ready: false, disabledReason: reason };
}
