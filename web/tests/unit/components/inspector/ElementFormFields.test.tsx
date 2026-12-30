/**
 * Tests for `<ElementFormFields />`: how the Inspector tells a first-time
 * user that a bus's voltage limits can be edited (or why they cannot yet),
 * what it says about a solved bus, and that an edit it mirrors on screen
 * never outlives the topology entry it was made on.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';

import { useCaseStore } from '@/store/case';
import { useEditJournalStore } from '@/store/editJournal';
import { usePflowStore } from '@/store/pflow';
import { useSessionStore } from '@/store/session';
import { useUnitsStore } from '@/store/units';
import { parseRunId, parseSessionId, parseWorkspacePath } from '@/api/types';
import type { LineFlow, PflowResult, TopologySummary } from '@/api/types';
import { lineFlow } from '../../helpers/lineFlow';

const putSpy = vi.fn();

const toastMock = vi.hoisted(() => ({
  success: vi.fn(),
  info: vi.fn(),
  warning: vi.fn(),
  error: vi.fn(),
  dismiss: vi.fn(),
}));
vi.mock('@/lib/toast', () => ({ toast: toastMock }));

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client');
  return {
    ...actual,
    andesClient: {
      // The one read these tests let through: what a controller's copy differs in.
      get: vi.fn(() => Promise.resolve({ params: {} })),
      post: vi.fn(),
      put: (
        path: string,
        opts: { body?: { params?: Record<string, unknown>; value?: unknown } },
      ) => {
        putSpy(path, opts.body);
        if (path.includes('/case/clone/')) {
          return Promise.resolve({ new_value: opts.body?.value, undo_depth: 1, redo_depth: 0 });
        }
        return Promise.resolve({
          idx: 1,
          name: 'BUS1',
          kind: 'Bus',
          params: { Vn: 138, vmax: 1.1, vmin: 0.9, ...opts.body?.params },
        });
      },
    },
  };
});

let mockTopology: TopologySummary | null = null;
const resetMutate = vi.fn();
vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return {
    ...actual,
    useCurrentTopology: () => mockTopology,
    useTopologySchema: () => ({
      data: {
        kinds: {
          ESAC6A: {
            group: 'Exciter',
            info: null,
            engines: ['sienna', 'veragrid'],
            andes_runs_it_as: 'SEXS',
          },
        },
        models: {
          Bus: [
            { name: 'Vn', kind: 'number', required: true, unit: 'kV' },
            { name: 'vmax', kind: 'number', required: false, unit: 'pu' },
            { name: 'vmin', kind: 'number', required: false, unit: 'pu' },
          ],
          Line: [
            { name: 'r', kind: 'number', required: true },
            { name: 'rate_a', kind: 'number', required: false, unit: 'MVA' },
          ],
          ESAC6A: [{ name: 'Ka', kind: 'number', required: true }],
          PQ: [{ name: 'p0', kind: 'number', required: false, unit: 'pu' }],
          Motor5: [
            { name: 'Sn', kind: 'number', required: false, unit: 'MVA', default: 100 },
            {
              name: 'gammap',
              kind: 'number',
              required: false,
              default: 1,
              more: true,
              info: 'P ratio of linked static gen',
            },
          ],
          PV: [
            { name: 'p0', kind: 'number', required: true, unit: 'pu' },
            { name: 'pmax', kind: 'number', required: false, unit: 'pu' },
            {
              name: 'cost_c1',
              kind: 'number',
              required: false,
              unit: '$/MWh',
              label: 'Energy cost',
              group: 'operation',
            },
          ],
        },
      },
    }),
    useResetRun: () => ({ mutate: resetMutate, isPending: false }),
  };
});

import { CONSTANTS_TEXT } from '@/lib/kindEngines';
import { selectionOf } from '@/lib/topology';
import { OTHER_MODELS } from '../../helpers/otherModels';
import { ElementFormFields } from '@/components/inspector/ElementFormFields';

function withQueryClient(ui: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{ui}</QueryClientProvider>;
}

function topology(state: 'pre-setup' | 'committed' = 'pre-setup'): TopologySummary {
  return {
    state,
    buses: [
      { idx: 1, name: 'BUS1', kind: 'Bus', params: { Vn: 138, vmax: 1.1, vmin: 0.9 } },
      { idx: 2, name: 'BUS2', kind: 'Bus', params: { Vn: 138, vmax: 1.08, vmin: 0.92 } },
    ],
    lines: [
      { idx: 'L1', name: 'Line1', kind: 'Line', params: { bus1: 1, bus2: 2, r: 0.02, rate_a: 10 } },
    ],
    transformers: [],
    generators: [],
    loads: [{ idx: 'PQ1', name: 'PQ1', kind: 'PQ', params: { bus: 1, p0: 0.5 } }],
  };
}

function solved(voltages: Record<string, number>): PflowResult {
  return {
    run_id: parseRunId('run-1'),
    converged: true,
    iterations: 3,
    mismatch: 1e-9,
    bus_voltages: voltages,
    bus_angles: {},
    line_flows: {},
  };
}

function select(kind: 'bus' | 'line' | 'load' | 'generator', idx: string) {
  useCaseStore.setState({ selectedElement: { kind, idx } });
}

describe('<ElementFormFields />', () => {
  beforeEach(() => {
    putSpy.mockClear();
    resetMutate.mockClear();
    toastMock.success.mockClear();
    toastMock.info.mockClear();
    toastMock.error.mockClear();
    mockTopology = topology();
    useSessionStore.setState({ sessionId: parseSessionId('test-session-id') });
    useCaseStore.setState({
      selection: { primaryPath: parseWorkspacePath('ieee14.raw'), addfiles: [] },
      layoutSidecar: null,
      selectedElement: null,
      editMode: 'run',
    });
    usePflowStore.setState({ lastRun: null, isRunning: false, error: null });
    useUnitsStore.setState({ mode: 'pu' });
  });

  afterEach(() => {
    cleanup();
    mockTopology = null;
    useSessionStore.setState({ sessionId: null });
    useCaseStore.setState({
      selection: null,
      selectedElement: null,
      editMode: 'run',
      cloneInitialized: false,
      cloneUndoDepth: 0,
      cloneRedoDepth: 0,
    });
    usePflowStore.setState({ lastRun: null, isRunning: false, error: null });
    useUnitsStore.setState({ mode: 'pu' });
  });

  describe('saying how to edit', () => {
    it('tells a bus how its limits are edited while the case has not been run', () => {
      select('bus', '1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.getByTestId('inspector-edit-hint')).toHaveTextContent(
        'vmin and vmax are the limits this bus is judged on. Click the pencil beside one to change it.',
      );
      expect(screen.getByTestId('edit-vmin')).toBeInTheDocument();
      expect(screen.getByTestId('edit-vmax')).toBeInTheDocument();
    });

    it('tells a line what rate_a is for while the case has not been run', () => {
      select('line', 'L1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.getByTestId('inspector-edit-hint')).toHaveTextContent(
        'rate_a is the rating the loading is judged on, and 0 means none. Click the pencil beside a value to change it.',
      );
      expect(screen.getByTestId('edit-rate_a')).toBeInTheDocument();
    });

    it('gives another element the plain hint', () => {
      select('load', 'PQ1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.getByTestId('inspector-edit-hint')).toHaveTextContent(
        'Click the pencil beside a value to change it.',
      );
      expect(screen.getByTestId('inspector-edit-hint')).not.toHaveTextContent('rate_a');
    });

    it('does not offer a hint once a run has locked the case', () => {
      mockTopology = topology('committed');
      select('bus', '1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.queryByTestId('inspector-edit-hint')).not.toBeInTheDocument();
      expect(screen.queryByTestId('edit-vmin')).not.toBeInTheDocument();
    });

    it('explains the lock and what resetting costs, and the button resets the run', async () => {
      const user = userEvent.setup();
      mockTopology = topology('committed');
      select('bus', '1');
      render(withQueryClient(<ElementFormFields />));
      const banner = screen.getByTestId('inspector-reset-banner');
      // What every place locked by a run says. Nothing was edited since the
      // case was opened, so it does not say that a reset loses anything.
      expect(banner).toHaveTextContent(
        'A run has fixed the system. Reset run lets you edit again; the result stays in the Results bar and in Run history.',
      );
      expect(banner).not.toHaveTextContent('not saved yet');
      await user.click(within(banner).getByRole('button', { name: 'Reset run' }));
      // The reset the top bar and the tables make: it releases the run as well.
      expect(resetMutate).toHaveBeenCalledWith('test-session-id', expect.anything());
    });

    it('answers the reset with a toast, since the banner is gone once it has worked', async () => {
      const user = userEvent.setup();
      mockTopology = topology('committed');
      select('bus', '1');
      render(withQueryClient(<ElementFormFields />));
      await user.click(
        within(screen.getByTestId('inspector-reset-banner')).getByRole('button', {
          name: 'Reset run',
        }),
      );
      const outcome = resetMutate.mock.calls[0]?.[1] as {
        onSuccess: () => void;
        onError: (err: Error) => void;
      };
      act(() => outcome.onSuccess());
      expect(toastMock.info).toHaveBeenCalledWith('Run reset', {
        description: 'The results are cleared and the values can be changed again.',
      });
      // And a reset that failed is not silent either.
      act(() => outcome.onError(new Error('worker is gone')));
      expect(toastMock.error).toHaveBeenCalledWith('Reset run', {
        description: 'Could not reset: worker is gone',
      });
    });
  });

  it('points a locked controller at Edit mode as well as at Reset run', () => {
    mockTopology = {
      ...topology('committed'),
      controllers: [{ idx: 'EXST1_1', name: 'EXST1 1', kind: 'EXST1', params: { Ka: 200 } }],
    };
    useCaseStore.setState({
      selectedElement: {
        kind: 'controller',
        idx: 'EXST1_1',
        subKind: 'exciter',
        modelClass: 'EXST1',
      },
    });
    render(withQueryClient(<ElementFormFields />));
    const banner = screen.getByTestId('inspector-reset-banner');
    expect(banner).toHaveTextContent(
      'Edit mode, above, changes controller parameters without a reset.',
    );
    expect(banner).toHaveTextContent('Reset run lets you edit again');
  });

  it('confirms a controller value changed in Edit mode with a toast that names it', async () => {
    const user = userEvent.setup();
    mockTopology = {
      ...topology('committed'),
      controllers: [{ idx: 'EXST1_1', name: 'EXST1 1', kind: 'EXST1', params: { Ka: 200 } }],
    };
    useCaseStore.setState({
      editMode: 'edit',
      selectedElement: {
        kind: 'controller',
        idx: 'EXST1_1',
        subKind: 'exciter',
        modelClass: 'EXST1',
      },
    });
    render(withQueryClient(<ElementFormFields />));
    const input = screen.getByTestId('clone-edit-input-Ka');
    await user.clear(input);
    await user.type(input, '150{Enter}');
    await waitFor(() => expect(putSpy).toHaveBeenCalledTimes(1));
    expect(putSpy.mock.calls[0]?.[0]).toContain('/case/clone/params/EXST1/EXST1_1/Ka');
    await waitFor(() => expect(toastMock.success).toHaveBeenCalledTimes(1));
    expect(toastMock.success).toHaveBeenCalledWith(
      'Changed Ka of EXST1 EXST1_1',
      expect.objectContaining({
        // Edit mode writes to the copy of the case, and the notice says so.
        description: expect.stringMatching(
          /^Undo \(Ctrl\+Z or Edit > Undo\) takes it back\. It is kept in a copy of the case, .* the file you opened is not changed\./,
        ),
      }),
    );
  });

  describe('a solved bus', () => {
    it('shows the voltage and where it stands against the bus limits', () => {
      mockTopology = topology('committed');
      usePflowStore.setState({ lastRun: solved({ '1': 0.85, '2': 1.0 }) });
      select('bus', '1');
      const { unmount } = render(withQueryClient(<ElementFormFields />));
      expect(screen.getByTestId('inspector-bus-voltage')).toHaveTextContent('0.8500 pu');
      expect(screen.getByTestId('inspector-bus-limit-check')).toHaveTextContent('Below vmin');
      unmount();

      select('bus', '2');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.getByTestId('inspector-bus-voltage')).toHaveTextContent('1.0000 pu');
      expect(screen.getByTestId('inspector-bus-limit-check')).toHaveTextContent('Within limits');
    });

    it('shows the voltage in kV under the actual-units display, and judges it in pu', () => {
      mockTopology = topology('committed');
      useUnitsStore.setState({ mode: 'actual' });
      usePflowStore.setState({ lastRun: solved({ '1': 0.85 }) });
      select('bus', '1');
      render(withQueryClient(<ElementFormFields />));
      // 0.85 pu on the 138 kV of BUS1.
      expect(screen.getByTestId('inspector-bus-voltage')).toHaveTextContent('117.300 kV');
      expect(screen.getByTestId('inspector-bus-limit-check')).toHaveTextContent('Below vmin');
    });

    it('keeps the voltage in pu under the actual-units display when the bus has no rated voltage', () => {
      mockTopology = {
        ...topology('committed'),
        buses: [{ idx: 1, name: 'BUS1', kind: 'Bus', params: { vmax: 1.1, vmin: 0.9 } }],
      };
      useUnitsStore.setState({ mode: 'actual' });
      usePflowStore.setState({ lastRun: solved({ '1': 0.85 }) });
      select('bus', '1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.getByTestId('inspector-bus-voltage')).toHaveTextContent('0.8500 pu');
    });

    it('keeps the voltage in pu under the actual-units display when the case gives the bus no Vn', () => {
      // The 138 in its params is ANDES's fill-in, which the topology lists.
      mockTopology = { ...topology('committed'), buses_without_vn: [1] };
      useUnitsStore.setState({ mode: 'actual' });
      usePflowStore.setState({ lastRun: solved({ '1': 0.85 }) });
      select('bus', '1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.getByTestId('inspector-bus-voltage')).toHaveTextContent('0.8500 pu');
    });

    it('judges the bus on its own limits, not the 0.95 / 1.05 default', () => {
      mockTopology = topology('committed');
      // 0.93 is below the default band but inside BUS1's own 0.9 to 1.1.
      usePflowStore.setState({ lastRun: solved({ '1': 0.93 }) });
      select('bus', '1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.getByTestId('inspector-bus-limit-check')).not.toHaveTextContent('Below vmin');
    });

    it('says nothing before a power flow has converged', () => {
      select('bus', '1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.queryByTestId('inspector-bus-voltage')).not.toBeInTheDocument();

      cleanup();
      usePflowStore.setState({ lastRun: { ...solved({ '1': 1.0 }), converged: false } });
      render(withQueryClient(<ElementFormFields />));
      expect(screen.queryByTestId('inspector-bus-voltage')).not.toBeInTheDocument();
    });

    it('does not read a voltage into a line', () => {
      mockTopology = topology('committed');
      usePflowStore.setState({ lastRun: solved({ '1': 1.0 }) });
      select('line', 'L1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.queryByTestId('inspector-bus-voltage')).not.toBeInTheDocument();
    });
  });

  describe('a solved line', () => {
    function solvedLine(flow: Partial<LineFlow>): PflowResult {
      return {
        ...solved({}),
        line_flows: {
          L1: lineFlow(5, 1, { from: 1, to: 2 }, flow),
        },
      };
    }

    it('shows the loading against the rating and where it stands', () => {
      mockTopology = topology('committed');
      usePflowStore.setState({
        lastRun: solvedLine({ rate_a: 10, loading_pct: 533.57 }),
      });
      select('line', 'L1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.getByTestId('inspector-line-loading')).toHaveTextContent('533.6% of 10.0 MVA');
      expect(screen.getByTestId('inspector-line-loading-check')).toHaveTextContent('Over rating');
    });

    it('says within rating for a line that is well under it', () => {
      mockTopology = topology('committed');
      usePflowStore.setState({ lastRun: solvedLine({ rate_a: 100, loading_pct: 12.34 }) });
      select('line', 'L1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.getByTestId('inspector-line-loading')).toHaveTextContent('12.3% of 100.0 MVA');
      expect(screen.getByTestId('inspector-line-loading-check')).toHaveTextContent('Within rating');
    });

    it('says a line with no rating has none to be judged on', () => {
      mockTopology = topology('committed');
      usePflowStore.setState({ lastRun: solvedLine({ rate_a: null, loading_pct: null }) });
      select('line', 'L1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.getByTestId('inspector-line-loading')).toHaveTextContent(
        'no rating (rate_a is 0)',
      );
      expect(screen.queryByTestId('inspector-line-loading-check')).not.toBeInTheDocument();
    });

    it('says nothing before a power flow has converged, or about a bus', () => {
      select('line', 'L1');
      const { unmount } = render(withQueryClient(<ElementFormFields />));
      expect(screen.queryByTestId('inspector-line-loading')).not.toBeInTheDocument();
      unmount();

      usePflowStore.setState({
        lastRun: { ...solvedLine({ rate_a: 10, loading_pct: 50 }), converged: false },
      });
      const second = render(withQueryClient(<ElementFormFields />));
      expect(screen.queryByTestId('inspector-line-loading')).not.toBeInTheDocument();
      second.unmount();

      usePflowStore.setState({ lastRun: solvedLine({ rate_a: 10, loading_pct: 50 }) });
      select('bus', '1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.queryByTestId('inspector-line-loading')).not.toBeInTheDocument();
    });
  });

  describe('a value changed since the case was opened', () => {
    afterEach(() => useEditJournalStore.getState().reset());

    it('is marked, so a change the app made with another is seen after its notice is gone', () => {
      // A load moved to another bus on the diagram: its Vn went with the bus.
      useEditJournalStore.getState().record({
        op: 'edit',
        model: 'PQ',
        idx: 'PQ1',
        params: { bus: 2 },
      });
      select('load', 'PQ1');
      render(withQueryClient(<ElementFormFields />));
      const mark = screen.getByTestId('inspector-edited-bus');
      expect(mark).toHaveAccessibleName('changed since the case was opened');
      expect(mark).toHaveAttribute(
        'title',
        'bus was changed since the case was opened. Undo (Ctrl+Z or Edit > Undo) takes the change back.',
      );
      // What was not changed has no mark.
      expect(screen.queryByTestId('inspector-edited-p0')).not.toBeInTheDocument();
    });

    it('is not marked once the change is taken back, nor on another element', () => {
      const journal = useEditJournalStore.getState();
      journal.record({ op: 'edit', model: 'PQ', idx: 'PQ1', params: { p0: 0.7 } });
      select('bus', '1');
      const view = render(withQueryClient(<ElementFormFields />));
      expect(screen.queryByTestId(/^inspector-edited-/)).not.toBeInTheDocument();
      view.unmount();
      select('load', 'PQ1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.getByTestId('inspector-edited-p0')).toBeInTheDocument();
      act(() => useEditJournalStore.getState().record({ op: 'undo' }));
      expect(screen.queryByTestId('inspector-edited-p0')).not.toBeInTheDocument();
    });
  });

  describe('an edit mirrored on screen', () => {
    async function editVmin(user: ReturnType<typeof userEvent.setup>, value: string) {
      await user.click(screen.getByTestId('edit-vmin'));
      const input = screen.getByTestId('edit-input-vmin').querySelector('input');
      await user.clear(input!);
      await user.type(input!, value);
      await user.click(screen.getByLabelText('Save vmin'));
      await waitFor(() => expect(putSpy).toHaveBeenCalledTimes(1));
    }

    it('shows the edited value at once', async () => {
      const user = userEvent.setup();
      select('bus', '1');
      render(withQueryClient(<ElementFormFields />));
      await editVmin(user, '1.05');
      await waitFor(() => expect(screen.getByText('1.05')).toBeInTheDocument());
      expect(putSpy.mock.calls[0]?.[1]).toEqual({ params: { vmin: 1.05 } });
    });

    it('gives way to the case once a reload replaces the topology', async () => {
      const user = userEvent.setup();
      select('bus', '1');
      const view = render(withQueryClient(<ElementFormFields />));
      await editVmin(user, '1.05');
      await waitFor(() => expect(screen.getByText('1.05')).toBeInTheDocument());

      // A reload re-reads the file: the entry is a new object holding the
      // file's value, and the Inspector must show that, not the edit.
      mockTopology = topology();
      view.rerender(withQueryClient(<ElementFormFields />));
      await waitFor(() => expect(screen.queryByText('1.05')).not.toBeInTheDocument());
      expect(screen.getByText('0.9')).toBeInTheDocument();
    });

    it('does not carry an edit to the next bus selected', async () => {
      const user = userEvent.setup();
      select('bus', '1');
      render(withQueryClient(<ElementFormFields />));
      await editVmin(user, '1.05');
      await waitFor(() => expect(screen.getByText('1.05')).toBeInTheDocument());

      act(() => {
        select('bus', '2');
      });
      await waitFor(() => expect(screen.queryByText('1.05')).not.toBeInTheDocument());
      expect(screen.getByText('0.92')).toBeInTheDocument();
    });
  });

  describe('a power set in per unit of the system base', () => {
    // With the display units on Actual the Inspector still edits p0 in per
    // unit, and showed what that is in MW only in the form that adds a load.
    it('shows what p0 comes to in MW beside it, at rest, whatever the display units', () => {
      mockTopology = { ...topology(), base_mva: 100 };
      useUnitsStore.setState({ mode: 'actual' });
      select('load', 'PQ1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.getByTestId('inspector-equivalent-p0')).toHaveTextContent('= 50 MW');
      // The bus the load is on is no power, and has no such line.
      expect(screen.queryByTestId('inspector-equivalent-bus')).toBeNull();
      // And the hint says which unit is typed.
      expect(screen.getByTestId('inspector-edit-hint')).toHaveTextContent(
        'set in per unit of the system base, whatever the display units',
      );
    });

    it('has no MW to show for a case that gives no system base, or for another element', () => {
      select('load', 'PQ1');
      const view = render(withQueryClient(<ElementFormFields />));
      expect(screen.queryByTestId('inspector-equivalent-p0')).toBeNull();
      view.unmount();

      mockTopology = { ...topology(), base_mva: 100 };
      select('bus', '1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.queryByTestId(/^inspector-equivalent-/)).toBeNull();
      expect(screen.getByTestId('inspector-edit-hint')).not.toHaveTextContent('system base');
    });
  });

  it('has a row for a cost the unit was not given, to give it one', async () => {
    const unit = { idx: 'G1', name: 'G1', kind: 'PV', params: { bus: 1, p0: 0.5 } };
    mockTopology = { ...topology(), generators: [unit] };
    select('generator', 'G1');
    const { unmount } = render(withQueryClient(<ElementFormFields />));
    const rows = screen.getByTestId('inspector-properties');
    expect(rows).toHaveTextContent('Energy costnot given$/MWh');
    // Any other value the unit lacks is ANDES's to report.
    expect(rows).not.toHaveTextContent('pmax');
    const user = userEvent.setup();
    await user.click(screen.getByLabelText('Edit Energy cost'));
    await user.type(screen.getByTestId('edit-input-cost_c1').querySelector('input')!, '21{Enter}');
    await waitFor(() =>
      expect(putSpy).toHaveBeenCalledWith(expect.stringContaining('/PV/G1'), {
        params: { cost_c1: 21 },
      }),
    );
    unmount();
    // Once a run has locked the case there is nothing to give it with.
    mockTopology = { ...topology('committed'), generators: [unit] };
    render(withQueryClient(<ElementFormFields />));
    expect(screen.getByTestId('inspector-properties')).not.toHaveTextContent('Energy cost');
  });
});

describe('<ElementFormFields /> on a device the diagram does not draw', () => {
  const motor = (params: Record<string, number>): TopologySummary => ({
    ...topology(),
    others: [{ idx: 'M1', name: 'Pump', kind: 'Motor5', group: 'Motor', params }],
  });
  const selectMotor = () => {
    putSpy.mockClear();
    useSessionStore.setState({ sessionId: parseSessionId('test-session-id') });
    useCaseStore.setState({
      selection: { primaryPath: parseWorkspacePath('case.xlsx'), addfiles: [] },
      selectedElement: { kind: 'controller', subKind: 'other', modelClass: 'Motor5', idx: 'M1' },
      editMode: 'run',
    });
  };

  it('keeps a seldom set parameter at its default behind More parameters', async () => {
    const user = userEvent.setup();
    mockTopology = motor({ Sn: 5, gammap: 1 });
    selectMotor();
    render(withQueryClient(<ElementFormFields />));
    expect(screen.getByText('Sn')).toBeInTheDocument();
    expect(screen.queryByText('gammap')).toBeNull();
    await user.click(screen.getByTestId('inspector-more-params'));
    expect(screen.getByText('gammap')).toBeInTheDocument();
  });

  it('shows one that is not at its default from the start', () => {
    mockTopology = motor({ Sn: 5, gammap: 0.5 });
    selectMotor();
    render(withQueryClient(<ElementFormFields />));
    expect(screen.getByText('gammap')).toBeInTheDocument();
    expect(screen.queryByTestId('inspector-more-params')).toBeNull();
  });

  it('changes a motor in the case itself, with no word of Edit mode', async () => {
    const user = userEvent.setup();
    mockTopology = motor({ Sn: 5, gammap: 1 });
    selectMotor();
    render(withQueryClient(<ElementFormFields />));
    await user.click(screen.getByTestId('edit-Sn'));
    const input = screen.getByTestId('edit-input-Sn').querySelector('input')!;
    await user.clear(input);
    await user.type(input, '7{Enter}');
    await waitFor(() =>
      expect(putSpy).toHaveBeenCalledWith(expect.stringContaining('/elements/Motor5/M1'), {
        params: { Sn: 7 },
      }),
    );
  });
});

describe('<ElementFormFields /> on a model not every engine has', () => {
  const select = (modelClass: string, idx: string, editMode: 'run' | 'edit' = 'run') => {
    mockTopology = OTHER_MODELS;
    useSessionStore.setState({ sessionId: parseSessionId('test-session-id') });
    useCaseStore.setState({
      selection: { primaryPath: parseWorkspacePath('case.raw'), addfiles: [] },
      selectedElement: selectionOf({ kind: modelClass, idx }, OTHER_MODELS),
      editMode,
    });
    render(withQueryClient(<ElementFormFields />));
  };

  it('says which engines run it, in the words of the Add element form', () => {
    select('ESAC6A', 'E1');
    expect(screen.getByTestId('inspector-engines')).toHaveTextContent(
      'Runs in Sienna and VeraGrid. ANDES runs it as SEXS.',
    );
  });

  it('shows constants without names as the file has them, read only, and says why', () => {
    select('CGEN1', 'C1');
    // The schema has no word of this model, so nothing is claimed of its engines.
    expect(screen.queryByTestId('inspector-engines')).toBeNull();
    expect(screen.getByTestId('inspector-constants')).toHaveTextContent('6.5; 0.06; 0.2');
    expect(screen.getByTestId('inspector-constants-note')).toHaveTextContent(CONSTANTS_TEXT);
    expect(screen.queryByTestId('edit-constants')).toBeNull();
  });

  it('keeps them read only in Edit mode, where the values of a controller are inputs', () => {
    useCaseStore.setState({ cloneInitialized: true });
    select('MAXEX1', 'O1', 'edit');
    const constants = screen.getByTestId('inspector-constants');
    expect(constants).toHaveTextContent('1.05; 60');
    expect(constants.querySelector('input')).toBeNull();
  });

  it('has no Edit mode for a model the engine lacks, which the server refuses there', () => {
    useSessionStore.setState({ engine: 'andes' });
    select('ESAC6A', 'E1', 'edit');
    expect(screen.queryByTestId(/^clone-edit-input-/)).toBeNull();
    // Before a run it is changed as anything else is, with the pencil.
    expect(screen.getByTestId('edit-Ka')).toBeInTheDocument();
    cleanup();
    useSessionStore.setState({ engine: 'sienna' });
    select('ESAC6A', 'E1', 'edit');
    expect(screen.getByTestId('clone-edit-input-Ka')).toBeInTheDocument();
    useSessionStore.setState({ engine: null });
  });
});
