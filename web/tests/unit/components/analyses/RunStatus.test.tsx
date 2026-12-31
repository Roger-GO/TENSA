import { afterEach, describe, expect, it } from 'vitest';
import { QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { makeQueryClient } from '@/api/queries';
import type { AnalysisOutcome } from '@/api/analysisTypes';
import { RunStatus } from '@/components/analyses/RunStatus';
import { useAnalysesStore } from '@/store/analyses';

function outcome(engine: string, more: object): AnalysisOutcome {
  return {
    engine,
    ran: true,
    seconds: 12.14,
    start_seconds: 0,
    problem: null,
    notes: [],
    ...more,
  } as unknown as AnalysisOutcome;
}

afterEach(() => useAnalysesStore.getState().clear());

describe('RunStatus', () => {
  it('tells a run that was stopped, or failed partway, from one that is done', () => {
    const outcomes = [
      outcome('andes', { document: { status: 'aborted' } }),
      outcome('sienna', { document: { status: 'failed' } }),
      outcome('veragrid', { document: { status: 'completed' }, start_seconds: 40.3 }),
      outcome('one', { document: { status: 'failed' }, out_of_step: { t: 2.5 } }),
      outcome('other', { document: { status: 'completed' }, out_of_step: { t: 2.5 } }),
      outcome('pandapower', { ran: false, document: null, problem: { category: 'x' } }),
    ];
    useAnalysesStore.setState({
      runs: { tds: { response: { routine: 'tds', outcomes, comparisons: [] }, stale: false } },
    } as never);
    render(
      <QueryClientProvider client={makeQueryClient()}>
        <RunStatus routine="tds" />
      </QueryClientProvider>,
    );
    expect(screen.getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      'ANDES: stopped after 12.1 s, with what it had',
      'Sienna: failed after 12.1 s, with what it had',
      'VeraGrid: done in 12.1 s (started in 40 s, once)',
      'one: done in 12.1 s; the run ended at t = 2.5 s because the machines lost step',
      'other: done in 12.1 s; the machines lost step at t = 2.5 s',
      'pandapower: failed',
    ]);
  });
});
