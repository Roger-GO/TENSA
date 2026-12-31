/**
 * The disturbances the session holds, against the list of the page. A run sends the whole
 * list, so what the session has of it from before is taken off first, or each would act
 * twice. Internal to the queries, so ``index.ts`` does not re-export it.
 */
import type { QueryClient } from '@tanstack/react-query';
import { andesClient, TIMEOUTS } from '@/api/client';
import type {
  AddDisturbancesResponse,
  DisturbanceSpec,
  ListDisturbancesResponse,
  SessionId,
  TopologySummary,
} from '@/api/types';
import { useAnalyzeStore } from '@/store/analyze';
import { useCaseStore } from '@/store/case';
import { useDisturbanceStore } from '@/store/disturbance';
import { queryKeys } from './keys';

const routeOf = (sessionId: SessionId) => `/sessions/${encodeURIComponent(sessionId)}/disturbances`;

/**
 * Put the disturbances the session holds on the page's list: what a snapshot restore or a
 * bundle import brought with it, which the user then sees, edits and deletes like the rest.
 */
export async function adoptDisturbances(sessionId: SessionId): Promise<void> {
  const held = await andesClient.get<ListDisturbancesResponse>(routeOf(sessionId), {
    timeoutMs: TIMEOUTS.workspace,
  });
  // The server tells each in the kinds of a study document, which are all the store holds.
  useDisturbanceStore.getState().adopt(held.neutral as unknown as DisturbanceSpec[]);
}

/** The same once the topology has been read, since the session answers one request at a time. */
export function adoptAfterTopologyRead(queryClient: QueryClient, sessionId: SessionId): void {
  useDisturbanceStore.setState({ committed: false, dirty: true, adopted: false });
  useDisturbanceStore.getState().setHeld(true);
  void queryClient
    .invalidateQueries({ queryKey: queryKeys.topology(sessionId) })
    .then(() => adoptDisturbances(sessionId))
    // Tried again before they are taken off (``takeOffDisturbances``).
    .catch(() => undefined);
}

/**
 * ``DELETE /sessions/{id}/disturbances`` where the session holds any: before a run posts the
 * list, and before the system is written to a file, which would hold them as events of the
 * case. What a snapshot or a bundle brought is put on the page's list first, so nothing is
 * lost. The case, its edits and its own events stay as they are.
 */
export async function takeOffDisturbances(
  queryClient: QueryClient,
  sessionId: SessionId,
): Promise<void> {
  const { held, adopted } = useDisturbanceStore.getState();
  if (!held) return;
  const topology = useCaseStore.getState().topology;
  const restored = (topology?.events ?? []).some((event) => event.source === 'restored');
  if (restored && !adopted) await adoptDisturbances(sessionId);
  await andesClient.delete(routeOf(sessionId), { timeoutMs: TIMEOUTS.workspace });
  useDisturbanceStore.getState().setHeld(false);
  // The engine's system is made again without them, and the measurements were of the one before.
  useAnalyzeStore.getState().dropSeMeasurements('run');
  if (topology === null || !restored) return;
  const without: TopologySummary = {
    ...topology,
    events: topology.events?.filter((event) => event.source !== 'restored'),
  };
  queryClient.setQueryData(queryKeys.topology(sessionId), without);
  useCaseStore.getState().setTopology(without);
}

/**
 * ``POST /sessions/{id}/disturbances``: the list as the session's own, for the next run in
 * whichever engine. A list of none posts nothing.
 */
export async function postDisturbances(
  sessionId: SessionId,
  specs: readonly DisturbanceSpec[],
): Promise<AddDisturbancesResponse | null> {
  if (specs.length === 0) return null;
  // Posted or posted in part, the session holds them until they are taken off.
  useDisturbanceStore.getState().setHeld(true);
  const answer = await andesClient.post<AddDisturbancesResponse>(routeOf(sessionId), {
    body: { disturbances: [...specs] },
    timeoutMs: TIMEOUTS.workspace,
  });
  useDisturbanceStore.getState().markCommitted();
  // The engine's system is made again with them: the measurements were of the one before.
  useAnalyzeStore.getState().dropSeMeasurements('run');
  return answer;
}

/** The session with the page's list and nothing of a run before: what a run starts from. */
export async function syncDisturbances(
  queryClient: QueryClient,
  sessionId: SessionId,
): Promise<void> {
  await takeOffDisturbances(queryClient, sessionId);
  const { disturbances } = useDisturbanceStore.getState();
  await postDisturbances(
    sessionId,
    disturbances.map((d) => d.spec),
  );
}
