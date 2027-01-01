import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import {
  CpfResults,
  CpfSetup,
  EigResults,
  EigSetup,
  SeResults,
  SeSetup,
} from '@/components/analyze/AnalyzePanel';
import { PflowResults, PflowSetup } from '@/components/pflow/PflowPanel';
import { TdsSetup } from '@/components/tds/TdsSetup';
import { DEFAULT_EIG_FILTER, DEFAULT_SE_FORM, useAnalyzeStore } from '@/store/analyze';
import { useRunModeStore } from '@/store/runMode';
import { usePflowStore } from '@/store/pflow';
import { usePflowHistoryStore } from '@/store/pflowHistory';
import { useSessionStore } from '@/store/session';
import { useCaseStore } from '@/store/case';
import { parseSessionId, parseWorkspacePath } from '@/api/types';
import type { PflowResult } from '@/api/types';
import type { ElementNames } from '@/lib/elementNames';

const NAMES: ElementNames = { buses: {}, lines: {}, generators: {}, loads: {} };

const eigMutate = vi.fn();
const cpfMutate = vi.fn();
const seMutate = vi.fn();
const generateMutate = vi.fn();

function mutation(mutate: ReturnType<typeof vi.fn>) {
  return {
    mutate,
    error: null,
    isPending: false,
    isError: false,
    data: undefined,
    variables: undefined,
  };
}

vi.mock('@/api/queries', () => ({
  useEigRun: () => mutation(eigMutate),
  useCpfRun: () => mutation(cpfMutate),
  useSeRun: () => mutation(seMutate),
  useSeGenerateMeasurements: () => mutation(generateMutate),
  useCurrentTopology: () => null,
  usePflowRun: () => mutation(vi.fn()),
  useRunPflow: () => mutation(vi.fn()),
  useReloadCase: () => mutation(vi.fn()),
  useSessionEngines: () => ({ data: null }),
}));

vi.mock('@/components/analyze/EIGScatter', () => ({
  EIGScatter: () => <div data-testid="eig-scatter-result" />,
}));
vi.mock('@/components/analyze/EIGParticipationTable', () => ({
  EIGParticipationTable: () => <div data-testid="eig-participation-result" />,
}));
vi.mock('@/components/analyze/EIGDampingChart', () => ({
  EIGDampingChart: () => <div data-testid="eig-damping-result" />,
}));
vi.mock('@/components/analyze/EigSweepPanel', () => ({
  EigSweepSetup: () => <div data-testid="eig-sweep-setup" />,
  EigSweepResults: () => <div data-testid="eig-sweep-result" />,
}));
vi.mock('@/components/analyze/CPFCurveChart', () => ({
  CPFCurveChart: () => <div data-testid="cpf-curve-result" />,
}));
vi.mock('@/components/analyze/CpfGeneratorPanel', () => ({
  CpfGeneratorPanel: () => <div data-testid="cpf-generator-result" />,
}));
vi.mock('@/components/analyze/SEResidualChart', () => ({
  SEResidualChart: () => <div data-testid="se-residual-result" />,
}));
vi.mock('@/components/pflow/PflowComparePanel', () => ({
  PflowComparePanel: () => <div data-testid="pflow-compare-result" />,
}));
vi.mock('@/components/tds/DaeVariablePicker', () => ({
  DaeVariablePicker: () => null,
}));
vi.mock('@/components/tds/ControllersEditor', () => ({
  ControllersEditor: () => null,
}));

const PF: PflowResult = {
  engine: 'andes',
  run_id: 'pf-1',
  converged: true,
  iterations: 3,
  mismatch: 1e-8,
  bus_voltages: {},
  bus_angles: {},
  line_flows: {},
  generator_outputs: {},
  load_consumption: {},
};

