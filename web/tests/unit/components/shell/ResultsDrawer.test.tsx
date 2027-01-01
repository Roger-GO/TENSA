import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { ResultsDrawer } from '@/components/shell/ResultsDrawer';
import { DEFAULT_LAYOUT, useLayoutStore } from '@/store/layout';
import { useMessagesStore } from '@/store/messages';
import { usePflowStore } from '@/store/pflow';
import { useHistoryStore } from '@/store/history';
import { usePlotStore } from '@/store/plot';
import { useRunsStore } from '@/store/runs';
import { LIMITS_TOPOLOGY, limitsPflow } from '../../helpers/limitsCase';
import type { TopologySummary } from '@/api/types';

let mockTopology: TopologySummary | null = null;
vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return { ...actual, useCurrentTopology: () => mockTopology };
});
vi.mock('@/components/plots/TimeSeriesPlot', () => ({
  TimeSeriesPlot: ({ toolbar, actions }: { toolbar?: ReactNode; actions?: ReactNode }) => (
    <div data-testid="ts-plot-stub">
      {toolbar}
      {actions}
    </div>
  ),
}));
vi.mock('@/components/plots/ScrubControl', () => ({
  ScrubControl: () => <div data-testid="scrub-stub" />,
}));
vi.mock('@/components/plots/VariableTreePicker', () => ({
  VariableTreePicker: () => <div data-testid="var-picker-stub" />,
}));
vi.mock('@/components/plots/ResponseMetricsPanel', () => ({
  ResponseMetricsPanel: () => <div data-testid="metrics-stub" />,
}));
vi.mock('@/components/pflow/PflowPanel', () => ({
  PflowResults: () => <div data-testid="pflow-results-stub" />,
}));
vi.mock('@/components/analyze/AnalyzePanel', () => ({
  EigResults: () => <div data-testid="eig-results-stub" />,
  CpfResults: () => <div data-testid="cpf-results-stub" />,
  SeResults: () => <div data-testid="se-results-stub" />,
}));

function wrapper({ children }: { children: ReactNode }) {
  return <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  window.localStorage.clear();
  useLayoutStore.setState({ ...DEFAULT_LAYOUT, resultsCollapsed: false });
  useMessagesStore.getState().reset();
  usePflowStore.setState({ lastRun: null, lastSolved: null, isRunning: false, error: null });
  useRunsStore.setState({ runs: {}, activeRunId: null, overlayRunIds: new Set<string>() });
  usePlotStore.setState({ selectedByRun: {} });
  mockTopology = null;
});
afterEach(() => {
  cleanup();
  useHistoryStore.getState().reset();
});

describe('Results bar', () => {
  it('takes the whole window from its own strip, and offers it no more once it has it', async () => {
    const { rerender } = render(<ResultsDrawer />, { wrapper });
    await userEvent.click(
      screen.getByRole('button', { name: 'Give the Results bar the whole window' }),
    );
    expect(useLayoutStore.getState().resultsViewActive).toBe(true);
    rerender(<ResultsDrawer alwaysOpen />);
    expect(screen.queryByTestId('results-drawer-maximize')).toBeNull();
    // Nor a button to shut what is always open.
    expect(screen.queryByTestId('results-drawer-collapse')).toBeNull();
  });

  it('starts with its name and all nine tabs', () => {
    render(<ResultsDrawer />, { wrapper });
    expect(screen.getByTestId('results-drawer-name')).toHaveTextContent('Results');
    expect(screen.getAllByRole('tab').map((tab) => tab.textContent)).toEqual([
      'Plot',
      'Power flow',
      'Eigenvalues',
      'CPF',
      'State estimation',
      'Analyses',
      'Violations',
      'Activity',
      'Messages',
    ]);
  });

  it('opens the chosen result and loads its panel on first show', async () => {
    const user = userEvent.setup();
    render(<ResultsDrawer />, { wrapper });
    expect(await screen.findByTestId('pflow-results-stub')).toBeInTheDocument();
    await user.click(screen.getByTestId('results-drawer-tab-eig'));
    expect(await screen.findByTestId('eig-results-stub')).toBeInTheDocument();
    expect(useLayoutStore.getState().activeResultsTab).toBe('eig');
  });

  it('a collapsed bar shows only its strip and a tab opens it', async () => {
    const user = userEvent.setup();
    useLayoutStore.setState({ resultsCollapsed: true });
    render(<ResultsDrawer />, { wrapper });
    expect(screen.queryByTestId('results-drawer-tab-content-pf')).toBeNull();
    await user.click(screen.getByTestId('results-drawer-tab-cpf'));
    expect(useLayoutStore.getState()).toMatchObject({
      resultsCollapsed: false,
      activeResultsTab: 'cpf',
    });
    expect(await screen.findByTestId('cpf-results-stub')).toBeInTheDocument();
  });

  it('keeps the plot controls that the Analysis tab held', async () => {
    const user = userEvent.setup();
    useLayoutStore.setState({ activeResultsTab: 'plot' });
    render(<ResultsDrawer />, { wrapper });
    expect(await screen.findByTestId('ts-plot-stub')).toBeInTheDocument();
    const toggle = screen.getByTestId('plot-variables-toggle');
    expect(toggle).toHaveAccessibleName('Choose variables · 0 selected');
    await user.click(toggle);
    expect(screen.getByTestId('var-picker-stub').parentElement).not.toHaveClass('hidden');
    await user.click(screen.getByRole('button', { name: 'Run history' }));
    expect(useHistoryStore.getState().drawerOpen).toBe(true);
  });

  it('scrolls the results that are laid out at their own height', () => {
    render(<ResultsDrawer />, { wrapper });
    // jsdom lays nothing out, so the class is what can be held here.
    for (const tab of ['pf', 'eig', 'cpf', 'se']) {
      expect(screen.getByTestId(`results-drawer-tab-content-${tab}`)).toHaveClass('overflow-auto');
    }
    // The plot has the height of the bar and scrolls nothing.
    expect(screen.getByTestId('results-drawer-tab-content-plot')).not.toHaveClass('overflow-auto');
  });

  it('counts violations beside their tab', async () => {
    mockTopology = LIMITS_TOPOLOGY;
    usePflowStore.setState({ lastRun: limitsPflow(), lastSolved: limitsPflow() });
    render(<ResultsDrawer />, { wrapper });
    // Loaded with the first result there is to judge.
    expect(await screen.findByTestId('violations-tab-count')).toHaveTextContent('4');
    expect(screen.getByTestId('results-drawer-tab-violations')).toContainElement(
      screen.getByTestId('violations-tab-count'),
    );
  });

  it('counts warnings and errors beside Messages', () => {
    useMessagesStore.getState().receive('sess-1', {
      messages: [
        { seq: 1, time: 1, level: 'warning', logger: 'andes', source: 'pf', text: 'w', repeat: 1 },
        { seq: 2, time: 2, level: 'error', logger: 'andes', source: 'pf', text: 'e', repeat: 1 },
      ],
      first_seq: 1,
      last_seq: 2,
      next_after: 2,
      dropped: 0,
    });
    render(<ResultsDrawer />, { wrapper });
    expect(screen.getByTestId('messages-tab-count')).toHaveTextContent('2');
    expect(screen.getByTestId('messages-tab-count')).toHaveAttribute('title', '1 error, 1 warning');
  });
});
