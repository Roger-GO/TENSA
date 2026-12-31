import { NetworkError, ProblemDetailsError } from '@/api/client';
import { unsupportedModels } from './unsupportedModels';

/**
 * Why a request failed, in the words to put after "Could not ...": the server's
 * own detail when it sent one, else the error's message. A case that is refused for
 * its dynamic models is told in the page's words, with the buses they are at.
 */
export function describeError(err: unknown): string {
  if (err instanceof ProblemDetailsError) {
    const models = unsupportedModels(err.rawBody, 'The engine');
    if (models !== null) {
      return `${models}. Leave them out in the Analysis tab, or choose another engine.`;
    }
    return err.detail ?? err.title ?? `HTTP ${err.status}`;
  }
  // Its message names the address that was asked for, which says nothing to a user.
  if (err instanceof NetworkError) return 'The server did not answer';
  return err instanceof Error ? err.message : String(err);
}
