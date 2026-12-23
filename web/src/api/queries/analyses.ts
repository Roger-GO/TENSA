/**
 * The analyses of the open case on any engine (`/sessions/{id}/analyses`) and
 * its export to the file formats of each (`/export-formats`,
 * `/sessions/{id}/export`).
 */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { UseMutationResult, UseQueryResult } from '@tanstack/react-query';
import { andesClient, TIMEOUTS } from '@/api/client';
import type {
  AnalysesResponse,
  AnalysisReadiness,
  ExportCaseRequest,
  ExportCaseResponse,
  ExportFormatsResponse,
  RunAnalysisRequest,
  RunAnalysisResponse,
} from '@/api/analysisTypes';
import { useAnalysesStore } from '@/store/analyses';
import { useSessionStore } from '@/store/session';

/** An analysis may compile an engine and run a long simulation on each. */
const RUN_ANALYSIS_TIMEOUT_MS = 30 * 60 * 1000;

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
  const sessionId = useSessionStore((s) => s.sessionId);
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
  });
}

export interface RunAnalysisVars {
  request: RunAnalysisRequest;
  /** The analysis as it was listed, kept with the result to read its columns by. */
  analysis: AnalysisReadiness | null;
}

/**
 * Run one analysis on the engines of the request. That it runs, the answer and an
 * error all go to the analyses store, so they outlive the form it was asked from.
 */
export function useRunAnalysis(): UseMutationResult<RunAnalysisResponse, Error, RunAnalysisVars> {
  const sessionId = useSessionStore((s) => s.sessionId);
  // An answer that arrives after the session was replaced is of another case.
  const sameSession = () => useSessionStore.getState().sessionId === sessionId;
  return useMutation({
    mutationFn: async ({ request }: RunAnalysisVars) =>
      await andesClient.post<RunAnalysisResponse>(sessionPath(sessionId, '/analyses'), {
        body: request,
        timeoutMs: RUN_ANALYSIS_TIMEOUT_MS,
      }),
    onMutate: ({ request }) => {
      useAnalysesStore
        .getState()
        .setActivity(request.routine, { state: 'running', engines: request.engines });
    },
    onSuccess: (response, { request, analysis }) => {
      if (!sameSession()) return;
      useAnalysesStore.getState().setRun(request, response, analysis);
      useAnalysesStore.getState().setActivity(request.routine, undefined);
    },
    onError: (error, { request }) => {
      if (!sameSession()) return;
      useAnalysesStore.getState().setActivity(request.routine, { state: 'failed', error });
    },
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

/** Write the open case in another engine's format into the workspace. */
export function useExportCase(): UseMutationResult<ExportCaseResponse, Error, ExportCaseRequest> {
  const sessionId = useSessionStore((s) => s.sessionId);
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (body: ExportCaseRequest) =>
      await andesClient.post<ExportCaseResponse>(sessionPath(sessionId, '/export'), {
        body,
        timeoutMs: RUN_ANALYSIS_TIMEOUT_MS,
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['workspace-files'] }),
  });
}
