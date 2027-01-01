import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { andesClient } from '@/api/client';
import type { AnalysisSoFar, RunAnalysisRequest } from '@/api/analysisTypes';
import { followAnalysis } from '@/api/followAnalysis';
import { useAnalysesStore } from '@/store/analyses';
import { useJobsStore, type JobRecord } from '@/store/jobs';

const REQUEST = {
  routine: 'pflow',
  engines: ['andes', 'sienna', 'pandapower'],
} as RunAnalysisRequest;

function soFar(...engines: string[]): AnalysisSoFar {
  return {
    routine: 'pflow',
    outcomes: engines.map((engine) => ({
      engine,
      ran: true,
      seconds: 1,
      start_seconds: 0,
      document: null,
      problem: null,
      notes: [],
    })),
    comparisons: [],
    waiting: REQUEST.engines.filter((engine) => !engines.includes(engine)),
  };
}

function progress(value: number) {
  useJobsStore.setState({
    jobs: { j: { id: 'j', kind: 'analysis', status: 'running', progress: value } as JobRecord },
  });
}

const store = () => useAnalysesStore.getState();
const get = vi.spyOn(andesClient, 'get');

describe('followAnalysis', () => {
  let id = 0;

  beforeEach(() => {
    store().clear();
    useJobsStore.setState({ jobs: {} });
    get.mockReset();
    id = store().begin(REQUEST, 's');
    followAnalysis(id, REQUEST, null, 's');
  });

  afterEach(() => store().clear());

  it('puts the answers there are in the results each time an engine answers', async () => {
    progress(0);
    expect(get).not.toHaveBeenCalled();
    get.mockResolvedValueOnce(soFar('andes'));
    progress(1 / 3);
    await vi.waitFor(() => expect(store().runs.pflow?.waiting).toEqual(['sienna', 'pandapower']));
    expect(get.mock.calls[0]?.[0]).toBe('/sessions/s/analyses/pflow/so-far');
    get.mockResolvedValueOnce(soFar('andes', 'pandapower'));
    progress(2 / 3);
    await vi.waitFor(() => expect(store().runs.pflow?.waiting).toEqual(['sienna']));
    // The last engine's answer comes with the request of the run.
    progress(1);
    expect(get).toHaveBeenCalledTimes(2);
  });

  it('reads once more for an engine that answers while it reads', async () => {
    let answer: (value: AnalysisSoFar) => void = () => undefined;
    get.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)));
    get.mockResolvedValueOnce(soFar('andes', 'pandapower'));
    progress(1 / 3);
    progress(2 / 3);
    expect(get).toHaveBeenCalledTimes(1);
    answer(soFar('andes'));
    await vi.waitFor(() => expect(store().runs.pflow?.waiting).toEqual(['sienna']));
    expect(get).toHaveBeenCalledTimes(2);
  });

  it('stops with the run, and an answer that comes late does not replace the whole one', async () => {
    let answer: (value: AnalysisSoFar) => void = () => undefined;
    get.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)));
    progress(1 / 3);
    store().end(id, REQUEST, { ...soFar(...REQUEST.engines) });
    answer(soFar('andes'));
    await Promise.resolve();
    progress(2 / 3);
    await Promise.resolve();
    expect(get).toHaveBeenCalledTimes(1);
    expect(store().runs.pflow?.response.outcomes).toHaveLength(3);
    expect(store().runs.pflow?.waiting).toEqual([]);
  });

  it('says nothing of a read that failed', async () => {
    get.mockRejectedValueOnce(new Error('gone'));
    get.mockResolvedValueOnce(soFar('andes', 'pandapower'));
    progress(1 / 3);
    await vi.waitFor(() => expect(get).toHaveBeenCalledTimes(1));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(store().runs.pflow).toBeUndefined();
    progress(2 / 3);
    await vi.waitFor(() => expect(store().runs.pflow?.waiting).toEqual(['sienna']));
  });
});
