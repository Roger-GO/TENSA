import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { ResultsView } from '@/components/shell/ResultsView';
import { DEFAULT_LAYOUT, useLayoutStore } from '@/store/layout';
import { useAnalysesStore } from '@/store/analyses';
import { useAnalyzeStore } from '@/store/analyze';
import { usePflowStore } from '@/store/pflow';
import { usePflowHistoryStore } from '@/store/pflowHistory';
import { useRunsStore } from '@/store/runs';
import type { RunAnalysisRequest, RunAnalysisResponse } from '@/api/analysisTypes';

vi.mock('@/components/analyses/PflowResults', () => ({
  PflowResults: () => <div data-testid="pflow-results-stub" />,
}));

function wrapper({ children }: { children: ReactNode }) {
  return <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  useLayoutStore.setState({ ...DEFAULT_LAYOUT, resultsViewActive: true });
  useAnalysesStore.getState().clear();
  useAnalyzeStore.setState({ eigResult: null, cpfResult: null, seResult: null });
  usePflowStore.setState({ lastRun: null });
  usePflowHistoryStore.getState().clear();
  useRunsStore.setState({ runs: {}, activeRunId: null, overlayRunIds: new Set<string>() });
});
afterEach(() => cleanup());

describe('whole-window Results', () => {
  it('is empty until a run answers', () => {
    render(<ResultsView />, { wrapper });
    expect(screen.getByText('No results yet')).toBeInTheDocument();
  });

  it('counts a multi-engine analysis run as a result', async () => {
    useAnalysesStore
      .getState()
      .setRun(
        { routine: 'pflow', engines: ['andes'] } as RunAnalysisRequest,
        { routine: 'pflow', outcomes: [], comparisons: [] } as RunAnalysisResponse,
      );
    render(<ResultsView />, { wrapper });
    expect(screen.queryByText('No results yet')).toBeNull();
    expect(await screen.findByTestId('results-drawer')).toBeInTheDocument();
  });

  it('leaves from the header', async () => {
    const user = userEvent.setup();
    render(<ResultsView />, { wrapper });
    await user.click(screen.getByTestId('results-view-exit'));
    expect(useLayoutStore.getState().resultsViewActive).toBe(false);
  });
});
