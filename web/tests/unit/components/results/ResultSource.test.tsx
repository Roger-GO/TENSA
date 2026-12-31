import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { PflowResult } from '@/api/types';
import { DiagramSource, ResultSource } from '@/components/results/ResultSource';
import { useAnimationStore } from '@/store/animation';
import { usePflowStore } from '@/store/pflow';
import { useRunsStore } from '@/store/runs';

const flow = (engine: string, over: Partial<PflowResult> = {}) =>
  ({
    engine,
    run_id: engine,
    converged: true,
    iterations: 3,
    mismatch: 0,
    bus_voltages: {},
    bus_angles: {},
    summary: {},
    ...over,
  }) as unknown as PflowResult;

beforeEach(() => {
  usePflowStore.getState().clearPflow();
  useRunsStore.getState().clearRuns();
  useAnimationStore.getState().clearAll();
});
afterEach(cleanup);

describe('ResultSource', () => {
  it('names the engine of the only result', () => {
    usePflowStore.getState().setLastRun(flow('pandapower'));
    render(<ResultSource routine="pflow" />);
    expect(screen.getByText('Result from pandapower')).toBeVisible();
    expect(screen.queryByRole('combobox')).toBeNull();
  });

  it('puts the result of the engine that is picked on the page', async () => {
    usePflowStore.getState().setLastRun(flow('andes'));
    usePflowStore.getState().keep(flow('veragrid'));
    render(<ResultSource routine="pflow" />);
    const pick = screen.getByRole('combobox', { name: 'Result from' });
    expect(pick).toHaveValue('andes');
    await userEvent.selectOptions(pick, 'VeraGrid');
    expect(usePflowStore.getState().lastRun?.engine).toBe('veragrid');
  });

  it('says that the values are the end of a run, and offers the power flow', async () => {
    usePflowStore.getState().setLastRun(flow('andes'));
    useRunsStore.getState().startRun({ runId: 'r1', tf: 1, columnNames: [], engine: 'veragrid' });
    usePflowStore.getState().setLastRun(flow('veragrid', { run_id: 'r1', summary: null }));
    render(<ResultSource routine="pflow" />);
    const pick = screen.getByRole('combobox', { name: /End of TDS #\d+ \(VeraGrid\)/ });
    await userEvent.selectOptions(pick, 'ANDES');
    expect(screen.getByText('Result from ANDES')).toBeVisible();
  });

  it('says nothing without a result', () => {
    const { container } = render(<ResultSource routine="cpf" />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe('DiagramSource', () => {
  it('names the run whose voltages are on the diagram, and then the power flow', () => {
    usePflowStore.getState().setLastRun(flow('andes'));
    useRunsStore.getState().startRun({ runId: 'r1', tf: 1, columnNames: [], engine: 'sienna' });
    useAnimationStore.setState({ busOverlayByRun: { r1: new Map() } });
    const { rerender } = render(<DiagramSource />);
    expect(screen.getByTestId('diagram-source-run')).toHaveTextContent(/TDS #\d+ \(Sienna\)/);
    useAnimationStore.getState().clearAll();
    rerender(<DiagramSource />);
    expect(screen.getByText('Power flow from ANDES')).toBeVisible();
  });
});
