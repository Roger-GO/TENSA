import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { ResultsDrawer } from '@/components/shell/ResultsDrawer';
import { DEFAULT_LAYOUT, useLayoutStore } from '@/store/layout';

const pflowLoaded = vi.fn();
vi.mock('@/components/pflow/PflowPanel', () => {
  pflowLoaded();
  return { PflowResults: () => <div data-testid="pflow-results-stub" /> };
});
vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return { ...actual, useCurrentTopology: () => null };
});

function wrapper({ children }: { children: ReactNode }) {
  return <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  pflowLoaded.mockClear();
  useLayoutStore.setState({ ...DEFAULT_LAYOUT, resultsCollapsed: true });
});
afterEach(() => cleanup());

describe('Results panel lazy loading', () => {
  it('loads a result panel only when its tab is first shown', async () => {
    const user = userEvent.setup();
    render(<ResultsDrawer />, { wrapper });
    expect(pflowLoaded).not.toHaveBeenCalled();
    await user.click(screen.getByTestId('results-drawer-tab-pf'));
    expect(await screen.findByTestId('pflow-results-stub')).toBeInTheDocument();
    expect(pflowLoaded).toHaveBeenCalledTimes(1);
  });
});
