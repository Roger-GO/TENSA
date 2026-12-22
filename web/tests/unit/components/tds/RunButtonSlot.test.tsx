/**
 * The run control of the page drawn in the setup of the analysis it runs: which run
 * it is follows the setup, and the way out of a run is in the top bar whatever the
 * Analysis tab shows.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { andesClient } from '@/api/client';
import { parseRunId } from '@/api/types';
import { RunSlot } from '@/components/analyses/RunSlot';
import { RunButton } from '@/components/tds/RunButton';
import { useCaseStore } from '@/store/case';
import { useRunsStore } from '@/store/runs';
import { useSessionStore } from '@/store/session';
import { RING } from '../../helpers/analyses';

const post = vi.spyOn(andesClient, 'post');

function Page({ setup }: { setup: 'pf' | 'tds' | null }) {
  return (
    <QueryClientProvider client={new QueryClient()}>
      <div data-testid="top-bar">
        <RunButton slotted />
      </div>
      <div data-testid="setup">{setup === null ? null : <RunSlot key={setup} mode={setup} />}</div>
    </QueryClientProvider>
  );
}

function startRun() {
  act(() =>
    useRunsStore
      .getState()
      .startRun({ runId: parseRunId('run-1'), tf: 10, columnNames: [], bases: undefined } as never),
  );
}

beforeEach(() => {
  post.mockResolvedValue({} as never);
  useSessionStore.setState({ sessionId: 'sess-1' as never });
  useCaseStore.setState({
    selection: { primaryPath: 'ring.xlsx' as never, addfiles: [] },
    topology: RING,
  });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  useRunsStore.getState().clearRuns();
  useCaseStore.setState({ selection: null, topology: null });
  useSessionStore.setState({ sessionId: null });
});

describe('<RunButton slotted />', () => {
  it('draws the run of the setup in it, with no mode to choose', () => {
    const { rerender } = render(<Page setup="pf" />);
    const setup = within(screen.getByTestId('setup'));
    expect(setup.getByTestId('run-pflow-button')).toBeInTheDocument();
    expect(screen.queryByTestId('run-mode-selector')).toBeNull();
    expect(screen.getByTestId('top-bar')).toBeEmptyDOMElement();
    rerender(<Page setup="tds" />);
    expect(setup.getByTestId('run-tds-button')).toBeInTheDocument();
    expect(setup.queryByTestId('run-pflow-button')).toBeNull();
  });

  it('draws nothing while no setup has a place for it', () => {
    render(<Page setup={null} />);
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('stops a run from the top bar, whatever the Analysis tab shows', async () => {
    render(<Page setup={null} />);
    startRun();
    await userEvent.click(screen.getByRole('button', { name: 'Stop run' }));
    expect(post.mock.calls[0]?.[0]).toContain('/abort');
  });

  it('gives the system back from the top bar once a run has finished', async () => {
    render(<Page setup="pf" />);
    startRun();
    act(() => useRunsStore.getState().markRunDone('run-1', 10, true));
    expect(screen.queryByRole('button', { name: 'Stop run' })).toBeNull();
    await userEvent.click(screen.getByTestId('top-bar-reset-run'));
    expect(post.mock.calls[0]?.[0]).toContain('/reload');
  });
});
