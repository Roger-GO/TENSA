/**
 * The analyses of the open case on any engine (`/sessions/{id}/analyses`) and
 * its export to the file formats of each (`/export-formats`,
 * `/sessions/{id}/export`).
 */
import { useEffect } from 'react';
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { UseMutationResult, UseQueryResult } from '@tanstack/react-query';
import { andesClient, TIMEOUTS } from '@/api/client';
import type {
  AnalysesResponse,
  AnalysisReadiness,
  AnalysisRoutine,
  AnalysisRowsRequest,
  AnalysisRowsResponse,
  FillRequest,
  FillResponse,
  ExportCaseRequest,
  ExportCaseResponse,
  ExportFormatsResponse,
  RunAnalysisRequest,
  RunAnalysisResponse,
} from '@/api/analysisTypes';
import type { components } from '@/api/generated';
import { followAnalysis } from '@/api/followAnalysis';
import { useAnalysesStore } from '@/store/analyses';
import { isTerminalStatus } from '@/store/jobs';
import { useEditJournalStore } from '@/store/editJournal';
import { useSessionStore } from '@/store/session';
import { caseRevisionNow } from '@/lib/caseRevision';
import { keepAbout } from '@/lib/runAbout';
import { syncDisturbances } from './heldDisturbances';
import { BUSY_READ } from './busyRead';
import { useReadableSession } from './caseReady';
import { failJob, reconcileJobSuccess, registerJob } from './jobGlue';
import { queryKeys } from './keys';

/**
 * As long as the server lets an engine calculate (`ANALYSIS_TIMEOUT`, six hours), and
 * some more: a page that stops waiting ends the run, and it can be stopped by hand.
 */
const RUN_ANALYSIS_TIMEOUT_MS = 6.5 * 60 * 60 * 1000;
/** The case written to a file, which an engine may have to start for. */
const EXPORT_TIMEOUT_MS = 30 * 60 * 1000;

function sessionPath(sessionId: string | null, path: string): string {
  if (sessionId === null) throw new Error('There is no session. Wait for one to start.');
  return `/sessions/${encodeURIComponent(sessionId)}${path}`;
}

/**
 * Which analyses the open case is ready for. `revision` names the state of the
 * case the answer is for (its file and the edits made since): another one is
 * asked for afresh, with the last answer shown until it is there.
 */
export function useAnalyses(
  enabled: boolean,
  revision: string,
): UseQueryResult<AnalysesResponse, Error> {
  const sessionId = useReadableSession();
  return useQuery({
    queryKey: ['analyses', sessionId, revision],
    enabled: enabled && sessionId !== null,
    queryFn: async () =>
      // The session's worker reads the case for it, after what it is doing now.
      await andesClient.get<AnalysesResponse>(sessionPath(sessionId, '/analyses'), {
        timeoutMs: TIMEOUTS.caseLoad,
      }),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
    // Asked for as a case opens, when the other reads of the case are too.
    ...BUSY_READ,
  });
}

/** `gen:1-1, gen:2-1, gen:3-1 and 40 more` */
function namedFew(keys: readonly string[]): string {
  const more = keys.length > 3 ? ` and ${keys.length - 3} more` : '';
  return `${keys.slice(0, 3).join(', ')}${more}`;
}

/**
 * One analysis with every place it waits for a value in (`?routine=`), which the list of
 * them all only counts. Read when its form is on screen.
 */
export function useAnalysisNeeds(
  routine: AnalysisRoutine,
  revision: string,
  enabled: boolean,
): UseQueryResult<AnalysesResponse, Error> {
  const sessionId = useReadableSession();
  return useQuery({
    queryKey: ['analysis-needs', sessionId, routine, revision],
    enabled: enabled && sessionId !== null,
    queryFn: async () =>
      await andesClient.get<AnalysesResponse>(sessionPath(sessionId, '/analyses'), {
        query: { routine },
        timeoutMs: TIMEOUTS.caseLoad,
      }),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
    ...BUSY_READ,
  });
}

/**
 * `POST /sessions/{id}/analyses/fill`: put values into the case, all of them or none. The
 * answer lists the analyses as they are with the values, which is what the panel shows next.
 */
export function useFillValues(): UseMutationResult<
  FillResponse,
  Error,
  FillRequest['values'],
  { jobId: string }
> {
  const sessionId = useSessionStore((s) => s.sessionId);
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (values: FillRequest['values']) =>
      await andesClient.post<FillResponse>(sessionPath(sessionId, '/analyses/fill'), {
        body: { values },
        // The system is built again with the values, as for a reload.
        timeoutMs: TIMEOUTS.caseLoad,
      }),
    onMutate: (values) => ({
      jobId: registerJob('element-edit', {
        detail: `Filled in values of ${namedFew(Object.keys(values))}`,
      }),
    }),
    onSuccess: (answer, values, ctx) => {
      useEditJournalStore.getState().record({ op: 'fill', values });
      client.setQueryData(['analyses', sessionId, caseRevisionNow()], answer.readiness);
      if (sessionId !== null) {
        void client.invalidateQueries({ queryKey: queryKeys.topology(sessionId) });
      }
      reconcileJobSuccess(ctx.jobId, answer);
    },
    onError: (error, _values, ctx) => {
      if (ctx !== undefined) failJob(ctx.jobId, error);
    },
  });
}

