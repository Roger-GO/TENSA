/**
 * The analysis being set up in the right sidebar and the results of analyses run
 * on chosen engines.
 *
 * One result is kept per analysis: running it again replaces it. A result
 * belongs to one session and one state of its case, so `stale` marks what an
 * edit made since has left behind, and closing the case clears everything.
 *
 * What was typed in a form is kept per analysis too, so looking at another one
 * loses nothing. It goes with the case, whose elements it may name; the engines
 * chosen for an analysis stay for the next case.
 */
import { create } from 'zustand';
import type {
  AnalysisReadiness,
  AnalysisRoutine,
  AnalysisSoFar,
  RunAnalysisRequest,
  RunAnalysisResponse,
} from '@/api/analysisTypes';
import type { OptionDraft } from '@/components/analyses/options';
import { useLayoutStore } from '@/store/layout';
import { sameCase, useStaleResultsStore, type CaseChanges } from '@/store/staleResults';

export interface AnalysisRun {
  /** Tells this run from another of the same analysis. */
  id: number;
  request: RunAnalysisRequest;
  response: RunAnalysisResponse;
  /**
   * The analysis as the server listed it: its label and what each column and
   * curve of its answer is. Null when the list had not arrived.
   */
  analysis: AnalysisReadiness | null;
  /** The engines that have not answered yet, of a run that is still going. */
  waiting: string[];
  /** When the answer arrived, in ms since the epoch. */
  at: number;
  /** The changes the case had when the run began (`store/staleResults.ts`). */
  madeOn?: CaseChanges;
  /** True while the case is another than the one the run was made on. */
  stale: boolean;
}

/** What was typed for one analysis. An option that is not here is as it came. */
export interface AnalysisForm {
  options: Record<string, OptionDraft | undefined>;
  /** By engine: the options only that engine takes. */
  engineOptions: Record<string, Record<string, OptionDraft | undefined>>;
  loadModel: RunAnalysisRequest['load_model'];
  /** The text of each tolerance that was changed. */
  tolerances: Record<string, string>;
  /** Whether the events the case itself sets act in a run on chosen engines. */
  caseEvents: boolean;
}

export const EMPTY_FORM: AnalysisForm = {
  options: {},
  engineOptions: {},
  loadModel: null,
  tolerances: {},
  caseEvents: true,
};

export interface RunningAnalysis {
  state: 'running';
  /** Tells this run from another of the same analysis. */
  id: number;
  engines: string[];
  /** Of those, the ones that have not answered in this session: they start first. */
  starting: string[];
  /** In ms since the epoch. */
  startedAt: number;
  /** As for the result it will be. */
  madeOn?: CaseChanges;
  stale: boolean;
  /** True once the server took the user's stop. */
  stopped: boolean;
}

/**
 * An analysis that is running, the error its last run ended in, or a run that was
 * stopped before any engine answered, which leaves the result before it in place.
 */
export type AnalysisActivity =
  RunningAnalysis | { state: 'failed'; error: Error } | { state: 'stopped' };

/** The `category` of an engine's problem when it is that the user stopped the run. */
export const STOPPED = 'Stopped';

/**
 * The answer of a run that was stopped. The server ends the engines still at work, and
 * each answers with whatever error that gave it, which says nothing of the case. What an
 * engine refused by itself (a status under 500) stays as it is.
 */
function afterStop(response: RunAnalysisResponse): RunAnalysisResponse {
  return {
    ...response,
    outcomes: response.outcomes.map((outcome) =>
      outcome.ran || (outcome.problem !== null && (outcome.problem.status ?? 500) < 500)
        ? outcome
        : {
            ...outcome,
            problem: {
              status: 499,
              category: STOPPED,
              detail: 'The run was stopped before this engine answered.',
              recovery: null,
            },
          },
    ),
  };
}

let lastRunId = 0;

/** What was done to the open case so far, which a run that begins now is made on. */
const caseNow = (): CaseChanges => useStaleResultsStore.getState().changes;

/** The case a run is of, handed on from the run under way to its result. */
const madeAs = ({ madeOn, stale }: RunningAnalysis) => ({ madeOn, stale });

/**
 * `runs` with the answer of one of them, and what the panel shows: a run opens on its
 * first answer, and what comes of it after that leaves the panel where the user has it.
 */
