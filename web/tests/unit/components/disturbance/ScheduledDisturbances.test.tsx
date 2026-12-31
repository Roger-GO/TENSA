/**
 * <ScheduledDisturbances />: the sidebar's list of what the next TDS run does
 * to the system, and the way to add a fault to it. Besides the user's own
 * disturbances it lists, read-only, the events the case defines.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';

import { ScheduledDisturbances } from '@/components/disturbance/ScheduledDisturbances';
import { __setUuidFactoryForTests, useDisturbanceStore } from '@/store/disturbance';
import { blankFault } from '@/lib/disturbances';
import { useCaseStore } from '@/store/case';
import { useUiStore } from '@/store/ui';
import type { CaseEvent, DisturbanceSpec, TopologySummary } from '@/api/types';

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

// The dialog's chunk is imported and transformed the first time a test opens
// it, which on a loaded machine takes longer than the default wait. The test
// that waits for it needs as long itself, or it is ended at the default five
// seconds with the wait still running.
const COLD_LOAD_MS = 15_000;
vi.setConfig({ testTimeout: 2 * COLD_LOAD_MS });

function withQueryClient(ui: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{ui}</QueryClientProvider>;
}

let counter = 0;
beforeEach(() => {
  counter = 0;
  __setUuidFactoryForTests(() => `id-${++counter}`);
  useDisturbanceStore.setState({ disturbances: [], dirty: false, committed: false });
  useUiStore.getState().resetTdsConfig();
  // A case can name its buses by other numbers than it counts them by: idx 7 is bus "3".
  MOCK_TOPOLOGY = {
    state: 'pre-setup',
    buses: [
      { idx: '1', name: '1', kind: 'Bus', key: 'bus:1', params: {} },
      { idx: '7', name: '3', kind: 'Bus', key: 'bus:7', params: {} },
    ],
    lines: [{ idx: 'Line_8', name: 'Line_8', kind: 'Line', key: 'branch:1-7-1', params: {} }],
    transformers: [],
    generators: [],
    loads: [{ idx: 'PQ_1', name: 'PQ_1', kind: 'PQ', key: 'load:7-1', params: {} }],
    shunts: [],
  };
  useCaseStore.setState({ topology: MOCK_TOPOLOGY });
});

afterEach(() => {
  cleanup();
  __setUuidFactoryForTests(null);
  useCaseStore.setState({ topology: null });
});

describe('<ScheduledDisturbances />', () => {
  it('says that nothing is scheduled, and what that means for the run', () => {
    render(withQueryClient(<ScheduledDisturbances />));
    const empty = screen.getByTestId('scheduled-disturbances-empty');
    expect(empty).toHaveTextContent(
      /Nothing is scheduled, here or in the case, so nothing disturbs a time-domain run/,
    );
    // The diagram's menu is the other way to a fault, and nothing else says so.
    expect(empty).toHaveTextContent(/right-click a bus or a line on the diagram/);
    expect(screen.getByRole('button', { name: 'Add disturbance' })).toBeInTheDocument();
    expect(screen.queryByTestId('scheduled-disturbances-list')).toBeNull();
  });

  it('adds a fault through the dialog: pick the bus, times prefilled, and it shows in the list', async () => {
    const user = userEvent.setup();
    render(withQueryClient(<ScheduledDisturbances />));

    await user.click(screen.getByRole('button', { name: 'Add disturbance' }));
    // The dialog is a chunk of its own, fetched when it is first opened.
    const dialog = await screen.findByTestId('add-event-dialog', undefined, {
      timeout: COLD_LOAD_MS,
    });
    // A fault, by default, with the times a first fault wants already in.
    expect(within(dialog).getByTestId('fault-form')).toBeInTheDocument();
    expect(within(dialog).getByLabelText('Fault applied at (s)')).toHaveValue('1');
    expect(within(dialog).getByLabelText('Fault cleared at (s)')).toHaveValue('1.1');
    // It cannot be saved before a bus is picked.
    expect(within(dialog).getByTestId('add-event-save')).toBeDisabled();

    await user.selectOptions(within(dialog).getByLabelText('Bus'), '7');
    await user.click(within(dialog).getByTestId('add-event-save'));

    expect(screen.queryByTestId('add-event-dialog')).toBeNull();
    const stored = useDisturbanceStore.getState().disturbances;
    expect(stored).toHaveLength(1);
    expect(stored[0]?.spec).toMatchObject({
      kind: 'bus_fault',
      bus: 'bus:7',
      t_on: 1,
      t_clear: 1.1,
    });
    const list = screen.getByTestId('scheduled-disturbances-list');
    expect(within(list).getByText('Fault on bus 3 (idx 7)')).toBeInTheDocument();
    expect(within(list).getByText('Applied at 1 s, cleared at 1.1 s')).toBeInTheDocument();
    expect(screen.queryByTestId('scheduled-disturbances-empty')).toBeNull();
    expect(screen.getByText('Applied in the next time-domain run.')).toBeInTheDocument();
  });

  it('names a bus once, when its name is its idx', () => {
    useDisturbanceStore.getState().addDisturbance(blankFault('bus:1'));
    render(withQueryClient(<ScheduledDisturbances />));
    expect(screen.getByText('Fault on bus 1')).toBeInTheDocument();
  });

  it('falls back to the key for a bus the topology does not list', () => {
    useDisturbanceStore.getState().addDisturbance(blankFault('bus:99'));
    render(withQueryClient(<ScheduledDisturbances />));
    expect(screen.getByText('Fault on bus:99')).toBeInTheDocument();
  });

  it('lists the disturbances in time order, whatever kind they are', () => {
    const later = useDisturbanceStore
      .getState()
      .addDisturbance({ kind: 'branch_trip', target: 'branch:1-7-1', t: 2.5 });
    const earlier = useDisturbanceStore.getState().addDisturbance(blankFault('bus:7'));
    render(withQueryClient(<ScheduledDisturbances />));
    const rows = within(screen.getByTestId('scheduled-disturbances-list')).getAllByRole('listitem');
    expect(rows.map((r) => r.getAttribute('data-testid'))).toEqual([
      `scheduled-disturbance-${earlier.id}`,
      `scheduled-disturbance-${later.id}`,
    ]);
    expect(rows[1]).toHaveTextContent('Trip of line Line_8');
  });

  it('opens a disturbance for editing, and saves the change in place', async () => {
    const user = userEvent.setup();
    const created = useDisturbanceStore.getState().addDisturbance(blankFault('bus:7'));
    render(withQueryClient(<ScheduledDisturbances />));

    await user.click(screen.getByTestId(`scheduled-disturbance-edit-${created.id}`));
    const dialog = await screen.findByTestId('add-event-dialog', undefined, {
      timeout: COLD_LOAD_MS,
    });
    expect(within(dialog).getByText('Edit disturbance')).toBeInTheDocument();
    const clear = within(dialog).getByLabelText('Fault cleared at (s)');
    await user.clear(clear);
    await user.type(clear, '1.3');
    await user.click(within(dialog).getByTestId('add-event-save'));

    const stored = useDisturbanceStore.getState().disturbances;
    expect(stored).toHaveLength(1);
    expect(stored[0]?.id).toBe(created.id);
    expect(stored[0]?.spec).toMatchObject({ kind: 'bus_fault', t_clear: 1.3 });
    expect(screen.getByText('Applied at 1 s, cleared at 1.3 s')).toBeInTheDocument();
  });

  it('deletes a disturbance, and goes back to saying that nothing is scheduled', async () => {
    const user = userEvent.setup();
    const created = useDisturbanceStore.getState().addDisturbance(blankFault('bus:7'));
    render(withQueryClient(<ScheduledDisturbances />));

    await user.click(screen.getByTestId(`scheduled-disturbance-delete-${created.id}`));

    expect(useDisturbanceStore.getState().disturbances).toEqual([]);
    expect(screen.getByTestId('scheduled-disturbances-empty')).toBeInTheDocument();
  });

  it('offers another disturbance once there is one', async () => {
    const user = userEvent.setup();
    useDisturbanceStore.getState().addDisturbance(blankFault('bus:7'));
    render(withQueryClient(<ScheduledDisturbances />));

    await user.click(screen.getByRole('button', { name: 'Add disturbance' }));
    const dialog = await screen.findByTestId('add-event-dialog', undefined, {
      timeout: COLD_LOAD_MS,
    });
    // A new one, not the existing one.
    expect(within(dialog).getByText('Add disturbance', { selector: 'h2' })).toBeInTheDocument();
    expect(within(dialog).getByLabelText('Bus')).toHaveValue('');
  });

  describe('events the case defines', () => {
    /** What the server says of an event beside the device the file holds. */
    const told = (disturbance: DisturbanceSpec) =>
      ({ disturbance }) as unknown as Pick<CaseEvent, 'disturbance'>;
    const caseTrip: CaseEvent = {
      source: 'case',
      kind: 'toggle',
      name: 'Toggler_1',
      t: 2,
      model: 'Line',
      dev_idx: 'Line_8',
      ...told({ kind: 'branch_trip', target: 'branch:1-7-1', t: 2 }),
    };

    function withEvents(events: CaseEvent[]) {
      useCaseStore.setState({ topology: { ...MOCK_TOPOLOGY!, events } });
    }

    it('lists the line trip the case file sets, read-only, instead of saying nothing is set', () => {
      withEvents([caseTrip]);
      render(withQueryClient(<ScheduledDisturbances />));

      expect(screen.queryByTestId('scheduled-disturbances-empty')).toBeNull();
      const row = screen.getByTestId('scheduled-case-event-0');
      expect(row).toHaveTextContent('Trip of line Line_8');
      expect(row).toHaveTextContent('At 2 s');
      expect(row).toHaveTextContent('Set by the case (Toggler_1)');
      // The user cannot edit or delete what the file defines.
      expect(within(row).queryByRole('button')).toBeNull();
      expect(screen.getByText('Applied in the next time-domain run.')).toBeInTheDocument();
    });

    it('still offers Add disturbance while only the case sets events', () => {
      withEvents([caseTrip]);
      render(withQueryClient(<ScheduledDisturbances />));
      expect(screen.getByRole('button', { name: 'Add disturbance' })).toBeInTheDocument();
    });

    it('shows the case events and the user own ones together, in time order', () => {
      withEvents([caseTrip]);
      const early = useDisturbanceStore.getState().addDisturbance(blankFault('bus:7'));
      render(withQueryClient(<ScheduledDisturbances />));

      const rows = within(screen.getByTestId('scheduled-disturbances-list')).getAllByRole(
        'listitem',
      );
      expect(rows.map((r) => r.getAttribute('data-testid'))).toEqual([
        `scheduled-disturbance-${early.id}`,
        'scheduled-case-event-0',
      ]);
      expect(screen.getByRole('button', { name: 'Add disturbance' })).toBeInTheDocument();
    });

    it('names the bus of a fault the case sets, and says when it is never cleared', () => {
      withEvents([
        {
          source: 'case',
          kind: 'fault',
          name: 'Fault_1',
          t: 1,
          tc: null,
          model: 'Bus',
          dev_idx: 7,
          // The study document has no fault that stays, so it is given a late end.
          ...told({ kind: 'bus_fault', bus: 'bus:7', t_on: 1, t_clear: 1e6, r_pu: 0, x_pu: 0 }),
        },
        {
          source: 'case',
          kind: 'fault',
          t: 3,
          tc: 3.1,
          model: 'Bus',
          dev_idx: 1,
          ...told({ kind: 'bus_fault', bus: 'bus:1', t_on: 3, t_clear: 3.1, r_pu: 0, x_pu: 0 }),
        },
      ]);
      render(withQueryClient(<ScheduledDisturbances />));

      const first = screen.getByTestId('scheduled-case-event-0');
      expect(first).toHaveTextContent('Fault on bus 3 (idx 7)');
      expect(first).toHaveTextContent('Applied at 1 s, not cleared');
      const second = screen.getByTestId('scheduled-case-event-1');
      expect(second).toHaveTextContent('Fault on bus 1');
      expect(second).toHaveTextContent('Applied at 3 s, cleared at 3.1 s');
      // No name in the file: it still says where the event comes from.
      expect(second).toHaveTextContent('Set by the case');
      expect(second).not.toHaveTextContent('(');
    });

    it('tells a change of both powers of a load once, though the case holds it as two', () => {
      const step = told({ kind: 'load_step', target: 'load:7-1', t: 2.5, p_mw: 90, q_mvar: 30 });
      const half = { source: 'case', kind: 'alter', name: null, t: 2.5, model: 'PQ' } as const;
      withEvents([
        { ...half, dev_idx: 'PQ_1', src: 'Ppf', ...step },
        { ...half, dev_idx: 'PQ_1', src: 'Qpf', ...step },
      ]);
      render(withQueryClient(<ScheduledDisturbances />));
      const row = screen.getByTestId('scheduled-case-event-0');
      expect(row).toHaveTextContent('Load PQ_1 changed to 90 MW and 30 MVAr');
      expect(row).toHaveTextContent('At 2.5 s');
      expect(screen.queryByTestId('scheduled-case-event-1')).toBeNull();
    });

    it('says that a replayed disturbance came from the bundle or snapshot', () => {
      withEvents([{ source: 'restored', kind: 'fault', t: 1, tc: 1.1, model: 'Bus', dev_idx: 7 }]);
      render(withQueryClient(<ScheduledDisturbances />));
      const row = screen.getByTestId('scheduled-case-event-0');
      expect(row).toHaveTextContent('At 1 s');
      expect(row).toHaveTextContent('Replayed from a bundle or snapshot');
    });
  });
});
