/**
 * The pieces ``useSessionRecovery`` uses to rebuild a lost session's edits in its
 * replacement, and ``useReopenAfterReload`` after a reload of the page: recreate a blank system, replay the edit journal, and fold the
 * result into the stores and the query cache. The journal and the replay are
 * documented in ``store/editJournal.ts`` and ``replayJournal.ts``.
 */
import type { Query, QueryClient } from '@tanstack/react-query';
import { andesClient, ProblemDetailsError, TIMEOUTS } from './client';
import { queryKeys } from './queries';
import { replayJournal, retryWhileBusy } from './replayJournal';
import type { ReplayOutcome } from './replayJournal';
import type { BlankSystemResponse, SessionId } from './types';
import { blankBody, baseOf } from '@/lib/blankSystem';
import { useCaseStore } from '@/store/case';
import type { CaseSelection } from '@/store/case';
import { isWorkOp, useEditJournalStore, withoutKeeping } from '@/store/editJournal';
import type { JournalEntry } from '@/store/editJournal';
import { pageIsLeaving } from '@/lib/pageLeaving';
import { toast } from '@/lib/toast';

/**
 * ``POST /sessions/{id}/blank`` into the replacement session, with the frequency and the
 * base power ``held`` (the open case, or the mark of it) says the system was started with,
 * seeding the topology cache with the empty system the way the New system button does.
 * Throws when the substrate refuses.
 */
export async function recreateBlankSystem(
  sessionId: SessionId,
  queryClient: QueryClient,
  held: Pick<CaseSelection, 'freqHz' | 'baseMva'>,
): Promise<void> {
  const response = await retryWhileBusy(() =>
    andesClient.post<BlankSystemResponse>(`/sessions/${encodeURIComponent(sessionId)}/blank`, {
      body: blankBody(baseOf(held)),
      // The first request of a new session waits for its engine to start.
      timeoutMs: TIMEOUTS.caseLoad,
    }),
  );
  queryClient.setQueryData(queryKeys.topology(sessionId), response.topology);
  useCaseStore.getState().setTopology(response.topology);
}

/**
 * Replay ``entries`` into the replacement session, then bring the client in line
 * with what the session now holds: the journal is cut back to the entries that
 * were applied (a refused one ends the replay, and later entries would build on a
 * session that lacks it), and what the page has read of the session is read again.
 *
 * A replay that ends without an answer (the connection, a timeout, a page that
 * is going away) was not refused. The page goes on with what was applied, and
 * the copy of the journal the tab keeps for a reload stays whole
 * (``withoutKeeping``), so a reload of the page replays every edit again.
 */
export async function replayEditsInto(
  sessionId: SessionId,
  queryClient: QueryClient,
  entries: readonly JournalEntry[],
): Promise<ReplayOutcome> {
  const outcome = await replayJournal(sessionId, entries);
  if (outcome.error !== null) {
    const cut = () => useEditJournalStore.getState().truncateAfter(outcome.appliedThroughRev ?? 0);
    if (outcome.error instanceof ProblemDetailsError) cut();
    else withoutKeeping(cut);
  }
  // What was read of the session while the edits were on their way (the topology, what each
  // analysis still needs) is of a case that had only some of them. A first read that is still on
  // its way is dropped: it is not started again by itself, and its answer would stay.
  const ofSession = { predicate: (query: Query) => query.queryKey.includes(sessionId) };
  await queryClient.cancelQueries(ofSession);
  void queryClient.invalidateQueries(ofSession);
  return outcome;
}

/** What the substrate said when it refused a replayed request, for a toast. */
function describeReplayError(err: unknown): string {
  if (err instanceof ProblemDetailsError) return err.detail ?? err.title;
  if (err instanceof Error) return err.message;
  return 'unknown error';
}

/** "1 change", "12 changes". */
function changeCount(n: number): string {
  return `${n} ${n === 1 ? 'change' : 'changes'}`;
}

/**
 * Tell the user how the replay went. Only the user's own work is counted (a reload
 * is not a change), and a replay with none says nothing: the user lost nothing, so there is nothing to report.
 *
 * ``target`` completes "replayed onto ...", and ``why`` says what made a replay
 * necessary: the session expired, or the page was reloaded. ``also`` is a sentence
 * about what else came back, said only when every edit did.
 *
 * A replay the server refused has lost the changes after the refusal. One that
 * got no answer has not (``replayEditsInto``), and the notice says how to get
 * them back. A page that is going away has no one to tell.
 */
export function reportReplay(
  outcome: ReplayOutcome,
  entries: readonly JournalEntry[],
  target: string,
  why = 'The session expired.',
  also?: string,
): void {
  const total = entries.filter(isWorkOp).length;
  if (outcome.error === null) {
    if (total === 0) return;
    const replayed = `${why} ${changeCount(total)} replayed onto ${target}.`;
    toast.success(
      'Edits restored',
      also === undefined
        ? { description: replayed }
        : // Three sentences: more than the default time to read.
          { description: `${replayed} ${also}`, duration: 10_000 },
    );
    return;
  }
  if (pageIsLeaving()) return;
  const done = entries.slice(0, outcome.applied).filter(isWorkOp).length;
  if (!(outcome.error instanceof ProblemDetailsError)) {
    toast.warning('Some edits are not restored yet', {
      description: `Restored ${done} of ${changeCount(total)} onto ${target} before the server stopped answering. Reload the page now to restore them all.`,
      duration: 12_000,
    });
    return;
  }
  toast.warning('Some edits could not be restored', {
    description: `Restored ${done} of ${changeCount(total)} onto ${target} before the server refused one: ${describeReplayError(outcome.error)}. The changes after it are gone.`,
  });
}