function withRun(
  state: Pick<AnalysesState, 'runs' | 'shown'>,
  run: Omit<AnalysisRun, 'at'>,
): Pick<AnalysesState, 'runs' | 'shown'> {
  const { routine } = run.request;
  return {
    runs: { ...state.runs, [routine]: { ...run, at: Date.now() } },
    shown: state.runs[routine]?.id === run.id ? state.shown : routine,
  };
}

export interface AnalysesState {
  /** The analysis picked in the Analysis tab. */
  routine: AnalysisRoutine;
  setRoutine: (routine: AnalysisRoutine) => void;
  /** Open the Analysis tab, on `routine` when one is named. */
  openSetup: (routine?: AnalysisRoutine) => void;
  /** Whether the list of analyses is open over the setup, which another tab does not change. */
  listOpen: boolean;
  setListOpen: (open: boolean) => void;
  /**
   * The analyses of the open case as the server lists them, which the Analysis tab reads.
   * Kept here for what starts a run without the tab: a command and a request.
   */
  listed: readonly AnalysisReadiness[] | null;
  setListed: (listed: readonly AnalysisReadiness[] | null) => void;
  /** The engines last chosen for an analysis, which the tab starts from. */
  engines: Partial<Record<AnalysisRoutine, string[]>>;
  /** The analyses whose engines were chosen on a case that was open before this one. */
  carried: readonly AnalysisRoutine[];
  setEngines: (routine: AnalysisRoutine, engines: string[]) => void;
  forms: Partial<Record<AnalysisRoutine, AnalysisForm>>;
  setForm: (routine: AnalysisRoutine, change: Partial<AnalysisForm>) => void;
  /**
   * What is typed into the places the analyses wait for (`placeId`), and not in the case yet.
   * A value two analyses wait for is typed once.
   */
  fills: Readonly<Record<string, string>>;
  setFills: (change: Readonly<Record<string, string>>) => void;
  activity: Partial<Record<AnalysisRoutine, AnalysisActivity>>;
  /** A run was sent off. Answers the id its end is told with. */
  begin: (request: RunAnalysisRequest, sessionId: string | null) => number;
  /** The server took the stop of the run of an analysis. */
  stopped: (routine: AnalysisRoutine) => void;
  /** What run `id` has while engines are still at work, unless it is no longer going. */
  soFar: (
    id: number,
    request: RunAnalysisRequest,
    answer: AnalysisSoFar,
    analysis?: AnalysisReadiness | null,
  ) => void;
  /**
   * The run `id` ended, in an answer or an error. One that is no longer the run of its
   * analysis (the case was closed, the session replaced) changes nothing.
   */
  end: (
    id: number,
    request: RunAnalysisRequest,
    result: RunAnalysisResponse | Error,
    analysis?: AnalysisReadiness | null,
  ) => void;
  /** The engines that have answered in a session, which are started by now. */
  answered: { sessionId: string | null; engines: string[] };
  runs: Partial<Record<AnalysisRoutine, AnalysisRun>>;
  /** The analysis whose results the panel shows. */
  shown: AnalysisRoutine | null;
  show: (routine: AnalysisRoutine) => void;
  setRun: (
    request: RunAnalysisRequest,
    response: RunAnalysisResponse,
    analysis?: AnalysisReadiness | null,
  ) => void;
  /** The case changed: say of each run whether it is of the case as it is now. */
  followCase: () => void;
  clear: () => void;
}

