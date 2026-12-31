/** Loading, reloading, starting and saving a case. */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import type { UseMutationResult } from '@tanstack/react-query';
import { andesClient, TIMEOUTS } from '@/api/client';
import type {
  BlankSystemResponse,
  LoadCaseRequest,
  SaveCaseRequest,
  SaveCaseResponse,
  SessionId,
  TopologySummary,
} from '@/api/types';
import { blankBody, type SystemBase } from '@/lib/blankSystem';
import { useCaseStore } from '@/store/case';
import { useDisturbanceStore } from '@/store/disturbance';
import { useEditJournalStore } from '@/store/editJournal';
import { useMessagesStore } from '@/store/messages';
import { useRecentCasesStore } from '@/store/recentCases';
import { queryKeys, snapshotsKey } from './keys';
import { failJob, reconcileJobSuccess, registerJob } from './jobGlue';
import { withoutRunDisturbances } from './startAfresh';

export interface LoadCaseVars {
  sessionId: SessionId;
  request: LoadCaseRequest;
}

/**
 * `POST /sessions/{id}/case`. Invalidates the topology query so the next
 * read picks up the new case, and drops the Messages tab's account of the case
 * it replaces (what the load itself logs stays), so the tab and its warning
 * count describe the case that is open. A load that fails changes nothing there.
 */
export function useLoadCase(): UseMutationResult<TopologySummary, Error, LoadCaseVars> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ sessionId, request }: LoadCaseVars) => {
      return await andesClient.post<TopologySummary>(
        `/sessions/${encodeURIComponent(sessionId)}/case`,
        { body: request, timeoutMs: TIMEOUTS.caseLoad },
      );
    },
    onMutate: ({ sessionId, request }) => {
      useCaseStore.getState().setLoadingPath(request.primary_path);
      // The newest message about the old case that has been read; the load's own come after.
      const messages = useMessagesStore.getState();
      return {
        jobId: registerJob('case-load', { primary_path: request.primary_path }),
        messagesBefore: messages.sessionId === sessionId ? messages.cursor : 0,
      };
    },
    onSuccess: (data, { sessionId, request }, ctx) => {
      if (ctx) useMessagesStore.getState().dropThrough(sessionId, ctx.messagesBefore);
      // Seed the topology cache with the load response (the substrate's
      // load handler returns the topology already; saves a round-trip).
      queryClient.setQueryData(queryKeys.topology(sessionId), data);
      useCaseStore.getState().setTopology(data);
      useRecentCasesStore.getState().record(request.primary_path, request.addfiles ?? []);
      // Snapshots are listed per-case (scanned from
      // ``<workspace>/snapshots/<case>/``). The snapshots query first runs
      // on session-create — before any case is loaded — and caches ``[]``;
      // loading a case must invalidate it or the new case's existing
      // snapshots never surface (panel shows "No snapshots", and Sweep's
      // picker stays empty) even though they exist on disk.
      void queryClient.invalidateQueries({ queryKey: snapshotsKey(sessionId) });
      if (ctx) reconcileJobSuccess(ctx.jobId, data);
    },
    onError: (err, _vars, ctx) => {
      if (ctx) failJob(ctx.jobId, err);
    },
    onSettled: () => {
      useCaseStore.getState().setLoadingPath(null);
    },
  });
}

/**
 * `POST /sessions/{id}/reload`: back to the file. The case is read from it again, without
 * the edits made since it was opened and without the disturbances the session holds (the
 * page's own list stays). The results stay too, marked as being of the case before
 * (the edit journal does that with every change). Also the way back for a session whose
 * worker died.
 */
export function useReloadCase(): UseMutationResult<TopologySummary, Error, SessionId> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (sessionId: SessionId) => {
      return await andesClient.post<TopologySummary>(
        `/sessions/${encodeURIComponent(sessionId)}/reload`,
        { body: {}, timeoutMs: TIMEOUTS.caseLoad },
      );
    },
    onMutate: () => ({ jobId: registerJob('case-reload') }),
    onSuccess: (data, sessionId, ctx) => {
      useEditJournalStore.getState().record({ op: 'reload' });
      queryClient.setQueryData(queryKeys.topology(sessionId), data);
      useCaseStore.getState().setTopology(data);
      useDisturbanceStore.setState({ committed: false, dirty: true });
      useDisturbanceStore.getState().setLeftovers(false);
      if (ctx) reconcileJobSuccess(ctx.jobId, data);
    },
    onError: (err, _vars, ctx) => {
      if (ctx) failJob(ctx.jobId, err);
    },
  });
}

