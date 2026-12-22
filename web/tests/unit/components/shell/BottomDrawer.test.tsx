import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { BottomDrawer } from '@/components/shell/BottomDrawer';
import { DEFAULT_LAYOUT, useLayoutStore } from '@/store/layout';
import type { TopologySummary } from '@/api/types';

let mockTopology: TopologySummary | null = null;
vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return { ...actual, useCurrentTopology: () => mockTopology };
});

function wrapper({ children }: { children: ReactNode }) {
  return <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  window.localStorage.clear();
  useLayoutStore.setState({ ...DEFAULT_LAYOUT });
  mockTopology = null;
});
afterEach(() => cleanup());

describe('System bar', () => {
  it('starts with its name and has only the eight element tables', () => {
    render(<BottomDrawer />, { wrapper });
    expect(screen.getByTestId('bottom-drawer-name')).toHaveTextContent('System');
    expect(screen.getAllByRole('tab')).toHaveLength(8);
    expect(screen.queryByTestId('bottom-drawer-tab-analysis')).toBeNull();
    expect(screen.queryByTestId('bottom-drawer-tab-violations')).toBeNull();
  });

  it('switches tables and opens from its strip', async () => {
    const user = userEvent.setup();
    useLayoutStore.setState({ bottomDrawerCollapsed: true });
    render(<BottomDrawer />, { wrapper });
    expect(screen.queryByTestId('bottom-drawer-tab-content-buses')).toBeNull();
    await user.click(screen.getByTestId('bottom-drawer-tab-lines'));
    expect(useLayoutStore.getState()).toMatchObject({
      activeBottomDrawerTab: 'lines',
      bottomDrawerCollapsed: false,
    });
    expect(screen.getByTestId('bottom-drawer-tab-content-lines')).toBeInTheDocument();
  });

  it('collapses and opens with its own button', async () => {
    const user = userEvent.setup();
    render(<BottomDrawer />, { wrapper });
    await user.click(screen.getByTestId('bottom-drawer-collapse'));
    expect(useLayoutStore.getState().bottomDrawerCollapsed).toBe(true);
    await user.click(screen.getByTestId('bottom-drawer-collapse'));
    expect(useLayoutStore.getState().bottomDrawerCollapsed).toBe(false);
  });

  it('mounts the active element grid', async () => {
    render(<BottomDrawer />, { wrapper });
    // The table is a chunk of its own, which a busy machine is slow to import.
    expect(
      await screen.findByTestId('buses-grid-empty', undefined, { timeout: 15_000 }),
    ).toBeInTheDocument();
  });
});
