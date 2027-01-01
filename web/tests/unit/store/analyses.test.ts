import { beforeEach, describe, expect, it } from 'vitest';
import type { AnalysisOutcome, RunAnalysisRequest } from '@/api/analysisTypes';
import { STOPPED, useAnalysesStore } from '@/store/analyses';

const REQUEST = {
  routine: 'contingency',
  engines: ['pandapower', 'veragrid'],
} as RunAnalysisRequest;

function outcome(engine: string, status?: number): AnalysisOutcome {
  return {
    engine,
    ran: status === undefined,
    seconds: 1,
    start_seconds: 0,
    document: null,
    problem:
      status === undefined ? null : { status, category: 'Any', detail: 'Why.', recovery: null },
  } as AnalysisOutcome;
}

const store = () => useAnalysesStore.getState();

function endWith(id: number, outcomes: AnalysisOutcome[]) {
  store().end(id, REQUEST, { routine: 'contingency', outcomes, comparisons: [] } as never);
}

describe('a run that was stopped', () => {
  beforeEach(() => {
    store().clear();
    useAnalysesStore.setState({ answered: { sessionId: null, engines: [] } });
  });

  it('keeps what an engine answered or refused, and says which was stopped', () => {
    const id = store().begin(REQUEST, 's');
    store().stopped('contingency');
    endWith(id, [outcome('pandapower'), outcome('veragrid', 500), outcome('sienna', 422)]);
    const outcomes = store().runs.contingency?.response.outcomes ?? [];
    expect(outcomes.map((entry) => entry.problem?.category)).toEqual([undefined, STOPPED, 'Any']);
    expect(store().answered.engines).toEqual(['pandapower']);
  });

  it('leaves the result before it in place when no engine answered', () => {
    endWith(store().begin(REQUEST, 's'), [outcome('pandapower'), outcome('veragrid')]);
    const before = store().runs.contingency;
    const id = store().begin(REQUEST, 's');
    store().stopped('contingency');
    endWith(id, [outcome('pandapower', 500), outcome('veragrid', 500)]);
    expect(store().runs.contingency).toBe(before);
    expect(store().activity.contingency).toEqual({ state: 'stopped' });
    // Both workers are gone, so the next run starts them again.
    expect(store().answered.engines).toEqual([]);
  });

  it('calls an error an error when nobody asked for a stop', () => {
    const id = store().begin(REQUEST, 's');
    endWith(id, [outcome('pandapower'), outcome('veragrid', 500)]);
    expect(store().runs.contingency?.response.outcomes[1]?.problem?.category).toBe('Any');
  });
});

describe('a run that is still going', () => {
  const soFar = (engines: string[], waiting: string[]) =>
    ({
      routine: 'contingency',
      outcomes: engines.map((engine) => outcome(engine)),
      comparisons: [],
      waiting,
    }) as never;

  beforeEach(() => store().clear());

  it('opens on its first answer and leaves what the user looks at alone after it', () => {
    const id = store().begin(REQUEST, 's');
    store().soFar(id, REQUEST, soFar([], ['pandapower', 'veragrid']));
    expect(store().runs.contingency).toBeUndefined();
    store().soFar(id, REQUEST, soFar(['pandapower'], ['veragrid']));
    expect(store().shown).toBe('contingency');
    expect(store().runs.contingency?.waiting).toEqual(['veragrid']);
    store().show('pflow');
    endWith(id, [outcome('pandapower'), outcome('veragrid')]);
    expect(store().shown).toBe('pflow');
    expect(store().runs.contingency?.waiting).toEqual([]);
    expect(store().runs.contingency?.id).toBe(id);
    // Another run of it is a new result.
    endWith(store().begin(REQUEST, 's'), [outcome('pandapower')]);
    expect(store().shown).toBe('contingency');
  });

  it('keeps what it had, with nothing to wait for, when its request fails', () => {
    const id = store().begin(REQUEST, 's');
    store().soFar(id, REQUEST, soFar(['pandapower'], ['veragrid']));
    store().end(id, REQUEST, new Error('lost'));
    expect(store().runs.contingency?.response.outcomes).toHaveLength(1);
    expect(store().runs.contingency?.waiting).toEqual([]);
  });

  it('takes no answer of a run that was replaced or stopped', () => {
    const old = store().begin(REQUEST, 's');
    const id = store().begin(REQUEST, 's');
    store().soFar(old, REQUEST, soFar(['pandapower'], ['veragrid']));
    store().stopped('contingency');
    store().soFar(id, REQUEST, soFar(['pandapower'], ['veragrid']));
    expect(store().runs.contingency).toBeUndefined();
  });
});
