/**
 * Re-send a session's recorded edits to a fresh session.
 *
 * ``useSessionRecovery`` calls this after it has loaded the case (or created the
 * blank system) into the replacement session, with the entries the edit journal
 * (``store/editJournal.ts``) holds. Each entry becomes the request that made it,
 * sent one at a time and in order: the substrate answers an add, an undo, a redo
 * or a reload the way it did the first time, so the rebuilt session ends up where
 * the lost one was without this module knowing what any operation does.
 *
 * It stops at the first request the substrate refuses (a model it no longer
 * accepts, a session that vanished again), after retrying one that found the session
 * busy. The result says how far it got, so the
 * caller can tell the user and cut the journal back to what the session now holds.
 *
 * The calls go straight through ``andesClient`` rather than the mutation hooks:
 * the hooks would record each one in the journal again, and a replay must not
 * change what it is replaying.
 */
import { andesClient, ProblemDetailsError, TIMEOUTS } from './client';
import type { SessionId } from './types';
import type { JournalEntry } from '@/store/editJournal';

export interface ReplayOutcome {
  /** How many entries were applied: all of them unless ``error`` is set. */
  applied: number;
  total: number;
  /** What stopped the replay, or ``null`` when every entry went through. */
  error: unknown;
  /** ``rev`` of the last entry applied, or ``null`` when none was. */
  appliedThroughRev: number | null;
}

/** How long to wait before each retry of a request the substrate found the session busy for. */
export const BUSY_RETRY_DELAYS_MS: readonly number[] = [250, 500, 1000, 2000];

/**
 * The same for putting a case back into a new session, which is given a minute: the
 * session's worker may still be starting, and on a busy computer that takes a while.
 */
export const RELOAD_RETRY_DELAYS_MS: readonly number[] = [
  ...BUSY_RETRY_DELAYS_MS,
  ...Array<number>(28).fill(2000),
];

/** Whether the substrate refused a request because the session is at another one. */
export function isBusyRefusal(err: unknown): boolean {
  return (
    err instanceof ProblemDetailsError &&
    err.status === 409 &&
    err.recovery?.kind === 'wait-for-job'
  );
}

/**
 * Run ``request``, trying again while the substrate answers 409 "session is busy".
 *
 * A session serves one operation at a time and refuses the rest at once, so a read
 * the UI happens to send (a list refreshing, a panel opening) can make a replayed
 * edit fail for no reason of its own. That clears in moments, so the edit is sent
 * again after each delay in ``delaysMs`` before it counts as refused. Any other error
 * ends it at once.
 */
export async function retryWhileBusy<T>(
  request: () => Promise<T>,
  delaysMs: readonly number[] = BUSY_RETRY_DELAYS_MS,
): Promise<T> {
  for (let attempt = 0; ; attempt += 1) {
    try {
      return await request();
    } catch (err) {
      const delay = delaysMs[attempt];
      if (!isBusyRefusal(err) || delay === undefined) throw err;
      await new Promise((resolve) => setTimeout(resolve, delay));
    }
  }
}

async function send(sessionId: SessionId, entry: JournalEntry): Promise<unknown> {
  const base = `/sessions/${encodeURIComponent(sessionId)}`;
  const element = (model: string, idx: string) =>
    `${base}/elements/${encodeURIComponent(model)}/${encodeURIComponent(idx)}`;
  switch (entry.op) {
    case 'add':
      return await andesClient.post(`${base}/elements`, {
        body: { model: entry.model, params: entry.params },
        timeoutMs: TIMEOUTS.workspace,
      });
    case 'edit':
      return await andesClient.put(element(entry.model, entry.idx), {
        body: { params: entry.params },
        timeoutMs: TIMEOUTS.workspace,
      });
    case 'delete':
      // A delete, an undo and a redo each build the system again from the
      // case file, as a reload does.
      return await andesClient.delete(element(entry.model, entry.idx), {
        timeoutMs: TIMEOUTS.caseLoad,
        query: entry.cascade === true ? { cascade: 'true' } : undefined,
      });
    case 'fill':
      return await andesClient.post(`${base}/analyses/fill`, {
        body: { values: entry.values },
        timeoutMs: TIMEOUTS.caseLoad,
      });
    case 'undo':
      return await andesClient.post(`${base}/undo-last-edit`, {
        body: {},
        timeoutMs: TIMEOUTS.caseLoad,
      });
    case 'redo':
      return await andesClient.post(`${base}/redo-edit`, {
        body: {},
        timeoutMs: TIMEOUTS.caseLoad,
      });
    case 'reload':
      return await andesClient.post(`${base}/reload`, { body: {}, timeoutMs: TIMEOUTS.caseLoad });
  }
}

/**
 * Apply ``entries`` to ``sessionId`` in order. Never throws: a refused request
 * ends the replay and comes back as ``error``.
 */
export async function replayJournal(
  sessionId: SessionId,
  entries: readonly JournalEntry[],
  busyRetryDelaysMs: readonly number[] = BUSY_RETRY_DELAYS_MS,
): Promise<ReplayOutcome> {
  const outcome: ReplayOutcome = {
    applied: 0,
    total: entries.length,
    error: null,
    appliedThroughRev: null,
  };
  for (const entry of entries) {
    try {
      await retryWhileBusy(() => send(sessionId, entry), busyRetryDelaysMs);
    } catch (err) {
      outcome.error = err;
      return outcome;
    }
    outcome.applied += 1;
    outcome.appliedThroughRev = entry.rev;
  }
  return outcome;
}
