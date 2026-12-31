/** The answers of a run on chosen engines, in the places of a run on one engine. */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { AnalysisOutcome, RunAnalysisRequest, RunAnalysisResponse } from '@/api/analysisTypes';
import { shareAnswers } from '@/lib/shareAnswers';
import { useAnalysesStore } from '@/store/analyses';
import { useAnalyzeStore } from '@/store/analyze';
import { usePflowStore } from '@/store/pflow';
import { usePflowHistoryStore } from '@/store/pflowHistory';
import { useLayoutStore } from '@/store/layout';
import { useRunsStore } from '@/store/runs';

const outcome = (engine: string, over: object) =>
  ({
    engine,
    ran: true,
    document: null,
    result: null,
    problem: null,
    notes: [],
    ...over,
  }) as unknown as AnalysisOutcome;

const flow = (engine: string) => ({
  engine,
  run_id: `${engine}-1`,
  converged: true,
  iterations: 3,
  mismatch: 0,
  bus_voltages: { '7': 1 },
  bus_angles: { '7': 0 },
  summary: {},
});

const series = (engine: string, status = 'completed') => ({
  engine,
  status,
  tables: {},
  series: [
    { quantity: 'voltage', of: 'bus:7', unit: 'pu', t: [0, 1], y: [1, null] },
    { quantity: 'rotor_speed', of: 'gen:1-1', unit: 'pu', t: [0, 1], y: [1, 1.01] },
    { quantity: 'p', of: 'gen:1-1', unit: 'MW', t: [0, 0.5], y: [40, 41] },
  ],
});

function answer(routine: string, outcomes: AnalysisOutcome[], options = {}): void {
  useAnalysesStore
    .getState()
    .setRun(
      { routine, engines: outcomes.map((o) => o.engine), options } as unknown as RunAnalysisRequest,
      { routine, outcomes, comparisons: [] } as unknown as RunAnalysisResponse,
    );
}

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')));
  vi.spyOn(console, 'warn').mockImplementation(() => undefined);
  useAnalysesStore.getState().clear();
  usePflowStore.getState().clearPflow();
  usePflowHistoryStore.getState().clear();
  useAnalyzeStore.getState().clearEigResult();
  useRunsStore.getState().clearRuns();
});

describe('shareAnswers', () => {
  it('shows the power flow of the first engine that has one and keeps the others', () => {
    answer('pflow', [
      outcome('andes', { ran: false }),
      outcome('pandapower', { result: flow('pandapower') }),
      outcome('veragrid', { result: flow('veragrid') }),
    ]);
    shareAnswers();
    expect(usePflowStore.getState().lastRun?.engine).toBe('pandapower');
    expect(Object.keys(usePflowStore.getState().byEngine)).toEqual(['pandapower', 'veragrid']);
    expect(usePflowHistoryStore.getState().snapshots).toHaveLength(2);
  });

  it('takes each answer once, so what the person picked since stays shown', () => {
    answer('eig', [
      outcome('andes', { result: { engine: 'andes', mode_count: 1 } }),
      outcome('veragrid', { result: { engine: 'veragrid', mode_count: 1 } }),
    ]);
    shareAnswers();
    useAnalyzeStore.getState().showEig('veragrid');
    shareAnswers();
    expect(useAnalyzeStore.getState().eigResult?.engine).toBe('veragrid');
  });

  it('puts the runs of a time-domain study in the plot, the second over the first', () => {
    answer(
      'tds',
      [
        outcome('andes', { document: series('andes') }),
        outcome('veragrid', {
          document: series('veragrid', 'failed'),
          notes: ['The machines fell out of step.'],
        }),
      ],
      { t_end: 5 },
    );
    shareAnswers();
    const { runs, activeRunId, overlayRunIds } = useRunsStore.getState();
    const first = runs[activeRunId!]!;
    expect(first).toMatchObject({ engine: 'andes', tf: 5, state: 'done', converged: true });
    // A series on times of its own has no place among the others.
    expect(first.columnNames).toEqual(['voltage|bus:7', 'rotor_speed|gen:1-1']);
    expect(first.columns['voltage|bus:7']![1]).toBeNaN();
    const second = runs[[...overlayRunIds][0]!]!;
    expect(second).toMatchObject({
      engine: 'veragrid',
      converged: false,
      endMessage: 'The machines fell out of step.',
    });
  });

  it('keeps where the machines of a study lost step in place of a reason to have failed', () => {
    answer('tds', [
      outcome('andes', {
        document: series('andes', 'failed'),
        notes: ['The machines fell out of step.'],
        out_of_step: { t: 1, ahead: 'gen:2-1', behind: 'gen:1-1' },
      }),
    ]);
    shareAnswers();
    const { runs, activeRunId } = useRunsStore.getState();
    expect(runs[activeRunId!]!.outOfStep).toEqual({ t: 1, ahead: 'gen:2-1', behind: 'gen:1-1' });
    expect(runs[activeRunId!]!.endMessage).toBeUndefined();
  });

  it('opens the plot on a time-domain study', () => {
    useLayoutStore.getState().showResultsTab('pf');
    answer('tds', [outcome('andes', { document: series('andes') }), outcome('veragrid', {})]);
    shareAnswers();
    expect(useLayoutStore.getState().activeResultsTab).toBe('plot');
  });

  it('opens the reasons once where no engine has an answer', () => {
    useLayoutStore.getState().showResultsTab('pf');
    answer('eig', [outcome('andes', { ran: false }), outcome('veragrid', { ran: false })]);
    shareAnswers();
    expect(useLayoutStore.getState().activeResultsTab).toBe('engines');
    useLayoutStore.getState().showResultsTab('pf');
    shareAnswers();
    expect(useLayoutStore.getState().activeResultsTab).toBe('pf');
  });

  it('leaves the answers of a run on another case where they are', () => {
    answer('pflow', [outcome('andes', { result: flow('andes') })]);
    useAnalysesStore.setState((s) => ({
      runs: { pflow: { ...s.runs.pflow!, stale: true } },
    }));
    shareAnswers();
    expect(usePflowStore.getState().lastRun).toBeNull();
  });
});
