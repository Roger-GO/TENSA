import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { WorkspaceMenu } from '@/components/shell/WorkspaceMenu';
import { useSessionStore } from '@/store/session';
import { useCaseStore } from '@/store/case';
import { parseSessionId, parseWorkspacePath } from '@/api/types';
import type { EngineList } from '@/api/types';

vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return { ...actual, useCurrentTopology: () => null };
});

const ENGINES = {
  engines: [
    { name: 'andes', available: true, home: true },
    { name: 'sienna', available: true, home: true },
    { name: 'pandapower', available: false, home: true },
    { name: 'veragrid', available: true, home: false },
  ],
} as unknown as EngineList;

function wrapper({ children }: { children: ReactNode }) {
  return <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>;
}

beforeEach(() => {
  useSessionStore.setState({
    sessionId: parseSessionId('sess-1'),
    engine: 'andes',
    previousEngine: null,
    engines: ENGINES,
    recoveryInProgress: false,
    recoveryFailed: false,
  });
  useCaseStore.setState({
    selection: { primaryPath: parseWorkspacePath('ieee14.raw'), addfiles: [] },
  });
});

afterEach(() => {
  cleanup();
  useCaseStore.setState({ selection: null });
  useSessionStore.setState({ sessionId: null, engine: null, engines: null });
});

describe('Open this case with another engine', () => {
  it('lists only an available home engine other than the current one, with its purpose', async () => {
    const user = userEvent.setup();
    render(<WorkspaceMenu />, { wrapper });
    await user.click(screen.getByTestId('topbar-menu-workspace-trigger'));
    const item = await screen.findByTestId('topbar-menu-workspace-open-with-sienna');
    expect(item).toHaveTextContent('Open this case with Sienna...');
    expect(item).toHaveTextContent(
      'Needed only for editing and for the routines this engine alone has.',
    );
    expect(screen.queryByTestId('topbar-menu-workspace-open-with-andes')).toBeNull();
    expect(screen.queryByTestId('topbar-menu-workspace-open-with-pandapower')).toBeNull();
    expect(screen.queryByTestId('topbar-menu-workspace-open-with-veragrid')).toBeNull();
  });

  it('leads to the same confirmation and can be cancelled without switching', async () => {
    const user = userEvent.setup();
    render(<WorkspaceMenu />, { wrapper });
    await user.click(screen.getByTestId('topbar-menu-workspace-trigger'));
    await user.click(await screen.findByTestId('topbar-menu-workspace-open-with-sienna'));
    expect(await screen.findByTestId('switch-engine-confirm')).toHaveTextContent(
      'Switch to Sienna?',
    );
    await user.click(screen.getByTestId('switch-engine-confirm-cancel'));
    expect(screen.queryByTestId('switch-engine-confirm')).toBeNull();
    expect(useSessionStore.getState()).toMatchObject({ sessionId: 'sess-1', engine: 'andes' });
    expect(useCaseStore.getState().selection).not.toBeNull();
  });
});
