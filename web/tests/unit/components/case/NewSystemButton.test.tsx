/**
 * NewSystemButton: a system with nothing in it, from the Project tab.
 *
 * - It asks for the frequency and the base in one dialog; Enter starts with 60 Hz and
 *   100 MVA.
 * - With a system open the same dialog says that it goes, and the server is told to
 *   put the new one in its place.
 * - What the system was started with stays with the open case.
 * - A refusal of the server is said under the button.
 */
import { beforeAll, describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';

import { NewSystemButton } from '@/components/case/NewSystemButton';
import { useSessionStore } from '@/store/session';
import { useCaseStore } from '@/store/case';
import { parseSessionId, parseWorkspacePath } from '@/api/types';
import type { ProblemDetails, TopologySummary } from '@/api/types';

const postSpy = vi.fn();
type PostResolver = () => Promise<unknown>;
let nextPost: PostResolver = () =>
  Promise.resolve({
    session_id: 'test-session-id',
    topology: emptyTopology(),
  });

function emptyTopology(): TopologySummary {
  return {
    state: 'pre-setup',
    buses: [],
    lines: [],
    transformers: [],
    generators: [],
    loads: [],
    shunts: [],
  };
}

function makeProblemDetails(status: number, detail: string): ProblemDetails {
  return {
    type: 'about:blank',
    title: `HTTP ${status}`,
    status,
    detail,
    instance: null,
  };
}

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client');
  return {
    ...actual,
    andesClient: {
      get: vi.fn(),
      put: vi.fn(),
      delete: vi.fn(),
      post: (path: string, options?: { body?: unknown }) => {
        postSpy(path, options?.body);
        return nextPost();
      },
    },
  };
});

function withQueryClient(ui: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{ui}</QueryClientProvider>;
}

