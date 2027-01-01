/**
 * A time-domain run in an engine that tells nothing of it until it has ended: one request,
 * whose answer has every step. It goes through the runs store and the callbacks of a
 * streamed run (`RunStream`), so whoever starts a run need not care which it was.
 */
import { andesClient } from '@/api/client';
import type { TdsBatchResult } from '@/api/types';
import { readInStep } from '@/lib/outOfStep';
import { recordKeys } from '@/lib/runAbout';
import { describeError } from '@/lib/describeError';
import { useRunsStore, type AppendFramePayload } from '@/store/runs';
import { tdsRequestFields, type RunStreamOptions } from './RunStream';

/** The server gives a run five minutes, and answers when they are over. */
const BATCH_TIMEOUT_MS = 310_000;

export type BatchRunOptions = Pick<
  RunStreamOptions,
  'sessionId' | 'tdsArgs' | 'about' | 'onDone' | 'onError'
> & { onStart?: () => void };

function samplesOf(traces: NonNullable<TdsBatchResult['traces']>): AppendFramePayload {
  return {
    t: Float64Array.from(traces.t),
    columns: Object.fromEntries(
      traces.variables.map(({ name, values }) => [
        name,
        Float64Array.from(values, (value) => value ?? NaN),
      ]),
    ),
  };
}

export async function runBatch(opts: BatchRunOptions): Promise<void> {
  const { sessionId, tdsArgs, about } = opts;
  const runs = useRunsStore.getState();
  // The server names the run in its answer, and the page shows it from here on.
  const runId = `batch-${Date.now().toString(36)}-${runs.runCount + 1}`;
  runs.startRun({ runId, tf: tdsArgs.tf, columnNames: [], ...about, engine: tdsArgs.engine });
  opts.onStart?.();
  try {
    const answer = await andesClient.post<TdsBatchResult>(
      `/sessions/${encodeURIComponent(sessionId)}/tds`,
      { body: tdsRequestFields(tdsArgs), timeoutMs: BATCH_TIMEOUT_MS },
    );
    if (answer.traces !== null && answer.traces !== undefined) {
      runs.fillRun(runId, samplesOf(answer.traces));
    }
    runs.markRunDone(runId, answer.final_t, answer.converged, answer.message ?? undefined);
    recordKeys(sessionId, runId);
    void readInStep(sessionId, runId);
    opts.onDone?.({
      runId,
      converged: answer.converged,
      finalT: answer.final_t,
      callpertCount: answer.callpert_count,
      ...(answer.controllers ? { controllers: answer.controllers } : {}),
    });
  } catch (error) {
    const reason = describeError(error);
    runs.markRunError(runId, reason);
    opts.onError?.({ code: 'worker_error', reason });
  }
}
