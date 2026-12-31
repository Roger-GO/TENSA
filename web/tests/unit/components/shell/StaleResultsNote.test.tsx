/**
 * The one line over a result of the case before its last change: it is there after any
 * change and for every kind of result, goes with the next run of that routine and of no
 * other, takes nothing away from the result, and its button starts that routine.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { StaleResultsNote } from '@/components/shell/StaleResultsNote';
import { __resetCascadeForTests, wireStoreCascade } from '@/store';
import { parseSessionId, parseWorkspacePath } from '@/api/types';
import type { CpfResult, EigResult, PflowResult, SeResult } from '@/api/types';
import { toast } from '@/lib/toast';
import { useAnalyzeStore } from '@/store/analyze';
import { useCaseStore } from '@/store/case';
import { useEditJournalStore } from '@/store/editJournal';
import type { JournalOp } from '@/store/editJournal';
import { usePflowStore } from '@/store/pflow';
import { useRunModeStore } from '@/store/runMode';
import { useRunsStore } from '@/store/runs';
import { useSessionStore } from '@/store/session';
import type { ResultRoutine } from '@/store/staleResults';

const TEXT = 'Results of the case before your last change';
const EDIT: JournalOp = { op: 'edit', model: 'PQ', idx: 'PQ_1', params: { p0: 1 } };

const solved = () =>
  usePflowStore.getState().setLastRun({
    run_id: 'pf',
    converged: true,
    iterations: 3,
    mismatch: 0,
    bus_voltages: { '1': 1 },
    bus_angles: { '1': 0 },
    summary: {},
  } as unknown as PflowResult);
const PRODUCE: Record<ResultRoutine, () => void> = {
  pflow: solved,
  tds: () => {
    const id = `r${Object.keys(useRunsStore.getState().runs).length}`;
    useRunsStore.getState().startRun({ runId: id, tf: 5, columnNames: ['Bus_1_v'] });
    useRunsStore.getState().markRunDone(id, 5, true);
  },
  eig: () => useAnalyzeStore.getState().setEigResult({ eigenvalues: [] } as unknown as EigResult),
  cpf: () => useAnalyzeStore.getState().setCpfResult({ mode: 'nose' } as unknown as CpfResult),
  se: () => useAnalyzeStore.getState().setSeResult({ converged: true } as unknown as SeResult),
};
const ROUTINES = Object.keys(PRODUCE) as ResultRoutine[];

const change = (op: JournalOp = EDIT) => act(() => useEditJournalStore.getState().record(op));
const note = (routine: ResultRoutine) => screen.queryByTestId(`stale-results-${routine}`);

function renderAll() {
  render(
    <>
      {ROUTINES.map((routine) => (
        <StaleResultsNote key={routine} routine={routine} />
      ))}
    </>,
  );
}

beforeEach(() => {
  __resetCascadeForTests();
  wireStoreCascade();
  useSessionStore.setState({ sessionId: parseSessionId('s-1') });
  useCaseStore.setState({
    selection: { primaryPath: parseWorkspacePath('ieee14.xlsx'), addfiles: [] },
  });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  useRunsStore.getState().clearRuns();
  usePflowStore.setState({ lastRun: null });
  useAnalyzeStore.setState({ eigResult: null, cpfResult: null, seResult: null });
  useEditJournalStore.getState().reset();
  useSessionStore.setState({ sessionId: null });
  useCaseStore.setState({ selection: null, topology: null });
  __resetCascadeForTests();
});

describe('<StaleResultsNote />', () => {
  it('is nowhere before a change, and nowhere without a result', () => {
    renderAll();
    change();
    for (const routine of ROUTINES) expect(note(routine), routine).toBeNull();
    act(() => ROUTINES.forEach((routine) => PRODUCE[routine]()));
    for (const routine of ROUTINES) expect(note(routine), routine).toBeNull();
  });

  it.each<[string, JournalOp]>([
    ['an edit', EDIT],
    ['an element added', { op: 'add', model: 'Bus', params: { idx: 9, Vn: 110 } }],
    ['an undo', { op: 'undo' }],
    ['going back to the file', { op: 'reload' }],
  ])('is over every result after %s', (_name, op) => {
    act(() => ROUTINES.forEach((routine) => PRODUCE[routine]()));
    renderAll();
    change(op);
    for (const routine of ROUTINES) expect(note(routine), routine).toHaveTextContent(TEXT);
    // The results themselves are where they were.
    expect(usePflowStore.getState().lastRun).not.toBeNull();
    expect(useAnalyzeStore.getState().eigResult).not.toBeNull();
    expect(useRunsStore.getState().activeRunId).not.toBeNull();
  });

  it.each(ROUTINES)('goes with the next result of %s, and stays over the others', (routine) => {
    act(() => ROUTINES.forEach((each) => PRODUCE[each]()));
    renderAll();
    change();
    act(() => PRODUCE[routine]());
    for (const each of ROUTINES) {
      if (each === routine) expect(note(each), each).toBeNull();
      else expect(note(each), each).not.toBeNull();
    }
  });

  it('starts the routine from its button', async () => {
    const warning = vi.spyOn(toast, 'warning');
    act(() => solved());
    renderAll();
    change();
    const before = useRunModeStore.getState().runRequest;
    await userEvent.click(screen.getByRole('button', { name: 'Run PF' }));
    expect(useRunModeStore.getState().activeRoutine).toBe('pflow');
    expect(useRunModeStore.getState().runRequest).not.toEqual(before);
    expect(warning).not.toHaveBeenCalled();
  });

  it('opens the form of a QV curve, which asks for a bus, and runs nothing', async () => {
    act(() => useAnalyzeStore.getState().setCpfResult({ mode: 'qv' } as unknown as CpfResult));
    renderAll();
    change();
    const before = useRunModeStore.getState().runRequest;
    await userEvent.click(screen.getByRole('button', { name: 'QV curve…' }));
    expect(useAnalyzeStore.getState().activeCpfSubMode).toBe('qv');
    expect(useRunModeStore.getState().runRequest).toEqual(before);
  });
});