beforeEach(() => {
  postSpy.mockClear();
  nextPost = () =>
    Promise.resolve({
      session_id: 'test-session-id',
      topology: emptyTopology(),
    });
  useSessionStore.setState({ sessionId: parseSessionId('test-session-id') });
  useCaseStore.setState({
    selection: null,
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

// The dialog is a chunk of its own: read once here, so no test waits for it.
beforeAll(async () => {
  await import('@/components/case/NewSystemDialog');
});

describe('<NewSystemButton />', () => {
  it('renders the "New system" button enabled when a session exists', () => {
    render(withQueryClient(<NewSystemButton />));
    const btn = screen.getByTestId('new-system-button');
    expect(btn).toBeInTheDocument();
    expect(btn).toHaveTextContent(/New system/i);
    expect(btn).toBeEnabled();
  });

  it('disables the button when there is no sessionId', () => {
    useSessionStore.setState({ sessionId: null });
    render(withQueryClient(<NewSystemButton />));
    expect(screen.getByTestId('new-system-button')).toBeDisabled();
  });

  const press = async () => {
    await userEvent.click(screen.getByTestId('new-system-button'));
    return await screen.findByRole('dialog', { name: 'New system' });
  };
  const sent = () => postSpy.mock.calls[0]?.[1] as unknown;

  it('asks before it starts anything, and Enter starts with 60 Hz and 100 MVA', async () => {
    render(withQueryClient(<NewSystemButton />));
    const dialog = await press();
    expect(postSpy).not.toHaveBeenCalled();
    // Nothing is open, so nothing goes.
    expect(screen.queryByTestId('new-system-replaces')).not.toBeInTheDocument();
    expect(within(dialog).getByLabelText('60 Hz')).toBeChecked();
    expect(within(dialog).getByLabelText('System base (MVA)')).toHaveValue('100');
    await userEvent.keyboard('{Enter}');
    await waitFor(() => expect(postSpy).toHaveBeenCalledTimes(1));
    expect(postSpy.mock.calls[0]?.[0]).toContain('/sessions/test-session-id/blank');
    expect(sent()).toEqual({ freq_hz: 60, base_mva: 100 });
    await waitFor(() =>
      expect(useCaseStore.getState().selection).toEqual({
        primaryPath: null,
        addfiles: [],
        blank: true,
        freqHz: 60,
        baseMva: 100,
      }),
    );
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('starts a 50 Hz system on the base that was typed', async () => {
    render(withQueryClient(<NewSystemButton />));
    const dialog = await press();
    await userEvent.click(within(dialog).getByLabelText('50 Hz'));
    const base = within(dialog).getByLabelText('System base (MVA)');
    await userEvent.clear(base);
    await userEvent.type(base, '1000{Enter}');
    await waitFor(() => expect(sent()).toEqual({ freq_hz: 50, base_mva: 1000 }));
    await waitFor(() =>
      expect(useCaseStore.getState().selection).toMatchObject({ freqHz: 50, baseMva: 1000 }),
    );
  });

  it('takes another frequency, and none that is no frequency', async () => {
    render(withQueryClient(<NewSystemButton />));
    const dialog = await press();
    await userEvent.click(within(dialog).getByLabelText('Another value'));
    // Not called wrong before it was filled in.
    expect(within(dialog).queryByRole('alert')).not.toBeInTheDocument();
    const start = within(dialog).getByTestId('new-system-start');
    await userEvent.click(start);
    expect(within(dialog).getByRole('alert')).toHaveTextContent('Enter a frequency above 0');
    const field = within(dialog).getByLabelText('Frequency (Hz)');
    await userEvent.type(field, '0');
    await userEvent.click(start);
    expect(postSpy).not.toHaveBeenCalled();
    await userEvent.clear(field);
    await userEvent.type(field, '16.7');
    await userEvent.click(start);
    await waitFor(() => expect(sent()).toEqual({ freq_hz: 16.7, base_mva: 100 }));
  });

  it.each(['', '0', '-5', 'ten', '2e6'])('starts nothing on a base of "%s"', async (text) => {
    render(withQueryClient(<NewSystemButton />));
    const dialog = await press();
    const base = within(dialog).getByLabelText('System base (MVA)');
    await userEvent.clear(base);
    if (text !== '') await userEvent.type(base, text);
    await userEvent.click(within(dialog).getByTestId('new-system-start'));
    expect(within(dialog).getByRole('alert')).toHaveTextContent('Enter a base above 0');
    expect(postSpy).not.toHaveBeenCalled();
  });

  it('with a case open, says in the same dialog that it goes, and replaces it', async () => {
    useCaseStore.setState({
      selection: { primaryPath: parseWorkspacePath('ieee14.raw'), addfiles: [] },
    });
    render(withQueryClient(<NewSystemButton />));
    await press();
    expect(screen.getAllByRole('dialog')).toHaveLength(1);
    expect(screen.getByTestId('new-system-replaces')).toHaveTextContent(
      'The open system, its results and the edits you have not saved go. Its file stays as it is.',
    );
    await userEvent.click(screen.getByTestId('new-system-start'));
    // The server refuses an empty system over an open one unless it is told to.
    await waitFor(() => expect(sent()).toEqual({ replace: true, freq_hz: 60, base_mva: 100 }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('names no file for a system that was built here', async () => {
    useCaseStore.setState({ selection: { primaryPath: null, addfiles: [], blank: true } });
    render(withQueryClient(<NewSystemButton />));
    await press();
    expect(screen.getByTestId('new-system-replaces')).not.toHaveTextContent('file');
  });

  it('Cancel starts nothing, and what was typed is not there the next time', async () => {
    render(withQueryClient(<NewSystemButton />));
    let dialog = await press();
    await userEvent.click(within(dialog).getByLabelText('50 Hz'));
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(postSpy).not.toHaveBeenCalled();
    dialog = await press();
    expect(within(dialog).getByLabelText('60 Hz')).toBeChecked();
  });

  it('on a 409 from the substrate, surfaces the explanatory error inline', async () => {
    const { ProblemDetailsError } = await import('@/api/client');
    nextPost = () =>
      Promise.reject(
        new ProblemDetailsError(makeProblemDetails(409, 'A System is already loaded')),
      );
    render(withQueryClient(<NewSystemButton />));
    await press();
    await userEvent.keyboard('{Enter}');
    await waitFor(() => {
      expect(screen.getByTestId('new-system-error')).toBeInTheDocument();
    });
    expect(screen.getByTestId('new-system-error')).toHaveTextContent(/already loaded/i);
  });

  it('on a generic error, surfaces the message inline', async () => {
    nextPost = () => Promise.reject(new Error('Network down'));
    render(withQueryClient(<NewSystemButton />));
    await press();
    await userEvent.keyboard('{Enter}');
    await waitFor(() => {
      expect(screen.getByTestId('new-system-error')).toHaveTextContent(/Network down/);
    });
  });
});
