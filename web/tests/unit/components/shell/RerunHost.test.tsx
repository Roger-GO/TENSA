/**
 * "Run all again": every old result is made again, one at a time and in an order, each when
 * the one before has ended, also in an error. A result that is current is left alone, and so
 * is a QV curve, which asks for a bus.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const engines = vi.hoisted(() => ({ run: vi.fn() }));
vi.mock('@/api/queries', () => ({ useRunAnalysis: () => ({ mutateAsync: engines.run }) }));
const started = vi.hoisted(() => ({ order: [] as string[], refuse: new Set<string>() }));
vi.mock('@/lib/startRoutine', () => ({
  chooseRoutine: vi.fn(),
  startRoutine: (routine: string, again?: boolean) => {
    started.order.push(`${routine}${again === true ? ' again' : ''}`);
    return !started.refuse.has(routine);
  },
}));

import { RerunHost } from '@/components/shell/RerunHost';
import { StaleResultsNote } from '@/components/shell/StaleResultsNote';
import { __resetCascadeForTests, wireStoreCascade } from '@/store';
import type { RunAnalysisRequest, RunAnalysisResponse } from '@/api/analysisTypes';
import { parseWorkspacePath } from '@/api/types';
import type { CpfResult, EigResult, PflowResult } from '@/api/types';
import { useAnalysesStore } from '@/store/analyses';
import { useAnalyzeStore } from '@/store/analyze';
import { useCaseStore } from '@/store/case';
import { useEditJournalStore } from '@/store/editJournal';
import { useJobsStore, type JobKind, type JobStatus } from '@/store/jobs';
import { usePflowStore } from '@/store/pflow';
import { useRerunStore } from '@/store/rerun';
import { useRunsStore } from '@/store/runs';

const OPF = { routine: 'opf', engines: ['andes', 'sienna'] } as unknown as RunAnalysisRequest;

const solved = () =>
  usePflowStore.getState().setLastRun({
    converged: true,
    iterations: 3,
    mismatch: 0,
    bus_voltages: { '1': 1 },
    bus_angles: { '1': 0 },
    summary: {},
  } as unknown as PflowResult);
const modes = () =>
  useAnalyzeStore.getState().setEigResult({ eigenvalues: [] } as unknown as EigResult);
const curve = (mode: 'nose' | 'qv') =>
  useAnalyzeStore.getState().setCpfResult({ mode } as unknown as CpfResult);
const simulated = (id: string, done = true) => {
  useRunsStore.getState().startRun({ runId: id, tf: 5, columnNames: ['Bus_1_v'] });
  if (done) useRunsStore.getState().markRunDone(id, 5, true);
};
const change = () =>
  act(() =>
    useEditJournalStore
      .getState()
      .record({ op: 'edit', model: 'PQ', idx: 'PQ_1', params: { p0: 1 } }),
  );

let jobs = 0;
/** The job of a routine, as its hook registers it, and its end. */
const job = (kind: JobKind) => {
  jobs += 1;
  const id = `j${jobs}`;
  act(() => {
    useJobsStore.getState().addJob({ id, kind, status: 'pending', can_cancel: false });
  });
  return (status: JobStatus) => act(() => useJobsStore.getState().updateJob(id, { status }));
};
const nowRunning = async (...order: string[]) =>
  await waitFor(() => expect(started.order).toEqual(order));

function page() {
  render(
    <>
      <StaleResultsNote routine="pflow" />
      <RerunHost />
    </>,
  );
}

beforeEach(() => {
  __resetCascadeForTests();
  wireStoreCascade();
  started.order = [];
  started.refuse.clear();
  engines.run.mockReset();
  useCaseStore.setState({
    selection: { primaryPath: parseWorkspacePath('ieee14.xlsx'), addfiles: [] },
  });
});

afterEach(() => {
  cleanup();
  useRerunStore.getState().stop();
  useRunsStore.getState().clearRuns();
  useJobsStore.setState({ jobs: {} });
  useAnalysesStore.getState().clear();
  useCaseStore.setState({ selection: null });
  __resetCascadeForTests();
});

describe('Run all again', () => {
  it('is offered for several old results and not for one', () => {
    act(() => {
      solved();
      modes();
    });
    page();
    expect(screen.queryByTestId('run-all-again')).toBeNull();
    change();
    expect(screen.getByTestId('run-all-again')).toBeInTheDocument();
    act(() => modes());
    expect(screen.queryByTestId('run-all-again')).toBeNull();
    // The one that is left has the button of its own.
    expect(screen.getByTestId('stale-results-run-pflow')).toBeInTheDocument();
  });

  it('runs each when the one before has ended, a failed one too, and the engines last', async () => {
    let answer: () => void = () => undefined;
    engines.run.mockImplementation(() => new Promise<void>((resolve) => (answer = resolve)));
    act(() => {
      simulated('r1');
      solved();
      modes();
      useAnalysesStore
        .getState()
        .setRun(OPF, { routine: 'opf', outcomes: [], comparisons: [] } as RunAnalysisResponse);
    });
    page();
    change();
    await userEvent.click(screen.getByTestId('run-all-again'));
    await nowRunning('pflow again');
    expect(screen.getByTestId('run-all-again-progress')).toHaveTextContent('Running 1 of 4 again');
    // One at a time: the button of the single run is not there meanwhile.
    expect(screen.queryByTestId('stale-results-run-pflow')).toBeNull();

    const pflow = job('pflow');
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(started.order).toEqual(['pflow again']);
    pflow('done');
    await nowRunning('pflow again', 'eig again');
    job('eig')('failed');
    await nowRunning('pflow again', 'eig again', 'tds again');

    act(() => simulated('r2', false));
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(engines.run).not.toHaveBeenCalled();
    act(() => useRunsStore.getState().markRunDone('r2', 5, true));
    await waitFor(() => expect(engines.run).toHaveBeenCalledTimes(1));
    // With the request the run had.
    expect(engines.run).toHaveBeenCalledWith({ request: OPF, analysis: null });
    expect(useRerunStore.getState().items).toHaveLength(4);
    answer();
    await waitFor(() => expect(useRerunStore.getState().items).toEqual([]));
  });

  it('goes past a routine that cannot start, and leaves a QV curve to its form', async () => {
    started.refuse.add('pflow');
    act(() => {
      solved();
      modes();
      curve('qv');
    });
    page();
    change();
    await userEvent.click(screen.getByTestId('run-all-again'));
    await nowRunning('pflow again', 'eig again');
    job('eig')('done');
    await waitFor(() => expect(useRerunStore.getState().items).toEqual([]));
    expect(started.order).toEqual(['pflow again', 'eig again']);
  });

  it('starts no more once it is told to stop, or another case is opened', async () => {
    act(() => {
      solved();
      modes();
    });
    page();
    change();
    await userEvent.click(screen.getByTestId('run-all-again'));
    await nowRunning('pflow again');
    const pflow = job('pflow');
    await userEvent.click(screen.getByTestId('run-all-again-stop'));
    pflow('done');
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(started.order).toEqual(['pflow again']);

    await userEvent.click(screen.getByTestId('run-all-again'));
    expect(useRerunStore.getState().items).toHaveLength(2);
    act(() =>
      useCaseStore
        .getState()
        .setCase({ primaryPath: parseWorkspacePath('kundur_full.xlsx'), addfiles: [] }),
    );
    expect(useRerunStore.getState().items).toEqual([]);
  });
});