export const useAnalysesStore = create<AnalysesState>((set, get) => ({
  routine: 'pflow',
  setRoutine: (routine) => set({ routine }),
  openSetup: (routine) => {
    if (routine !== undefined) set({ routine });
    useLayoutStore.getState().showRightSidebarTab('analysis');
  },
  listOpen: true,
  setListOpen: (listOpen) => set({ listOpen }),
  listed: null,
  setListed: (listed) => set({ listed }),
  engines: {},
  carried: [],
  setEngines: (routine, engines) =>
    set((s) => ({
      engines: { ...s.engines, [routine]: engines },
      carried: s.carried.filter((one) => one !== routine),
    })),
  forms: {},
  setForm: (routine, change) =>
    set((s) => ({
      forms: { ...s.forms, [routine]: { ...(s.forms[routine] ?? EMPTY_FORM), ...change } },
    })),
  fills: {},
  setFills: (change) => set((s) => ({ fills: { ...s.fills, ...change } })),
  activity: {},
  begin: (request, sessionId) => {
    lastRunId += 1;
    const id = lastRunId;
    set((s) => {
      const answered = s.answered.sessionId === sessionId ? s.answered.engines : [];
      const running: RunningAnalysis = {
        state: 'running',
        id,
        engines: request.engines,
        starting: request.engines.filter((engine) => !answered.includes(engine)),
        startedAt: Date.now(),
        madeOn: caseNow(),
        stale: false,
        stopped: false,
      };
      return {
        answered: { sessionId, engines: answered },
        activity: { ...s.activity, [request.routine]: running },
      };
    });
    return id;
  },
  stopped: (routine) =>
    set((s) => {
      const activity = s.activity[routine];
      return activity?.state === 'running'
        ? { activity: { ...s.activity, [routine]: { ...activity, stopped: true } } }
        : s;
    }),
  soFar: (id, request, { waiting, ...response }, analysis = null) =>
    set((s) => {
      const running = s.activity[request.routine];
      if (running?.state !== 'running' || running.id !== id) return s;
      // One that was stopped says how each engine ended when all of it is there.
      if (running.stopped || response.outcomes.length === 0) return s;
      return withRun(s, { ...madeAs(running), id, request, response, analysis, waiting });
    }),
  end: (id, request, answer, analysis = null) => {
    const { routine } = request;
    const running = get().activity[routine];
    if (running?.state !== 'running' || running.id !== id) return;
    if (answer instanceof Error) {
      set((s) => ({
        activity: {
          ...s.activity,
          [routine]: running.stopped ? { state: 'stopped' } : { state: 'failed', error: answer },
        },
        // Nothing more comes of what it had.
        runs: Object.fromEntries(
          Object.entries(s.runs).map(([name, run]) => [
            name,
            run?.id === id ? { ...run, waiting: [] } : run,
          ]),
        ),
      }));
      return;
    }
    const result = running.stopped ? afterStop(answer) : answer;
    const ended = result.outcomes
      .filter((outcome) => outcome.problem?.category === STOPPED)
      .map((outcome) => outcome.engine);
    const nothing = ended.length > 0 && ended.length === result.outcomes.length;
    set((s) => ({
      activity: { ...s.activity, [routine]: nothing ? { state: 'stopped' } : undefined },
      answered: {
        ...s.answered,
        engines: [
          ...new Set([
            // An engine that was stopped is started again for its next run.
            ...s.answered.engines.filter((engine) => !ended.includes(engine)),
            ...result.outcomes.filter((outcome) => outcome.ran).map((outcome) => outcome.engine),
          ]),
        ],
      },
    }));
    if (nothing) return;
    set((s) =>
      withRun(s, {
        ...madeAs(running),
        id,
        request,
        response: result,
        analysis,
        waiting: [],
      }),
    );
  },
  answered: { sessionId: null, engines: [] },
  runs: {},
  shown: null,
  show: (routine) => set({ shown: routine }),
  setRun: (request, response, analysis = null) => {
    lastRunId += 1;
    const id = lastRunId;
    const made = { madeOn: caseNow(), stale: false };
    set((s) => withRun(s, { ...made, id, request, response, analysis, waiting: [] }));
  },
  followCase: () => {
    const now = caseNow();
    const isStale = (madeOn: CaseChanges | undefined) =>
      madeOn === undefined || !sameCase(madeOn, now);
    set((s) => ({
      runs: Object.fromEntries(
        Object.entries(s.runs).flatMap(([routine, run]) =>
          run === undefined ? [] : [[routine, { ...run, stale: isStale(run.madeOn) }]],
        ),
      ),
      activity: Object.fromEntries(
        Object.entries(s.activity).map(([routine, activity]) => [
          routine,
          activity?.state === 'running'
            ? { ...activity, stale: isStale(activity.madeOn) }
            : activity,
        ]),
      ),
    }));
  },
  clear: () =>
    set((s) => ({
      listed: null,
      runs: {},
      shown: null,
      forms: {},
      fills: {},
      activity: {},
      carried: Object.keys(s.engines) as AnalysisRoutine[],
    })),
}));
