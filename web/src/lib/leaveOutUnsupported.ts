/**
 * Whether a run goes without the models its engine does not have, as it was last chosen.
 * Apart from the form that asks it (`components/analyses/LeaveOutUnsupported`), because the
 * Run button of the first screen reads it.
 */
import type { AnalysisRoutine } from '@/api/analysisTypes';
import { useAnalysesStore } from '@/store/analyses';

export const LEAVE_OUT_UNSUPPORTED = 'leave_out_unsupported';

/** What was chosen for `engine`, for the request of the run. */
export function leavesOutUnsupportedNow(routine: AnalysisRoutine, engine: string | null): boolean {
  const drafts = useAnalysesStore.getState().forms[routine]?.engineOptions;
  return engine !== null && drafts?.[engine]?.[LEAVE_OUT_UNSUPPORTED] === true;
}
