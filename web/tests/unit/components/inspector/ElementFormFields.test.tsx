/**
 * Tests for `<ElementFormFields />`: how the Inspector tells a first-time
 * user that a bus's voltage limits can be edited (or why they cannot yet),
 * what it says about a solved bus, and that an edit it mirrors on screen
 * never outlives the topology entry it was made on.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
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
      get: vi.fn(() => Promise.resolve({ params: {} })),
      post: vi.fn(),
      put: (path: string, opts: { body?: { params?: Record<string, unknown> } }) => {
        putSpy(path, opts.body);
        return Promise.resolve({
          idx: 1,
          name: 'BUS1',
          kind: 'Bus',
          params: { Vn: 138, vmax: 1.1, vmin: 0.9 },
          fields: opts.body?.params,
        });
      },
    },
  };
});

let mockTopology: TopologySummary | null = null;
vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return {
    ...actual,
    useCurrentTopology: () => mockTopology && withFields(mockTopology),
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
        fields: TOPOLOGY_SCHEMA.fields,
        given_as: TOPOLOGY_SCHEMA.given_as,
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
          EXST1: [{ name: 'KA', kind: 'number', required: false }],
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
  };
});

import { CONSTANTS_TEXT } from '@/lib/kindEngines';
import { selectionOf } from '@/lib/topology';
import { OTHER_MODELS } from '../../helpers/otherModels';
import { TOPOLOGY_SCHEMA } from '../../helpers/topologySchema';
import { withFields } from '../../helpers/withFields';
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
    engine: 'andes',
    run_id: parseRunId('run-1'),
    converged: true,
    iterations: 3,
    mismatch: 1e-9,
    bus_voltages: voltages,
    bus_angles: {},
    line_flows: {},
  };
}

function select(kind: 'bus' | 'line' | 'transformer' | 'load' | 'generator', idx: string) {
  useCaseStore.setState({ selectedElement: { kind, idx } });
}

describe('<ElementFormFields />', () => {
  beforeEach(() => {
    putSpy.mockClear();
    toastMock.success.mockClear();
    toastMock.info.mockClear();
    toastMock.error.mockClear();
    mockTopology = topology();
    useSessionStore.setState({ sessionId: parseSessionId('test-session-id') });
    useCaseStore.setState({
      selection: { primaryPath: parseWorkspacePath('ieee14.raw'), addfiles: [] },
      layoutSidecar: null,
      selectedElement: null,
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
    });
    usePflowStore.setState({ lastRun: null, isRunning: false, error: null });
    useUnitsStore.setState({ mode: 'pu' });
  });

  describe('saying how to edit', () => {
    it('tells a bus how its limits are edited while the case has not been run', () => {
      select('bus', '1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.getByTestId('inspector-edit-hint')).toHaveTextContent(
        'The bus is judged on its two voltage limits. Click the pencil beside one to change it.',
      );
      expect(screen.getByTestId('edit-v_min_pu')).toBeInTheDocument();
      expect(screen.getByTestId('edit-v_max_pu')).toBeInTheDocument();
    });

    it('tells a line what its flow limit is for while the case has not been run', () => {
      select('line', 'L1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.getByTestId('inspector-edit-hint')).toHaveTextContent(
        'The loading is judged on the flow limit. Click the pencil beside a value to change it.',
      );
      expect(screen.getByTestId('edit-rate_a_mva')).toBeInTheDocument();
    });

    it('gives another element the plain hint', () => {
      select('load', 'PQ1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.getByTestId('inspector-edit-hint')).toHaveTextContent(
        'Click the pencil beside a value to change it.',
      );
      expect(screen.getByTestId('inspector-edit-hint')).not.toHaveTextContent('limit');
    });

    it('offers the same after a run, and waits for one that is under way', () => {
      mockTopology = topology('committed');
      select('bus', '1');
      const { rerender } = render(withQueryClient(<ElementFormFields />));
      expect(screen.getByTestId('inspector-edit-hint')).toHaveTextContent('Click the pencil');
      expect(screen.getByTestId('edit-v_min_pu')).toBeInTheDocument();

      act(() => usePflowStore.setState({ isRunning: true }));
      rerender(withQueryClient(<ElementFormFields />));
      expect(screen.getByTestId('inspector-edit-hint')).toHaveTextContent(
        'Wait for the power flow to finish.',
      );
      expect(screen.queryByTestId('edit-v_min_pu')).not.toBeInTheDocument();
    });
  });

  it('changes a controller after a run like any other element, and marks what was changed', async () => {
    const user = userEvent.setup();
    mockTopology = {
      ...topology('committed'),
      controllers: [{ idx: 'EXST1_1', name: 'EXST1 1', kind: 'EXST1', params: { KA: 200 } }],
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
    expect(screen.queryByTestId('inspector-edited-KA')).not.toBeInTheDocument();
    await user.click(screen.getByTestId('edit-KA'));
    const input = screen.getByTestId('edit-input-KA').querySelector('input')!;
    await user.clear(input);
    await user.type(input, '150{Enter}');
    await waitFor(() =>
      expect(putSpy).toHaveBeenCalledWith(expect.stringContaining('/elements/EXST1/EXST1_1'), {
        params: { KA: 150 },
      }),
    );
    expect(await screen.findByTestId('inspector-edited-KA')).toBeInTheDocument();
    expect(toastMock.success).toHaveBeenCalledWith(
      'Changed KA of EXST1 EXST1_1',
      expect.objectContaining({
        description: expect.stringMatching(/^Undo \(Ctrl\+Z or Edit > Undo\) takes it back\./),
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
      expect(screen.getByTestId('inspector-line-loading')).toHaveTextContent('no rating');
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
      expect(screen.queryByTestId('inspector-edited-p_mw')).not.toBeInTheDocument();
    });

    it('is not marked once the change is taken back, nor on another element', () => {
      const journal = useEditJournalStore.getState();
      journal.record({ op: 'edit', model: 'PQ', idx: 'PQ1', params: { p_mw: 70 } });
      select('bus', '1');
      const view = render(withQueryClient(<ElementFormFields />));
      expect(screen.queryByTestId(/^inspector-edited-/)).not.toBeInTheDocument();
      view.unmount();
      select('load', 'PQ1');
      render(withQueryClient(<ElementFormFields />));
      expect(screen.getByTestId('inspector-edited-p_mw')).toBeInTheDocument();
      act(() => useEditJournalStore.getState().record({ op: 'undo' }));
      expect(screen.queryByTestId('inspector-edited-p_mw')).not.toBeInTheDocument();
    });
  });

  describe('an edit mirrored on screen', () => {
    async function editVmin(user: ReturnType<typeof userEvent.setup>, value: string) {
      await user.click(screen.getByTestId('edit-v_min_pu'));
      const input = screen.getByTestId('edit-input-v_min_pu').querySelector('input');
      await user.clear(input!);
      await user.type(input!, value);
      await user.click(screen.getByLabelText('Save Lower voltage limit'));
      await waitFor(() => expect(putSpy).toHaveBeenCalledTimes(1));
    }

    it('shows the edited value at once', async () => {
      const user = userEvent.setup();
      select('bus', '1');
      render(withQueryClient(<ElementFormFields />));
      await editVmin(user, '1.05');
      await waitFor(() => expect(screen.getByText('1.05')).toBeInTheDocument());
      expect(putSpy.mock.calls[0]?.[1]).toEqual({ params: { v_min_pu: 1.05 } });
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

  describe('an element of the network', () => {
    it('is shown in the words and the units of its form, whatever the display units', () => {
      mockTopology = { ...topology(), base_mva: 100 };
      useUnitsStore.setState({ mode: 'actual' });
      select('load', 'PQ1');
      render(withQueryClient(<ElementFormFields />));
      const rows = screen.getByTestId('inspector-properties');
      expect(rows).toHaveTextContent('Active power50MW');
      expect(rows).toHaveTextContent('Reactive powernot givenMVAr');
      expect(rows).not.toHaveTextContent('p0');
      // A power that is typed in MW needs no second number beside it.
      expect(screen.queryByTestId(/^inspector-equivalent-/)).toBeNull();
    });

    it('has the names of the engine for what the case has no field for, behind a button', async () => {
      const bus = { idx: 7, name: 'B7', kind: 'Bus', params: { Vn: 20, xcoord: 3 } };
      mockTopology = { ...topology(), buses: [bus] };
      select('bus', '7');
      render(withQueryClient(<ElementFormFields />));
      const rows = screen.getByTestId('inspector-properties');
      expect(rows).toHaveTextContent('Base voltage20kV');
      expect(rows).not.toHaveTextContent('xcoord');
      await userEvent.setup().click(screen.getByRole('button', { name: /^More \(\d+\)/ }));
      expect(rows).toHaveTextContent('xcoord3');
    });
  });

  it('writes a field of a transformer as one, whose ratio is not the one of the engine', async () => {
    const params = { bus1: 1, bus2: 2, r: 0, x: 0.1, tap: 1.02, trans: 1, Vn1: 66, Vn2: 138 };
    mockTopology = {
      ...topology(),
      transformers: [{ idx: 'T1', name: 'T1', kind: 'Line', params }],
    };
    select('transformer', 'T1');
    render(withQueryClient(<ElementFormFields />));
    const user = userEvent.setup();
    await user.click(screen.getByTestId('edit-tap'));
    const input = screen.getByTestId('edit-input-tap').querySelector('input')!;
    await user.clear(input);
    await user.type(input, '1.05{Enter}');
    await waitFor(() =>
      expect(putSpy).toHaveBeenCalledWith(expect.stringContaining('/elements/Transformer/T1'), {
        params: { tap: 1.05 },
      }),
    );
    // It is marked as changed, though the case holds the transformer as a line.
    expect(await screen.findByTestId('inspector-edited-tap')).toBeInTheDocument();
  });

  it('has a row for a cost the unit was not given, to give it one', async () => {
    const unit = { idx: 'G1', name: 'G1', kind: 'PV', params: { bus: 1, p0: 0.5 } };
    mockTopology = { ...topology(), generators: [unit] };
    select('generator', 'G1');
    const { unmount } = render(withQueryClient(<ElementFormFields />));
    const rows = screen.getByTestId('inspector-properties');
    expect(rows).toHaveTextContent('Cost of a MWhnot given$/MWh');
    // Any other value the unit lacks is ANDES's to report.
    expect(rows).not.toHaveTextContent('pmax');
    const user = userEvent.setup();
    await user.click(screen.getByLabelText('Edit Cost of a MWh'));
    await user.type(screen.getByTestId('edit-input-cost_c1').querySelector('input')!, '21{Enter}');
    await waitFor(() =>
      expect(putSpy).toHaveBeenCalledWith(expect.stringContaining('/PV/G1'), {
        params: { cost_c1: 21 },
      }),
    );
    unmount();
    // While a run is under way there is nothing to give it with.
    usePflowStore.setState({ isRunning: true });
    render(withQueryClient(<ElementFormFields />));
    expect(screen.queryByLabelText('Edit Cost of a MWh')).not.toBeInTheDocument();
    usePflowStore.setState({ isRunning: false });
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

  it('changes a motor in the case itself', async () => {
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
  const select = (modelClass: string, idx: string) => {
    mockTopology = OTHER_MODELS;
    useSessionStore.setState({ sessionId: parseSessionId('test-session-id') });
    useCaseStore.setState({
      selection: { primaryPath: parseWorkspacePath('case.raw'), addfiles: [] },
      selectedElement: selectionOf({ kind: modelClass, idx }, OTHER_MODELS),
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
});
