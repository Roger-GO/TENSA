/**
 * What a time-domain run can record and command: the ANDES variables and the
 * controllers' devices of the loaded case. Both are refused with a 409 while a run
 * streams, and asked for again until it ends.
 */
import { useQuery } from '@tanstack/react-query';
import type { UseQueryResult } from '@tanstack/react-query';
import { andesClient, TIMEOUTS } from '@/api/client';
import type { DaeVariableList, TdsControllerCatalogue } from '@/api/types';
import { engineField, useRunEngine } from '@/lib/chosenEngines';
import { useCaseStore } from '@/store/case';
import { BUSY_QUICK_TRIES, BUSY_READ, isSessionBusy } from './busyRead';
import { useReadableSession } from './caseReady';
import { queryKeys } from './keys';

/**
 * Whether a list read with ``BUSY_READ`` is being kept from its caller by
 * something that holds the session, which after the quick tries is a run. The
 * first refusals say nothing yet: another list asked for in the same moment
 * is the usual reason, and that one is over before a message could be read.
 */
export function isWaitingForSession(
  list: Pick<
    UseQueryResult<unknown, Error>,
    'isError' | 'error' | 'failureReason' | 'failureCount'
  >,
): boolean {
  // A fetch that was given up with nobody left to wait for it ends as an error.
  if (list.isError) return isSessionBusy(list.error);
  return isSessionBusy(list.failureReason) && list.failureCount > BUSY_QUICK_TRIES;
}

/**
 * `GET /sessions/{id}/dae-variables`: one page of the ANDES variables of the
 * loaded case that a TDS run can record, the ones whose names hold every word
 * of ``q``. Reads the models' own definitions, so it needs no run and does not
 * close the case to disturbances. Disabled without a session or a case; with no
 * ``q`` it lists the first ``limit`` variables.
 *
 * The session is busy while a run streams, so asking then is refused with a 409:
 * the caller shows that as a message (``isWaitingForSession``) and the list
 * comes back once the run ends (see ``BUSY_READ``).
 */
export function useDaeVariables(q: string, limit: number): UseQueryResult<DaeVariableList, Error> {
  const sessionId = useReadableSession();
  const selection = useCaseStore((s) => s.selection);
  const engine = useRunEngine('tds');
  const enabled = sessionId !== null && selection !== null;
  // A blank system has no file; its list is still its own.
  const casePath = selection?.primaryPath ?? 'blank';
  return useQuery({
    queryKey: enabled
      ? [...queryKeys.daeVariables(sessionId, casePath, q, limit), engine]
      : ['dae-variables', 'noop'],
    enabled,
    // What is loaded can change under the same case path (an element added or
    // deleted), so a list a few seconds old is the most to rely on.
    staleTime: 5_000,
    ...BUSY_READ,
    queryFn: async () => {
      if (!sessionId) throw new Error('useDaeVariables enabled without a session');
      return await andesClient.get<DaeVariableList>(
        `/sessions/${encodeURIComponent(sessionId)}/dae-variables`,
        {
          query: {
            limit: String(limit),
            ...(q.trim() === '' ? {} : { q: q.trim() }),
            ...engineField(engine),
          },
          timeoutMs: TIMEOUTS.topology,
        },
      );
    },
  });
}

/**
 * `GET /sessions/{id}/tds/controllers`: the kinds of controller a TDS run takes
 * and the devices of the loaded case they can command (batteries and other
 * distributed generation), each with its limit and the ANDES variables that
 * show a controller at work on it. Needs no run and does not close the case to
 * disturbances. Disabled without a session or a case.
 *
 * Refused with a 409 while a run streams, as the variable list is, and asked
 * for again the same way (``BUSY_READ``).
 */
export function useTdsControllers(): UseQueryResult<TdsControllerCatalogue, Error> {
  const sessionId = useReadableSession();
  const selection = useCaseStore((s) => s.selection);
  const engine = useRunEngine('tds');
  // The batteries the element builder adds are in the topology's controllers.
  const devices = useCaseStore((s) => s.topology?.controllers?.length ?? 0);
  const enabled = sessionId !== null && selection !== null;
  const casePath = selection?.primaryPath ?? 'blank';
  return useQuery({
    queryKey: enabled
      ? [...queryKeys.tdsControllers(sessionId, casePath, devices), engine]
      : ['tds-controllers', 'noop'],
    enabled,
    // A battery added in the meantime is a device to list: do not rely on an
    // old answer for long.
    staleTime: 5_000,
    ...BUSY_READ,
    queryFn: async () => {
      if (!sessionId) throw new Error('useTdsControllers enabled without a session');
      return await andesClient.get<TdsControllerCatalogue>(
        `/sessions/${encodeURIComponent(sessionId)}/tds/controllers`,
        { query: engineField(engine), timeoutMs: TIMEOUTS.topology },
      );
    },
  });
}
