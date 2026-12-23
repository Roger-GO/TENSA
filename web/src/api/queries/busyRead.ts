/**
 * How a list that the page depends on is read while something else may hold the session.
 * Internal to the queries, so ``index.ts`` does not re-export it.
 */
import { ProblemDetailsError } from '@/api/client';

/** A read the substrate refused because something else holds the session. */
export function isSessionBusy(error: unknown): boolean {
  return error instanceof ProblemDetailsError && error.status === 409;
}

// How many times a refused list is asked for again at once, and how long it
// then waits between two tries.
export const BUSY_QUICK_TRIES = 3;
const BUSY_WAIT_MS = 2_000;

/**
 * Query options for a list the substrate answers in milliseconds but refuses
 * (409) while anything else holds the session. Two such lists asked for in the
 * same moment, as the TDS tab does when it opens, collide: the one that loses
 * asks again a few times, a little later each time. While a run holds the
 * session the refusal stands, and the list is then asked for once every two
 * seconds until it comes back, so it is there again when the run ends.
 *
 * All of it is one fetch that keeps trying, so the query is never an error in
 * between and never starts over: what a caller sees for the whole of a run is
 * one state, which ``isWaitingForSession`` (``tdsCatalogue.ts``) reads.
 */
export const BUSY_READ = {
  retry: (failureCount: number, error: Error) =>
    isSessionBusy(error) || (!(error instanceof ProblemDetailsError) && failureCount < 1),
  retryDelay: (attempt: number, error: Error) =>
    isSessionBusy(error) && attempt >= BUSY_QUICK_TRIES ? BUSY_WAIT_MS : 150 * 2 ** attempt,
} as const;
