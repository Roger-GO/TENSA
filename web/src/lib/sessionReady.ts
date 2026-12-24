/**
 * The session of the page, waited for.
 *
 * The page asks the server for a session as it opens, and the answer takes from
 * a second to many on a busy computer: a worker process is started for it. The
 * list of cases is there before that, so a case can be picked before there is a
 * session to open it in.
 */
import type { SessionId } from '@/api/types';
import { useSessionStore } from '@/store/session';

/**
 * The live session, once there is one and a recovery that is under way has
 * ended. It rejects with the reason when the server gives none. A session that
 * was refused before is asked for once more: the user has just asked for
 * something that needs it, and may have closed another tab since.
 */
export function sessionReady(): Promise<SessionId> {
  return new Promise((resolve, reject) => {
    if (useSessionStore.getState().startFailed !== null) {
      useSessionStore.getState().setStartFailed(null);
    }
    /** Settle by the store as it is, or say that there is nothing to settle by yet. */
    const settle = (): boolean => {
      const { sessionId, recoveryInProgress, recoveryFailed, startFailed } =
        useSessionStore.getState();
      if (sessionId !== null && !recoveryInProgress) resolve(sessionId);
      else if (recoveryFailed) reject(new Error('The server does not answer.'));
      else if (startFailed !== null) reject(new Error(startFailed));
      else return false;
      return true;
    };
    if (settle()) return;
    const stop = useSessionStore.subscribe(() => {
      if (settle()) stop();
    });
  });
}
