/**
 * Pick an analysis, wherever it is picked: the list, a command, a menu, a way out
 * of an error. The views of the session's own routines read which of them is
 * worked on from the analyze store, which is kept in step here.
 */
import type { AnalysisRoutine } from '@/api/analysisTypes';
import { useAnalysesStore } from '@/store/analyses';
import { ANALYZE_SUB_MODES, useAnalyzeStore } from '@/store/analyze';
import { useSessionStore } from '@/store/session';

export function selectRoutine(routine: AnalysisRoutine): void {
  useAnalysesStore.getState().setRoutine(routine);
  const mode = ANALYZE_SUB_MODES.find((entry) => entry === routine);
  if (mode !== undefined) useAnalyzeStore.getState().setSubMode(mode);
}

/** Open the Analysis tab on an analysis. */
export function openAnalysis(routine: AnalysisRoutine): void {
  selectRoutine(routine);
  useAnalysesStore.getState().openSetup();
}

/**
 * Open the Analysis tab on an analysis the open session is to run itself: its
 * engine is the one chosen, so the session's own form and Run are shown.
 */
export function openSessionAnalysis(routine: AnalysisRoutine): void {
  const engine = useSessionStore.getState().engine;
  if (engine !== null) useAnalysesStore.getState().setEngines(routine, [engine]);
  openAnalysis(routine);
}
