/**
 * The time-domain run's lifecycle around the stream (commit the disturbances, check
 * the initialisation, abort) and the two requests on a run's signals that hold no session.
 */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import type { UseMutationResult } from '@tanstack/react-query';
import { andesClient, TIMEOUTS } from '@/api/client';
import type {
  AbortResponse,
  AddDisturbancesResponse,
  ComtradeExportRequest,
  DisturbanceSpec,
  ResponseMetricsRequest,
  ResponseMetricsResponse,
  SessionId,
  TdsInitRequest,
  TdsInitResult,
} from '@/api/types';
import { engineField, engineForOpNow } from '@/lib/chosenEngines';
import { startingPowerFlow } from '@/lib/startingPowerFlow';
import { useRunsStore } from '@/store/runs';
import { isBusyRefusal } from '@/api/replayJournal';
import { queryKeys } from './keys';
import { failJob, reconcileJobSuccess, registerJob } from './jobGlue';
import { postDisturbances, takeOffDisturbances } from './heldDisturbances';

export interface CommitDisturbancesVars {
  sessionId: SessionId;
  /** At least one: the server refuses an empty list. */
  disturbances: readonly DisturbanceSpec[];
}

/**
 * ``POST /sessions/{id}/disturbances`` ahead of a time-domain run, as a job of its own. A 422
 * names the disturbance the case has no element for, which the caller shows.
 */
export function useCommitDisturbances(): UseMutationResult<
  AddDisturbancesResponse | null,
  Error,
  CommitDisturbancesVars
> {
  return useMutation({
    mutationFn: ({ sessionId, disturbances }: CommitDisturbancesVars) =>
      postDisturbances(sessionId, disturbances),
    onMutate: ({ disturbances }) => ({
      jobId: registerJob('disturbance-commit', { count: disturbances.length }),
    }),
    onSuccess: (data, _vars, ctx) => {
      if (ctx) reconcileJobSuccess(ctx.jobId, data);
    },
    onError: (err, _vars, ctx) => {
      if (ctx) failJob(ctx.jobId, err);
    },
  });
}

/**
 * ``POST /sessions/{id}/abort`` (Unit 1b endpoint). Signals the worker to
 * cooperatively halt the active TDS run at the next ``callpert`` tick.
 * The actual stream end is asynchronous — the WS emits the terminal
 * ``done`` message with ``final_t < tf`` once the integration loop exits.
 *
 * On a successful HTTP response, the active run's ``abortedLocally`` flag
 * is set to true so the runs slice can distinguish user-initiated abort
 * from numerical instability when the eventual ``done`` arrives (see Unit
 * 7's state-inference rules).
 */
export function useAbortRun(): UseMutationResult<AbortResponse, Error, SessionId> {
  return useMutation({
    mutationFn: async (sessionId: SessionId) => {
      return await andesClient.post<AbortResponse>(
        `/sessions/${encodeURIComponent(sessionId)}/abort`,
        { body: {}, timeoutMs: TIMEOUTS.sessionLifecycle },
      );
    },
    onSuccess: () => {
      const activeRunId = useRunsStore.getState().activeRunId;
      if (activeRunId !== null) {
        useRunsStore.getState().setAbortedLocally(activeRunId, true);
      }
    },
  });
}

export interface TdsInitVars {
  sessionId: SessionId;
  /** ``false`` initialises without the residual check; omitted → the server checks. */
  testInit?: boolean;
  /** Whether it goes without the dynamic models the engine does not have. */
  leaveOutUnsupported?: boolean;
}

/**
 * ``POST /sessions/{id}/tds/init``. Initialises the time-domain run without
 * stepping it and reports whether every dynamic model starts at a steady
 * state, with the clamped-limit and residual tables when it does not.
 *
 * A quick check rather than a run, so no job is recorded. The result is
 * returned to the caller (the RunButton keeps it in local state and opens
 * the results dialog).
 *
 * Errors propagate as ``ProblemDetailsError``; the caller renders a 422's
 * detail in the dialog.
 */
export function useTdsInit(): UseMutationResult<TdsInitResult, Error, TdsInitVars> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ sessionId, testInit, leaveOutUnsupported }: TdsInitVars) => {
      // The server's default (the check on) is not sent: only what was asked.
      const engine = engineForOpNow('tds', 'init_tds');
      const body: Partial<TdsInitRequest> = {
        ...engineField(engine),
        ...startingPowerFlow('tds', engine),
      };
      if (leaveOutUnsupported === true) body.leave_out_unsupported = true;
      if (testInit !== undefined) body.test_init = testInit;
      return await andesClient.post<TdsInitResult>(
        `/sessions/${encodeURIComponent(sessionId)}/tds/init`,
        // The eigenvalue analysis initialises the dynamic models too, and
        // takes the same timeout.
        { body, timeoutMs: TIMEOUTS.pflowRun },
      );
    },
    onSuccess: (_data, { sessionId }) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.topology(sessionId) });
    },
  });
}

/**
 * What a time-domain run asks for before it posts the list of disturbances: the session
 * without those it has of a run before (``takeOffDisturbances``). Does nothing where it has
 * none.
 */
export function useTakeOffDisturbances(): UseMutationResult<void, Error, SessionId> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (sessionId: SessionId) => takeOffDisturbances(queryClient, sessionId),
    // The reads that follow a run (the operating point, the topology) hold the session
    // for a moment, and a run asked for right after the last one ended meets them.
    retry: (failures, error) => isBusyRefusal(error) && failures < 5,
    retryDelay: (attempt) => 150 * 2 ** attempt,
  });
}

/**
 * `POST /response-metrics`: nadir, rate of change, settling time, overshoot and
 * damping of the signals in ``body``. Holds no session, so it works on a run
 * the substrate has forgotten, which is every run once the worker restarts.
 */
export async function fetchResponseMetrics(
  body: ResponseMetricsRequest,
  signal?: AbortSignal,
): Promise<ResponseMetricsResponse> {
  return await andesClient.post<ResponseMetricsResponse>('/response-metrics', {
    body,
    timeoutMs: 30_000,
    ...(signal === undefined ? {} : { signal }),
  });
}

/**
 * `POST /comtrade`: the signals in ``body`` as an IEEE C37.111 record, a `.zip`
 * of its `.cfg` and its ASCII `.dat`. Holds no session, so a run kept from an
 * earlier session or another case exports like the active one.
 */
export async function fetchComtradeRecord(
  body: ComtradeExportRequest,
  signal?: AbortSignal,
): Promise<Blob> {
  return await andesClient.postBlob('/comtrade', {
    body,
    timeoutMs: TIMEOUTS.comtradeExport,
    ...(signal === undefined ? {} : { signal }),
  });
}