export interface RunAnalysisVars {
  request: RunAnalysisRequest;
  /** The analysis as it was listed, kept with the result to read its columns by. */
  analysis: AnalysisReadiness | null;
}

/**
 * Run one analysis on the engines of the request. That it runs, the answers as they
 * come and an error all go to the analyses store, so they outlive the form it was asked
 * from.
 */
export function useRunAnalysis(): UseMutationResult<
  RunAnalysisResponse,
  Error,
  RunAnalysisVars,
  number
> {
  const sessionId = useSessionStore((s) => s.sessionId);
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ request, analysis }: RunAnalysisVars) => {
      // Without a list of its own, the run goes through what the session has, whichever engines
      // it is on: the same list a run on one engine posts.
      const takes = analysis?.takes.includes('disturbances') ?? request.routine === 'tds';
      if (sessionId !== null && takes && !request.disturbances) {
        await syncDisturbances(queryClient, sessionId);
      }
      return await andesClient.post<RunAnalysisResponse>(sessionPath(sessionId, '/analyses'), {
        body: request,
        timeoutMs: RUN_ANALYSIS_TIMEOUT_MS,
      });
    },
    onMutate: ({ request, analysis }) => {
      const id = useAnalysesStore.getState().begin(request, sessionId);
      if (request.routine === 'tds') keepAbout(id);
      if (request.engines.length > 1 && sessionId !== null) {
        followAnalysis(id, request, analysis, sessionId);
      }
      return id;
    },
    onSuccess: (response, { request, analysis }, id) =>
      useAnalysesStore.getState().end(id, request, response, analysis),
    onError: (error, { request }, id) => {
      if (id !== undefined) useAnalysesStore.getState().end(id, request, error);
    },
  });
}

/** Rows for a table an analysis asks for, made of what the case holds. */
export function useAnalysisRows(): UseMutationResult<
  AnalysisRowsResponse,
  Error,
  AnalysisRowsRequest
> {
  const sessionId = useSessionStore((s) => s.sessionId);
  return useMutation({
    mutationFn: async (request: AnalysisRowsRequest) =>
      await andesClient.post<AnalysisRowsResponse>(sessionPath(sessionId, '/analyses/rows'), {
        body: request,
      }),
  });
}

/** How long a choice of engines stands before they are started, so that one passed by is not. */
const START_AFTER_MS = 1000;

/**
 * Start the workers of the engines chosen for a run while its form is filled in. An engine
 * loads for up to a minute the first time, and a run starts what it needs by itself, so
 * nothing is said of an engine that does not start here: the run says why. Null starts none.
 */
export function useStartEngines(engines: readonly string[] | null): void {
  const sessionId = useSessionStore((s) => s.sessionId);
  const wanted = engines?.join(' ') ?? '';
  useEffect(() => {
    if (wanted === '' || sessionId === null) return undefined;
    const timer = setTimeout(() => {
      andesClient
        .post(sessionPath(sessionId, '/analyses/engines'), {
          body: { engines: wanted.split(' ') },
          timeoutMs: TIMEOUTS.caseLoad,
        })
        .catch(() => undefined);
    }, START_AFTER_MS);
    return () => clearTimeout(timer);
  }, [wanted, sessionId]);
}

/**
 * Stop the run of an analysis. Its job is looked up in the server's list, since the
 * transitions the page is sent do not say which analysis a job runs. The run then
 * answers as it always does, with each engine it stopped saying so.
 */
export function useStopAnalysis(): UseMutationResult<void, Error, AnalysisRoutine> {
  const sessionId = useSessionStore((s) => s.sessionId);
  return useMutation({
    mutationFn: async (routine: AnalysisRoutine) => {
      const path = sessionPath(sessionId, '/jobs');
      const options = { timeoutMs: TIMEOUTS.sessionLifecycle };
      const jobs = await andesClient.get<components['schemas']['JobRecordSchema'][]>(path, options);
      const job = jobs.find(
        (entry) =>
          entry.kind === 'analysis' &&
          !isTerminalStatus(entry.status) &&
          entry.request_summary?.['routine'] === routine,
      );
      if (job === undefined) throw new Error('The server has no such run going.');
      await andesClient.delete<void>(`${path}/${encodeURIComponent(job.id)}`, options);
    },
    onSuccess: (_, routine) => useAnalysesStore.getState().stopped(routine),
  });
}

export function useExportFormats(enabled: boolean): UseQueryResult<ExportFormatsResponse, Error> {
  return useQuery({
    queryKey: ['export-formats'],
    enabled,
    queryFn: async () =>
      await andesClient.get<ExportFormatsResponse>('/export-formats', {
        timeoutMs: TIMEOUTS.workspace,
      }),
    staleTime: Infinity,
  });
}

/** Write the open case into the workspace, in the format of the request. */
export function useExportCase(): UseMutationResult<ExportCaseResponse, Error, ExportCaseRequest> {
  const sessionId = useSessionStore((s) => s.sessionId);
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (body: ExportCaseRequest) =>
      await andesClient.post<ExportCaseResponse>(sessionPath(sessionId, '/export'), {
        body,
        timeoutMs: EXPORT_TIMEOUT_MS,
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['workspace-files'] }),
  });
}
