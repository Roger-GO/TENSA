/**
 * Whether a run goes without the models its engine does not have, as it was last chosen.
 *
 * The server says of a case what an engine cannot run and which option lets it run all the
 * same (`settled_by` of a need). Until that is turned on, or another engine chosen, the run
 * is held. Apart from the form that asks it (`components/analyses/SettledNeeds`), because
 * the Run button of the first screen reads it.
 */
import type { AnalysisMissing, AnalysisReadiness, AnalysisRoutine } from '@/api/analysisTypes';
import { chosenEnginesNow, useChosenEngines } from '@/lib/chosenEngines';
import { useAnalysesStore, type AnalysesState } from '@/store/analyses';

export const LEAVE_OUT_UNSUPPORTED = 'leave_out_unsupported';

/** What was chosen for `engine`, for the request of the run. */
export function leavesOutUnsupportedNow(routine: AnalysisRoutine, engine: string | null): boolean {
  const drafts = useAnalysesStore.getState().forms[routine]?.engineOptions;
  return engine !== null && drafts?.[engine]?.[LEAVE_OUT_UNSUPPORTED] === true;
}

/** What `engine` cannot run of the case and an option of it settles. */
export function settledNeeds(analysis: AnalysisReadiness, engine: string): AnalysisMissing[] {
  return analysis.conditional.filter(
    (need) =>
      need.settled_by !== '' && (need.engines.length === 0 || need.engines.includes(engine)),
  );
}

/** Whether one of the engines a run goes to waits for such an option. */
function isHeld(
  { listed, forms }: Pick<AnalysesState, 'listed' | 'forms'>,
  routine: AnalysisRoutine,
  chosen: readonly string[],
): boolean {
  const analysis = listed?.find((entry) => entry.routine === routine);
  if (analysis === undefined) return false;
  const drafts = forms[routine]?.engineOptions;
  return chosen.some((engine) =>
    settledNeeds(analysis, engine).some((need) => drafts?.[engine]?.[need.settled_by] !== true),
  );
}

export function useWaitsForChoice(routine: AnalysisRoutine): boolean {
  const chosen = useChosenEngines(routine);
  return useAnalysesStore((s) => isHeld(s, routine, chosen));
}

export function waitsForChoiceNow(routine: AnalysisRoutine): boolean {
  return isHeld(useAnalysesStore.getState(), routine, chosenEnginesNow(routine));
}

/** Why the run is held, where its button is. */
export const CHOICE_FIRST = 'Leave out the models its engine lacks, or choose another engine.';
