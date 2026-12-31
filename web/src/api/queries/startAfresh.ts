/**
 * Taking back what a run left in the session, so that the next one starts at 0 s from the
 * case as it stands. Internal to the queries (``useStartAfresh``, ``useSaveCase`` and the two
 * that bring a system with disturbances of its own), so ``index.ts`` does not re-export it.
 */
import type { QueryClient } from '@tanstack/react-query';
import { andesClient, TIMEOUTS } from '@/api/client';
import type { ListDisturbancesResponse, SessionId, TopologySummary } from '@/api/types';
import { useAnalyzeStore } from '@/store/analyze';
import { useCaseStore } from '@/store/case';
import { useDisturbanceStore } from '@/store/disturbance';
import { queryKeys } from './keys';

/** The disturbances the session holds: posted to it, or brought by a snapshot or a bundle. */
async function heldDisturbances(
  sessionId: SessionId,
): Promise<ListDisturbancesResponse['disturbances']> {
  const held = await andesClient.get<ListDisturbancesResponse>(
    `/sessions/${encodeURIComponent(sessionId)}/disturbances`,
    { timeoutMs: TIMEOUTS.workspace },
  );
  return held.disturbances;
}

/**
 * Put the disturbances the session holds on the page's list: what a snapshot restore or a
 * bundle import brought with it, which the user then sees, edits and deletes like the rest.
 */
export async function adoptDisturbances(sessionId: SessionId): Promise<void> {
  useDisturbanceStore.getState().adopt(await heldDisturbances(sessionId));
}

/** The same once the topology has been read, since the session answers one request at a time. */
export function adoptAfterTopologyRead(queryClient: QueryClient, sessionId: SessionId): void {
  useDisturbanceStore.setState({ committed: false, dirty: true, adopted: false });
  useDisturbanceStore.getState().setLeftovers(true);
  void queryClient
    .invalidateQueries({ queryKey: queryKeys.topology(sessionId) })
    .then(() => adoptDisturbances(sessionId))
    // Tried again before the next run (``startAfresh``).
    .catch(() => undefined);
}

/**
 * ``POST /sessions/{id}/reload?keep_edits=true`` where a run, or a disturbance posted for one,
 * left something in the session: the case as it stands, with every edit made since it was
 * opened, without the disturbances the session holds and without the state the last run left.
 *
 * The case is the one it was, so nothing is recorded in the edit journal and no result is
 * marked as being of another case. The disturbances a snapshot or a bundle brought go with
 * the rest, so they are put on the page's list first.
 */
export async function startAfresh(queryClient: QueryClient, sessionId: SessionId): Promise<void> {
  const { leftovers, adopted } = useDisturbanceStore.getState();
  const topology = useCaseStore.getState().topology;
  if (!leftovers && topology?.state !== 'committed') return;
  if (!adopted && (topology?.events ?? []).some((event) => event.source === 'restored')) {
    await adoptDisturbances(sessionId);
  }
  const data = await andesClient.post<TopologySummary>(
    `/sessions/${encodeURIComponent(sessionId)}/reload`,
    { query: { keep_edits: 'true' }, body: {}, timeoutMs: TIMEOUTS.caseLoad },
  );
  useDisturbanceStore.getState().setLeftovers(false);
  // The session built its system again, and the measurements were of the one before.
  useAnalyzeStore.getState().setSeMeasurementsCount(null);
  queryClient.setQueryData(queryKeys.topology(sessionId), data);
  useCaseStore.getState().setTopology(data);
}

/**
 * Take the disturbances of a run off the session before its system is written to a file, which
 * would hold them as events of the case: the server refuses that over the open file, and a
 * copy would differ by whether a run was made before it. The page's list keeps them.
 */
export async function withoutRunDisturbances(
  queryClient: QueryClient,
  sessionId: SessionId,
): Promise<void> {
  if (!useDisturbanceStore.getState().leftovers) return;
  if ((await heldDisturbances(sessionId)).length > 0) await startAfresh(queryClient, sessionId);
}
