/** The power flow: the run, and the operating point read back after a time-domain run. */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import type { UseMutationResult } from '@tanstack/react-query';
import { andesClient, ProblemDetailsError, TIMEOUTS } from '@/api/client';
import { parseRunId } from '@/api/types';
import type { PflowResult, PflowRunRequest, SessionId, TopologySummary } from '@/api/types';
import { useCaseStore } from '@/store/case';
import { usePflowStore } from '@/store/pflow';
import { usePflowHistoryStore } from '@/store/pflowHistory';
import { usePflowOptionsStore } from '@/store/pflowOptions';
import { elementNamesOf } from '@/lib/elementNames';
import { stemOf } from '@/lib/paths';
import { engineField, runEngineNow } from '@/lib/chosenEngines';
import { enginePflowMethods, engineTakesPflowField } from '@/lib/engines';
import { caseSettingsFromRun, pflowRequestBody } from '@/lib/pflowOptions';
import { endOfRun } from '@/lib/runEnd';
import { useRunsStore } from '@/store/runs';
import { useSessionStore } from '@/store/session';
import { queryKeys } from './keys';
import { failJob, reconcileJobSuccess, registerJob } from './jobGlue';

/**
 * The request of a power flow as the page is set to run one: its engine, and the settings
 * of the form that engine takes. Read when the run starts, so every control that runs a
 * power flow asks for the same one.
 */
function requestNow(): PflowRunRequest {
  const engine = runEngineNow('pflow');
  const engines = useSessionStore.getState().engines;
  return {
    ...pflowRequestBody(usePflowOptionsStore.getState().options, {
      methods: enginePflowMethods(engines ?? undefined, engine),
      takes: (field) => engineTakesPflowField(engines, engine, field),
    }),
    ...engineField(engine),
  };
}

/**
 * `POST /sessions/{id}/pflow`. Invalidates topology, whose `state`
 * says that the results of the last run are those of the case as it stands.
 */
export function useRunPflow(): UseMutationResult<PflowResult, Error, SessionId> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (sessionId: SessionId) => {
      return await andesClient.post<PflowResult>(
        `/sessions/${encodeURIComponent(sessionId)}/pflow`,
        { body: requestNow(), timeoutMs: TIMEOUTS.pflowRun },
      );
    },
    onMutate: () => {
      usePflowStore.getState().setRunning(true);
      // What the request sets, so the reply can say what the case itself sets for
      // the rest.
      const sent = requestNow();
      return { jobId: registerJob('pflow', engineField(sent.engine ?? null)), sent };
    },
    onSuccess: (data, sessionId, ctx) => {
      const solved = { ...data, run_id: parseRunId(data.run_id) };
      usePflowStore.getState().setLastRun(solved);
      if (ctx) {
        usePflowOptionsStore
          .getState()
          .noteCaseSettings(caseSettingsFromRun(ctx.sent, data.settings));
      }
      // The buses, lines and generators the run is judged against, before the
      // invalidation below fetches the committed topology.
      const topology = queryClient.getQueryData<TopologySummary>(queryKeys.topology(sessionId));
      // Loaded with the first run: no part of the first screen judges a result.
      void import('@/lib/announceViolations').then(
        ({ announceViolations }) => announceViolations(solved, topology),
        (err: unknown) => console.warn('Could not check the power flow against its limits', err),
      );
      // A converged result is kept, with the names its idx stand for now, so a
      // later run (after an edit, or on another case) can be compared with it.
      if (solved.converged) {
        const primaryPath = useCaseStore.getState().selection?.primaryPath ?? null;
        usePflowHistoryStore.getState().record(solved, {
          caseName: primaryPath === null ? 'New system' : stemOf(primaryPath),
          names: elementNamesOf(topology),
        });
      }
      void queryClient.invalidateQueries({ queryKey: queryKeys.topology(sessionId) });
      if (ctx) reconcileJobSuccess(ctx.jobId, data);
    },
    onError: (err, _sessionId, ctx) => {
      if (err instanceof ProblemDetailsError) {
        usePflowStore.getState().setError(err);
      }
      if (ctx) failJob(ctx.jobId, err);
    },
    onSettled: () => {
      usePflowStore.getState().setRunning(false);
    },
  });
}

/**
 * Put the state run `runId` ended in where the last power flow is, so that the Buses table
 * and everything else that reads `lastRun` has it after a run with no power flow before it.
 *
 * It is read off the run. One that recorded no bus voltage left its end state in the session,
 * and `GET /sessions/{id}/operating-point` has it. Best effort: a failure leaves the tables
 * as they are.
 */
export async function loadRunEndIntoStore(sessionId: SessionId, runId: string): Promise<void> {
  const run = useRunsStore.getState().runs[runId];
  const end = run === undefined ? null : endOfRun(run, useCaseStore.getState().topology);
  if (end !== null) {
    usePflowStore.getState().setLastRun(end);
    return;
  }
  try {
    const op = await andesClient.get<PflowResult>(
      `/sessions/${encodeURIComponent(sessionId)}/operating-point`,
      { timeoutMs: TIMEOUTS.workspace },
    );
    if (op.converged) {
      usePflowStore.getState().setLastRun({ ...op, run_id: parseRunId(op.run_id) });
    }
  } catch {
    // The session has no solved state, or is gone.
  }
}
