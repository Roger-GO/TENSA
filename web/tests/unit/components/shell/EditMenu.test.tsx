/**
 * Tests for `<EditMenu />`.
 *
 * Unit 9 of the v2.0 polish plan refactored this menu to derive items
 * from the shared command registry instead of embedding
 * `<WorkflowToolbar />`. The menu now renders one
 * `<TopBarMenuItem />` per command in the `edit` group.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';

import type { TopologySummary } from '@/api/types';
import { EditMenu } from '@/components/shell/EditMenu';
import { useSessionStore } from '@/store/session';
import { useCaseStore } from '@/store/case';
import { useEditJournalStore } from '@/store/editJournal';
import { parseSessionId, parseWorkspacePath } from '@/api/types';

let MOCK_TOPOLOGY: TopologySummary | null = null;

vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return {
    ...actual,
    useCurrentTopology: () => MOCK_TOPOLOGY,
  };
});

function withProviders(ui: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{ui}</QueryClientProvider>;
}

beforeEach(() => {
  MOCK_TOPOLOGY = {
    state: 'pre-setup',
    buses: [],
    lines: [],
    transformers: [],
    generators: [],
    loads: [],
    shunts: [],
  };
  useSessionStore.setState({
    sessionId: parseSessionId('test-session-id'),
    recoveryInProgress: false,
    recoveryFailed: false,
    recoveryAttempts: [],
    recoveryStuckSince: null,
  });
  useCaseStore.setState({
    selection: {
      primaryPath: parseWorkspacePath('cases/ieee14.raw'),
      addfiles: [],
    },
    topology: null,
    layoutSidecar: null,
    selectedElement: null,
    addPanelOpen: false,
    addPanelKind: null,
    addPanelDirty: false,
    dragOverrides: {},
    pendingDependents: [],
  });
});

afterEach(() => {
  cleanup();
});

describe('<EditMenu />', () => {
  it('mounts the trigger button', () => {
    render(withProviders(<EditMenu />));
    expect(screen.getByTestId('topbar-menu-edit-trigger')).toBeInTheDocument();
  });

  it('opens on click and surfaces the Undo + Reload registry commands', async () => {
    const user = userEvent.setup();
    render(withProviders(<EditMenu />));
    await user.click(screen.getByTestId('topbar-menu-edit-trigger'));
    const content = await screen.findByTestId('topbar-menu-edit-content');
    expect(content).toBeInTheDocument();
    // Items come from the registry (`edit.undo`, `edit.reload`).
    expect(screen.getByTestId('topbar-menu-edit-undo')).toBeInTheDocument();
    expect(screen.getByTestId('topbar-menu-edit-reload')).toBeInTheDocument();
  });

  it('has one Undo and one Redo, each naming the change it would act on', async () => {
    MOCK_TOPOLOGY = {
      ...MOCK_TOPOLOGY!,
      undo: { op: 'delete', model: 'Bus', idx: 3, params: [], also: 4 },
      redo: { op: 'add', model: 'Line', idx: 'L_new', params: [], also: 0 },
    };
    const user = userEvent.setup();
    render(withProviders(<EditMenu />));
    await user.click(screen.getByTestId('topbar-menu-edit-trigger'));
    const undo = await screen.findByTestId('topbar-menu-edit-undo');
    const redo = screen.getByTestId('topbar-menu-edit-redo');
    expect(undo).toHaveTextContent('Undo: delete Bus 3 and 4 more');
    expect(redo).toHaveTextContent('Redo: add Line L_new');
    expect(undo).not.toHaveAttribute('aria-disabled');
    // The hover text says everything Undo takes back, and is on the screen while
    // the pointer is over the item, where a browser's own tooltip is not in the
    // page for anything to read.
    expect(undo.getAttribute('aria-description')).toMatch(/added, changed or deleted/);
    await user.hover(undo);
    expect(await screen.findByRole('tooltip')).toHaveTextContent(/added, changed or deleted/);
  });

  it('lists Undo greyed out, with what to do first, until there is an edit', async () => {
    const user = userEvent.setup();
    render(withProviders(<EditMenu />));
    await user.click(screen.getByTestId('topbar-menu-edit-trigger'));
    const undo = await screen.findByTestId('topbar-menu-edit-undo');
    expect(undo).toHaveAttribute('aria-disabled', 'true');
    expect(undo).toHaveTextContent(
      /Nothing to undo yet. Move something on the diagram, or add, change or delete an element first/,
    );
    // Nothing that is not about edits shows a reason, and Redo stays out.
    expect(screen.getByTestId('topbar-menu-edit-reload')).not.toHaveAttribute('aria-disabled');
    expect(screen.queryByTestId('topbar-menu-edit-redo')).not.toBeInTheDocument();
  });

  it('lists no edit command when no case is open, since there is nothing to edit', async () => {
    MOCK_TOPOLOGY = null;
    const user = userEvent.setup();
    render(withProviders(<EditMenu />));
    await user.click(screen.getByTestId('topbar-menu-edit-trigger'));
    await screen.findByTestId('topbar-menu-edit-content');
    expect(screen.queryByTestId('topbar-menu-edit-undo')).not.toBeInTheDocument();
  });

  it('goes back to the file at once where nothing would be lost, and asks first where edits would', async () => {
    const calls: string[] = [];
    const fetchSpy = vi
      .spyOn(globalThis as unknown as { fetch: typeof fetch }, 'fetch')
      .mockImplementation(async (input) => {
        calls.push(String(input));
        return new Response(JSON.stringify(MOCK_TOPOLOGY), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      });
    try {
      const user = userEvent.setup();
      render(withProviders(<EditMenu />));
      await user.click(screen.getByTestId('topbar-menu-edit-trigger'));
      const back = await screen.findByTestId('topbar-menu-edit-reload');
      expect(back).toHaveTextContent('Go back to the file…');
      await user.click(back);
      await waitFor(() => expect(calls).toEqual(['/api/sessions/test-session-id/reload']));
      expect(screen.queryByTestId('reload-confirm')).not.toBeInTheDocument();

      useEditJournalStore
        .getState()
        .record({ op: 'edit', model: 'PQ', idx: '1', params: { p0: 1 } });
      await user.click(screen.getByTestId('topbar-menu-edit-trigger'));
      await user.click(await screen.findByTestId('topbar-menu-edit-reload'));
      expect(await screen.findByRole('dialog', { name: 'Go back to the file?' })).toBeVisible();
      expect(calls).toHaveLength(1);
      await user.click(screen.getByRole('button', { name: 'Discard changes' }));
      await waitFor(() => expect(calls).toHaveLength(2));
      // The file again, without the edits: not the reload a run makes, which keeps them.
      expect(calls[1]).toBe('/api/sessions/test-session-id/reload');
    } finally {
      fetchSpy.mockRestore();
      useEditJournalStore.getState().reset();
    }
  });

  it('Escape closes the menu', async () => {
    const user = userEvent.setup();
    render(withProviders(<EditMenu />));
    await user.click(screen.getByTestId('topbar-menu-edit-trigger'));
    await screen.findByTestId('topbar-menu-edit-content');
    await user.keyboard('{Escape}');
    await waitFor(() => {
      expect(screen.queryByTestId('topbar-menu-edit-content')).not.toBeInTheDocument();
    });
  });
});