export interface BlankSystemVars {
  sessionId: SessionId;
  /** Put it in the place of the system that is open, which the server otherwise refuses. */
  replace?: boolean;
  /** Its frequency and its base power; the usual ones when left out. */
  base?: SystemBase;
}

/**
 * `POST /sessions/{id}/blank`. Starts an empty system in the session. Caller seeds the topology query cache with the
 * returned blank summary so the canvas renders the empty-state prompt
 * without an extra round-trip.
 */
export function useBlankSystem(): UseMutationResult<
  BlankSystemResponse,
  Error,
  SessionId | BlankSystemVars
> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (vars) => {
      const { sessionId, replace, base }: BlankSystemVars =
        typeof vars === 'string' ? { sessionId: vars } : vars;
      return await andesClient.post<BlankSystemResponse>(
        `/sessions/${encodeURIComponent(sessionId)}/blank`,
        {
          body: { ...blankBody(base ?? null), ...(replace ? { replace } : {}) },
          timeoutMs: TIMEOUTS.caseLoad,
        },
      );
    },
    onSuccess: (data, vars) => {
      const sessionId = typeof vars === 'string' ? vars : vars.sessionId;
      queryClient.setQueryData(queryKeys.topology(sessionId), data.topology);
      useCaseStore.getState().setTopology(data.topology);
    },
  });
}

export interface SaveCaseVars {
  sessionId: SessionId;
  body: SaveCaseRequest;
}

/**
 * The key of every `useSaveCase` mutation, so a caller can ask the query client
 * whether any instance of the hook has a save running (`isMutating`).
 */
export const SAVE_CASE_MUTATION_KEY = ['save-case'] as const;

/**
 * `POST /sessions/{id}/save`. Writes the current System to the workspace
 * as xlsx, json, raw (the substrate's own PSS/E v33 writer) or m (MATPOWER),
 * whichever the request names. On success the workspace lister query is
 * invalidated so the new file shows up immediately in the picker. A write over
 * the open case's own file also moves the edit journal's base to that file, as
 * the substrate moves its own (`Wrapper.save_case`): the substrate then has no
 * edit left to undo or redo, so the topology is read again for what it says of
 * the two.
 */
export function useSaveCase(): UseMutationResult<SaveCaseResponse, Error, SaveCaseVars> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: SAVE_CASE_MUTATION_KEY,
    mutationFn: async ({ sessionId, body }: SaveCaseVars) => {
      await withoutRunDisturbances(queryClient, sessionId);
      return await andesClient.post<SaveCaseResponse>(
        `/sessions/${encodeURIComponent(sessionId)}/save`,
        { body, timeoutMs: TIMEOUTS.caseLoad },
      );
    },
    onMutate: () => ({ jobId: registerJob('case-save') }),
    onSuccess: (data, { sessionId, body }, ctx) => {
      const journal = useEditJournalStore.getState();
      const opened = data.opened === true;
      if (opened || body.filename === useCaseStore.getState().selection?.primaryPath) {
        // The dialog that saved it puts the file in the place of the system that had none,
        // after the layout and the drafts are with it (`SaveSystemDialog`).
        if (opened) journal.markOpenedAsSaved();
        else journal.markSavedInPlace();
        // Until this read is back the cached `undo` and `redo` name edits the
        // substrate no longer holds, and Undo and Redo wait for it.
        void queryClient.invalidateQueries({ queryKey: queryKeys.topology(sessionId) });
      } else {
        journal.markSaved();
      }
      void queryClient.invalidateQueries({ queryKey: queryKeys.workspaceFiles });
      if (ctx) reconcileJobSuccess(ctx.jobId, data);
    },
    onError: (err, _vars, ctx) => {
      if (ctx) failJob(ctx.jobId, err);
    },
  });
}