function renderWithClient(ui: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

beforeEach(() => {
  vi.clearAllMocks();
  useAnalyzeStore.setState({
    eigResult: null,
    cpfResult: null,
    seResult: null,
    seMeasurementsCount: null,
    activeCpfSubMode: 'nose',
    filter: { ...DEFAULT_EIG_FILTER },
    seForm: { ...DEFAULT_SE_FORM },
    seRunStatus: 'idle',
    seLastRunOptions: null,
  });
  usePflowStore.getState().setLastRun(PF);
  useSessionStore.setState({ sessionId: parseSessionId('sess-1') });
  useCaseStore.setState({
    selection: { primaryPath: parseWorkspacePath('ieee14.raw'), addfiles: [] },
    topology: null,
  });
  useRunModeStore.setState({ runRequest: null });
  usePflowHistoryStore.getState().clear();
});

afterEach(() => {
  useRunModeStore.setState({ runRequest: null });
  usePflowHistoryStore.getState().clear();
});

describe('routine setup and results split', () => {
  it('EIG setup renders no result and EIG results render no Run button', () => {
    const { unmount } = renderWithClient(<EigSetup />);
    expect(screen.queryByTestId('eig-scatter-result')).not.toBeInTheDocument();
    expect(screen.queryByTestId('eig-sweep-result')).not.toBeInTheDocument();
    unmount();
    renderWithClient(<EigResults />);
    expect(screen.queryByTestId('eig-sweep-setup')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /run eig/i })).not.toBeInTheDocument();
  });

  it('CPF setup renders no result and CPF results render no Run button', () => {
    const { unmount } = renderWithClient(<CpfSetup />);
    expect(screen.queryByTestId('cpf-curve-result')).not.toBeInTheDocument();
    expect(screen.queryByTestId('cpf-generator-result')).not.toBeInTheDocument();
    expect(screen.queryByTestId('cpf-summary')).not.toBeInTheDocument();
    unmount();
    renderWithClient(<CpfResults />);
    expect(screen.queryByRole('button', { name: /run cpf/i })).not.toBeInTheDocument();
  });

  it('SE setup renders no result and SE results render no Run button', () => {
    const { unmount } = renderWithClient(<SeSetup />);
    expect(screen.queryByTestId('se-residual-result')).not.toBeInTheDocument();
    expect(screen.queryByTestId('se-chi-squared')).not.toBeInTheDocument();
    unmount();
    renderWithClient(<SeResults />);
    expect(screen.queryByRole('button', { name: /run se/i })).not.toBeInTheDocument();
  });

  it('power-flow setup renders no summary and its results render no Run button', () => {
    const { unmount } = renderWithClient(<PflowSetup />);
    expect(screen.queryByTestId('pflow-summary')).not.toBeInTheDocument();
    unmount();
    renderWithClient(<PflowResults />);
    expect(screen.queryByRole('button', { name: /run pf/i })).not.toBeInTheDocument();
  });

  it('TDS setup holds the configuration and no results', () => {
    renderWithClient(<TdsSetup />);
    expect(screen.getByTestId('tds-config-panel')).toBeInTheDocument();
    expect(screen.queryByTestId('pflow-summary')).not.toBeInTheDocument();
    expect(screen.queryByTestId('se-residual-result')).not.toBeInTheDocument();
  });

  it.each([
    ['eig', <EigSetup />, eigMutate],
    ['cpf', <CpfSetup />, cpfMutate],
  ] as const)(
    'a requested %s run starts with only its setup mounted',
    async (routine, ui, mutate) => {
      renderWithClient(ui);
      act(() => useRunModeStore.getState().requestRun(routine));
      await waitFor(() => expect(mutate).toHaveBeenCalledTimes(1));
      expect(useRunModeStore.getState().runRequest).toBeNull();
    },
  );

  it('a requested SE run starts with only its setup mounted', async () => {
    useAnalyzeStore.setState({ seMeasurementsCount: 4 });
    renderWithClient(<SeSetup />);
    act(() => useRunModeStore.getState().requestRun('se'));
    await waitFor(() => expect(seMutate).toHaveBeenCalledTimes(1));
  });

  it('shows the comparison section with two kept power flows, closed at first', () => {
    usePflowHistoryStore.getState().record(PF, { caseName: 'one', names: NAMES });
    usePflowHistoryStore
      .getState()
      .record({ ...PF, run_id: 'pf-2' }, { caseName: 'one', names: NAMES });
    renderWithClient(<PflowResults />);
    const section = screen.getByTestId('pflow-results-compare');
    expect(section).not.toHaveAttribute('open');
    expect(screen.getByText('Compare with an earlier power flow')).toBeInTheDocument();
  });

  it('does not show the comparison section with one kept power flow', () => {
    usePflowHistoryStore.getState().record(PF, { caseName: 'one', names: NAMES });
    renderWithClient(<PflowResults />);
    expect(screen.queryByTestId('pflow-results-compare')).not.toBeInTheDocument();
  });
});
