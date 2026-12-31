/** A run in an engine that answers when it has ended. */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { andesClient } from '@/api/client';
import { runBatch } from '@/streaming/batchRun';
import { useRunsStore } from '@/store/runs';

const only = () => Object.values(useRunsStore.getState().runs)[0]!;

beforeEach(() => {
  vi.restoreAllMocks();
  useRunsStore.getState().clearRuns();
  vi.spyOn(andesClient, 'get').mockResolvedValue({ keys: [] });
});

describe('runBatch', () => {
  it('shows the run while it goes, and all of it when it has ended', async () => {
    let answer = (_: unknown): void => undefined;
    const post = vi
      .spyOn(andesClient, 'post')
      .mockReturnValue(new Promise((resolve) => (answer = resolve)));
    const onStart = vi.fn();
    const onDone = vi.fn();
    const ended = runBatch({
      sessionId: 's1',
      tdsArgs: { engine: 'veragrid', tf: 2, loadModel: 'power' },
      about: { caseName: 'mine' },
      onStart,
      onDone,
    });
    expect(onStart).toHaveBeenCalled();
    expect(only()).toMatchObject({ engine: 'veragrid', caseName: 'mine', state: 'starting' });
    expect(post.mock.calls[0]![1]?.body).toEqual({
      engine: 'veragrid',
      tf: 2,
      names: 'neutral',
      load_model: 'power',
    });

    answer({
      engine: 'veragrid',
      run_id: 'server-1',
      converged: false,
      final_t: 1,
      message: 'It fell out of step.',
      callpert_count: 0,
      traces: {
        t: [0, 1],
        variables: [{ name: 'voltage|bus:7', values: [1, null] }],
        truncated: false,
      },
    });
    await ended;
    const run = only();
    expect(run).toMatchObject({
      state: 'done',
      converged: false,
      seqCount: 2,
      endMessage: 'It fell out of step.',
    });
    expect(run.columns['voltage|bus:7']![0]).toBe(1);
    expect(onDone).toHaveBeenCalledWith(expect.objectContaining({ runId: run.runId, finalT: 1 }));
  });

  it('has the angles of the run judged', async () => {
    const values = [0, 1];
    const post = vi.spyOn(andesClient, 'post').mockResolvedValue({
      engine: 'veragrid',
      converged: true,
      final_t: 1,
      callpert_count: 0,
      out_of_step: { t: 1, ahead: 'gen:1-1', behind: 'gen:2-1' },
      traces: {
        t: values,
        variables: ['rotor_angle|gen:1-1', 'rotor_angle|gen:2-1'].map((name) => ({ name, values })),
      },
    });
    await runBatch({ sessionId: 's1', tdsArgs: { engine: 'veragrid', tf: 1 } });
    await vi.waitFor(() => expect(only().outOfStep).toMatchObject({ t: 1, ahead: 'gen:1-1' }));
    expect(post.mock.calls.at(-1)![0]).toBe('/sessions/s1/tds/in-step');
  });

  it('says why a run was refused', async () => {
    vi.spyOn(andesClient, 'post').mockRejectedValue(new Error('No such engine'));
    const onError = vi.fn();
    await runBatch({ sessionId: 's1', tdsArgs: { engine: 'veragrid', tf: 2 }, onError });
    expect(only().state).toBe('error');
    expect(onError).toHaveBeenCalledWith({ code: 'worker_error', reason: 'No such engine' });
  });
});
