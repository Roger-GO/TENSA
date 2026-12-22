/**
 * The Run analysis dialog and the results of analyses run on chosen engines.
 *
 * One result is kept per analysis: running it again replaces it. A result
 * belongs to one session and one state of its case, so `stale` marks what an
 * edit made since has left behind, and closing the case clears everything.
 */
import { create } from 'zustand';
import type { AnalysisRoutine, RunAnalysisRequest, RunAnalysisResponse } from '@/api/analysisTypes';

export interface AnalysisRun {
  request: RunAnalysisRequest;
  response: RunAnalysisResponse;
  /** When the answer arrived, in ms since the epoch. */
  at: number;
  /** True once the case was edited after the run. */
  stale: boolean;
}

export interface AnalysesState {
  /** The analysis the dialog is open on, `'pick'` for none chosen yet, or null when closed. */
  dialog: AnalysisRoutine | 'pick' | null;
  openDialog: (routine?: AnalysisRoutine) => void;
  closeDialog: () => void;
  /** The engines last chosen for an analysis, which the dialog starts from. */
  engines: Partial<Record<AnalysisRoutine, string[]>>;
  setEngines: (routine: AnalysisRoutine, engines: string[]) => void;
  runs: Partial<Record<AnalysisRoutine, AnalysisRun>>;
  /** The analysis whose results the panel shows. */
  shown: AnalysisRoutine | null;
  show: (routine: AnalysisRoutine) => void;
  setRun: (request: RunAnalysisRequest, response: RunAnalysisResponse) => void;
  markStale: () => void;
  clear: () => void;
}

export const useAnalysesStore = create<AnalysesState>((set) => ({
  dialog: null,
  openDialog: (routine) => set({ dialog: routine ?? 'pick' }),
  closeDialog: () => set({ dialog: null }),
  engines: {},
  setEngines: (routine, engines) => set((s) => ({ engines: { ...s.engines, [routine]: engines } })),
  runs: {},
  shown: null,
  show: (routine) => set({ shown: routine }),
  setRun: (request, response) =>
    set((s) => ({
      runs: {
        ...s.runs,
        [request.routine]: { request, response, at: Date.now(), stale: false },
      },
      shown: request.routine,
    })),
  markStale: () =>
    set((s) => ({
      runs: Object.fromEntries(
        Object.entries(s.runs).map(([routine, run]) => [routine, { ...run, stale: true }]),
      ),
    })),
  clear: () => set({ runs: {}, shown: null }),
}));
