/**
 * What a run that is under way holds up. The session answers one request at a time, so
 * nothing of the case can be changed, and no other routine started, until the run ends.
 * Once it has ended everything can be: no run leaves the case locked.
 */
import { usePflowStore } from '@/store/pflow';
import { useRunsStore, type RunsState } from '@/store/runs';

export const PFLOW_UNDER_WAY = 'Wait for the power flow to finish.';
export const TDS_UNDER_WAY = 'Wait for the time-domain run to finish, or stop it.';

/** Whether a time-domain run is starting or streaming. */
export function hasRunUnderWay(state: RunsState): boolean {
  return Object.values(state.runs).some((r) => r.state === 'starting' || r.state === 'streaming');
}

/** Why the case cannot be changed at the moment, or `null` when it can. */
export function useRunUnderWay(): string | null {
  const pflow = usePflowStore((s) => s.isRunning);
  const tds = useRunsStore(hasRunUnderWay);
  return tds ? TDS_UNDER_WAY : pflow ? PFLOW_UNDER_WAY : null;
}
