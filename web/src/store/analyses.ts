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
  RunAnalysisRequest,
  RunAnalysisResponse,
} from '@/api/analysisTypes';
import type { OptionDraft } from '@/components/analyses/options';
import { useLayoutStore } from '@/store/layout';

export interface AnalysisRun {
  request: RunAnalysisRequest;
  response: RunAnalysisResponse;
  /**
   * The analysis as the server listed it: its label and what each column and
   * curve of its answer is. Null when the list had not arrived.
   */
  analysis: AnalysisReadiness | null;
  /** When the answer arrived, in ms since the epoch. */
  at: number;
  /** True once the case was edited after the run. */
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

/** An analysis that is running, or the error its last run ended in. */
export type AnalysisActivity =
  { state: 'running'; engines: string[] } | { state: 'failed'; error: Error };

export interface AnalysesState {
  /** The analysis picked in the Analysis tab. */
  routine: AnalysisRoutine;
  setRoutine: (routine: AnalysisRoutine) => void;
  /** Open the Analysis tab, on `routine` when one is named. */
  openSetup: (routine?: AnalysisRoutine) => void;
  /** The engines last chosen for an analysis, which the tab starts from. */
  engines: Partial<Record<AnalysisRoutine, string[]>>;
  setEngines: (routine: AnalysisRoutine, engines: string[]) => void;
  forms: Partial<Record<AnalysisRoutine, AnalysisForm>>;
  setForm: (routine: AnalysisRoutine, change: Partial<AnalysisForm>) => void;
  activity: Partial<Record<AnalysisRoutine, AnalysisActivity>>;
  setActivity: (routine: AnalysisRoutine, activity: AnalysisActivity | undefined) => void;
  runs: Partial<Record<AnalysisRoutine, AnalysisRun>>;
  /** The analysis whose results the panel shows. */
  shown: AnalysisRoutine | null;
  show: (routine: AnalysisRoutine) => void;
  setRun: (
    request: RunAnalysisRequest,
    response: RunAnalysisResponse,
    analysis?: AnalysisReadiness | null,
  ) => void;
  markStale: () => void;
  clear: () => void;
}

export const useAnalysesStore = create<AnalysesState>((set) => ({
  routine: 'pflow',
  setRoutine: (routine) => set({ routine }),
  openSetup: (routine) => {
    if (routine !== undefined) set({ routine });
    useLayoutStore.getState().showRightSidebarTab('analysis');
  },
  engines: {},
  setEngines: (routine, engines) => set((s) => ({ engines: { ...s.engines, [routine]: engines } })),
  forms: {},
  setForm: (routine, change) =>
    set((s) => ({
      forms: { ...s.forms, [routine]: { ...(s.forms[routine] ?? EMPTY_FORM), ...change } },
    })),
  activity: {},
  setActivity: (routine, activity) =>
    set((s) => ({ activity: { ...s.activity, [routine]: activity } })),
  runs: {},
  shown: null,
  show: (routine) => set({ shown: routine }),
  setRun: (request, response, analysis = null) =>
    set((s) => ({
      runs: {
        ...s.runs,
        [request.routine]: { request, response, analysis, at: Date.now(), stale: false },
      },
      shown: request.routine,
    })),
  markStale: () =>
    set((s) => ({
      runs: Object.fromEntries(
        Object.entries(s.runs).flatMap(([routine, run]) =>
          run === undefined ? [] : [[routine, { ...run, stale: true }]],
        ),
      ),
    })),
  clear: () => set({ runs: {}, shown: null, forms: {}, activity: {} }),
}));
