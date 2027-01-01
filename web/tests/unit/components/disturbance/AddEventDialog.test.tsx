/**
 * AddEventDialog — open/close, onSave, edit-mode prefill, save gating
 * on validity.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';

import { AddEventDialog } from '@/components/disturbance/AddEventDialog';
import { blankFault } from '@/lib/disturbances';
import type { TopologySummary } from '@/api/types';

let MOCK_TOPOLOGY: TopologySummary | null = null;

vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return {
    ...actual,
    useCurrentTopology: () => MOCK_TOPOLOGY,
    useTopologySchema: () => ({ data: undefined }),
    useAlterableParams: () => ({ data: { model: '', params: [] }, isLoading: false }),
  };
});

function withQueryClient(ui: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{ui}</QueryClientProvider>;
}

beforeEach(() => {
  MOCK_TOPOLOGY = {
    state: 'pre-setup',
    buses: [
      { idx: '1', name: 'BUS1', kind: 'Bus', key: 'bus:1', params: {} },
      { idx: '5', name: 'BUS5', kind: 'Bus', key: 'bus:5', params: {} },
    ],
    lines: [],
    transformers: [],
    generators: [],
    loads: [],
    shunts: [],
  };
});

describe('<AddEventDialog />', () => {
  it('renders nothing when open=false', () => {
    render(
      withQueryClient(<AddEventDialog open={false} onOpenChange={() => {}} onSave={() => {}} />),
    );
    expect(screen.queryByTestId('add-event-dialog')).toBeNull();
  });

  it('opens with a blank fault by default and shows the kind picker', () => {
    render(withQueryClient(<AddEventDialog open onOpenChange={() => {}} onSave={() => {}} />));
    expect(screen.getByTestId('add-event-dialog')).toBeInTheDocument();
    expect(screen.getByTestId('disturbance-kind')).toBeInTheDocument();
    expect(screen.getByTestId('fault-form')).toBeInTheDocument();
  });

  it('save is disabled while the form is invalid (e.g., empty bus)', async () => {
    render(withQueryClient(<AddEventDialog open onOpenChange={() => {}} onSave={() => {}} />));
    const save = screen.getByTestId('add-event-save');
    // A fresh fault is on no bus.
    await waitFor(() => expect(save).toBeDisabled());
  });

  it('Enter in a field adds a valid spec, and does nothing with an invalid one', async () => {
    const user = userEvent.setup();
    const onSave = vi.fn();
    render(withQueryClient(<AddEventDialog open onOpenChange={() => {}} onSave={onSave} />));
    const reactance = screen.getByLabelText(/reactance/);
    await waitFor(() => expect(screen.getByTestId('add-event-save')).toBeDisabled());
    await user.type(reactance, '{Enter}');
    expect(onSave).not.toHaveBeenCalled();
    await user.selectOptions(screen.getByTestId('bus-idx-select'), '5');
    await waitFor(() => expect(screen.getByTestId('add-event-save')).toBeEnabled());
    await user.type(reactance, '{Enter}');
    expect(onSave).toHaveBeenCalledTimes(1);
  });

  it('save fires onSave + closes the dialog on a valid spec', async () => {
    const user = userEvent.setup();
    const onSave = vi.fn();
    const onOpenChange = vi.fn();
    render(withQueryClient(<AddEventDialog open onOpenChange={onOpenChange} onSave={onSave} />));
    // Pick a bus to make the form valid.
    await user.selectOptions(screen.getByTestId('bus-idx-select'), '5');
    await waitFor(() => expect(screen.getByTestId('add-event-save')).not.toBeDisabled());
    await user.click(screen.getByTestId('add-event-save'));
    expect(onSave).toHaveBeenCalled();
    expect(onSave).toHaveBeenCalledWith(blankFault('bus:5'));
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it('cancel closes without firing onSave', async () => {
    const user = userEvent.setup();
    const onSave = vi.fn();
    const onOpenChange = vi.fn();
    render(withQueryClient(<AddEventDialog open onOpenChange={onOpenChange} onSave={onSave} />));
    await user.click(screen.getByTestId('add-event-cancel'));
    expect(onSave).not.toHaveBeenCalled();
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it('opens in edit mode pre-filled with initialSpec; hides the kind picker', () => {
    render(
      withQueryClient(
        <AddEventDialog
          open
          onOpenChange={() => {}}
          onSave={() => {}}
          initialSpec={blankFault('bus:5')}
        />,
      ),
    );
    // Edit mode hides the kind picker.
    expect(screen.queryByTestId('disturbance-kind')).toBeNull();
    // Title: "Edit disturbance".
    expect(screen.getByText(/Edit disturbance/i)).toBeInTheDocument();
  });
});
