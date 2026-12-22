/**
 * The analyses of the open case on any engine (`/sessions/{id}/analyses`) and
 * its export to the file formats of each (`/export-formats`,
 * `/sessions/{id}/export`).
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { UseMutationResult, UseQueryResult } from '@tanstack/react-query';
import { andesClient, TIMEOUTS } from '@/api/client';
import type {
  AnalysesResponse,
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

/** Which analyses the open case is ready for, read afresh whenever it is shown. */
export function useAnalyses(enabled: boolean): UseQueryResult<AnalysesResponse, Error> {
  const sessionId = useSessionStore((s) => s.sessionId);
  return useQuery({
    queryKey: ['analyses', sessionId],
    enabled: enabled && sessionId !== null,
    queryFn: async () =>
      await andesClient.get<AnalysesResponse>(sessionPath(sessionId, '/analyses'), {
        timeoutMs: TIMEOUTS.workspace,
      }),
    staleTime: 0,
  });
}

/** Run one analysis on the engines of the request; the answer goes to the analyses store. */
export function useRunAnalysis(): UseMutationResult<
  RunAnalysisResponse,
  Error,
  RunAnalysisRequest
> {
  const sessionId = useSessionStore((s) => s.sessionId);
  return useMutation({
    mutationFn: async (body: RunAnalysisRequest) =>
      await andesClient.post<RunAnalysisResponse>(sessionPath(sessionId, '/analyses'), {
        body,
        timeoutMs: RUN_ANALYSIS_TIMEOUT_MS,
      }),
    onSuccess: (response, request) => {
      // An answer that arrives after the session was replaced is of another case.
      if (useSessionStore.getState().sessionId !== sessionId) return;
      useAnalysesStore.getState().setRun(request, response);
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
