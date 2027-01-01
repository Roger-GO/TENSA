/**
 * The element tables (Buses, Lines, Transformers, Generators, Loads, Shunts) as tables
 * whose values can be changed: which cells, which request each sends and in which
 * unit, what a table says while a run is under way, the filter and a paste.
 *
 * The API client is stubbed, so each test reads the requests that went out.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { parseRunId, parseSessionId, parseWorkspacePath } from '@/api/types';
import type { TopologySummary } from '@/api/types';
import { useCaseStore } from '@/store/case';
import { usePflowStore } from '@/store/pflow';
import { useRunsStore } from '@/store/runs';
import { useSessionStore } from '@/store/session';
import { subscribeRouteEdit, useSldStore } from '@/store/sld';
import { useUnitsStore } from '@/store/units';
import { lineFlow } from '../../helpers/lineFlow';
import { renderWithQuery as render } from '../../helpers/gridQuery';
import { withFields } from '../../helpers/withFields';

const client = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  delete: vi.fn(),
}));
vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client');
  return { ...actual, andesClient: client };
});

let mockTopology: TopologySummary | null = null;
vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return { ...actual, useCurrentTopology: () => mockTopology && withFields(mockTopology) };
});

const toastMock = vi.hoisted(() => ({
  success: vi.fn(),
  info: vi.fn(),
  warning: vi.fn(),
  error: vi.fn(),
  dismiss: vi.fn(),
}));
vi.mock('@/lib/toast', () => ({ toast: toastMock }));

import { BusesGrid } from '@/components/data-grid/BusesGrid';
import { GeneratorsGrid } from '@/components/data-grid/GeneratorsGrid';
import { LinesGrid } from '@/components/data-grid/LinesGrid';
import { LoadsGrid } from '@/components/data-grid/LoadsGrid';
import { ShuntsGrid } from '@/components/data-grid/ShuntsGrid';
import { TransformersGrid } from '@/components/data-grid/TransformersGrid';

const TOPOLOGY: TopologySummary = {
  state: 'pre-setup',
  buses: [
    {
      idx: 1,
      name: 'Bus1',
      kind: 'Bus',
      params: { Vn: 230, vmin: 0.9, vmax: 1.1, area: 1, zone: 1 },
    },
    {
      idx: 2,
      name: 'Bus2',
      kind: 'Bus',
      params: { Vn: 115, vmin: 0.95, vmax: 1.05, area: 1, zone: 2 },
    },
  ],
  lines: [
    {
      idx: 'L1',
      name: 'Line1-2',
      kind: 'Line',
      params: { bus1: 1, bus2: 2, r: 0.01, x: 0.1, b: 0.02, u: 1, rate_a: 100 },
    },
    // No rating: rate_a is 0.
    {
      idx: 'L2',
      name: 'Line2-3',
      kind: 'Line',
      params: { bus1: 2, bus2: 3, r: 0.02, x: 0.2, b: 0.04, u: 1, rate_a: 0 },
    },
  ],
  transformers: [
    {
      idx: 'T1',
      name: 'Tr1-2',
      kind: 'Line',
      params: {
        ...{ bus1: 1, bus2: 2, Sn: 150, Vn1: 220, Vn2: 115, r: 0.001, x: 0.08, b: 0 },
        ...{ tap: 1.02, phi: 0, trans: 1, u: 1, rate_a: 150 },
      },
    },
  ],
  generators: [
    { idx: 1, name: 'PV_1', kind: 'PV', params: { bus: 1, p0: 0.4, v0: 1.02 } },
    { idx: 2, name: 'Slack_2', kind: 'Slack', params: { bus: 2, p0: 0.7, v0: 1.04 } },
    { idx: 'G1', name: 'GENROU_1', kind: 'GENROU', params: { bus: 1, gen: 1, M: 13 } },
  ],
  loads: [
    { idx: 'PQ_1', name: 'PQ_1', kind: 'PQ', params: { bus: 1, p0: 0.5, q0: 0.1 } },
    // A dynamic load: it takes over PQ_1 and has shares, no bus or power of its own.
    {
      idx: 'Z_1',
      name: 'Z_1',
      kind: 'ZIP',
      params: { pq: 'PQ_1', kpp: 50, kpi: 30, kpz: 20, kqp: 100, kqi: 0, kqz: 0, u: 1 },
    },
  ],
  shunts: [{ idx: 'S1', name: 'S1', kind: 'Shunt', params: { bus: 2, b: 0.19, g: 0 } }],
};

function cell(grid: string, rowId: string, key: string): HTMLElement {
  return screen.getByTestId(`${grid}-grid-cell-${rowId}-${key}`);
}

function visibleRowIds(grid: string): string[] {
  return screen
    .getAllByRole('row')
    .map((r) => r.getAttribute('data-testid'))
    .filter((id): id is string => id !== null && id.startsWith(`${grid}-grid-row-`))
    .map((id) => id.replace(`${grid}-grid-row-`, ''));
}

/** The `PUT` requests sent so far, as `[path, body]`. */
function puts(): [string, unknown][] {
  return client.put.mock.calls.map((call) => [
    call[0] as string,
    (call[1] as { body: unknown }).body,
  ]);
}

async function typeInto(
  user: ReturnType<typeof userEvent.setup>,
  target: HTMLElement,
  text: string,
) {
  await user.dblClick(target);
  await user.keyboard(`${text}{Enter}`);
}

beforeEach(() => {
  vi.clearAllMocks();
  mockTopology = TOPOLOGY;
  useSessionStore.setState({ sessionId: parseSessionId('s1') });
  useCaseStore.setState({
    selection: { primaryPath: parseWorkspacePath('ieee14.raw'), addfiles: [] },
    selectedElement: null,
  });
  usePflowStore.setState({ lastRun: null, isRunning: false, error: null });
  useRunsStore.setState({ runs: {} });
  useSldStore.setState({ selectedNodeId: null });
  useUnitsStore.setState({ mode: 'pu' });
  client.put.mockResolvedValue({ idx: '1', name: 'x', kind: 'Bus', params: {} });
  client.post.mockResolvedValue({ ...TOPOLOGY, state: 'pre-setup' });
});

afterEach(() => {
  cleanup();
  mockTopology = null;
  useUnitsStore.setState({ mode: 'pu' });
});

describe('<BusesGrid /> editing', () => {
  it("opens the case's own values to editing and leaves the results alone", () => {
    render(<BusesGrid />);
    for (const key of ['vn_kv', 'v_min_pu', 'v_max_pu', 'area', 'zone']) {
      expect(cell('buses', '1', key)).toHaveAttribute('data-editable', 'true');
    }
    for (const key of ['idx', 'name', 'v', 'limit_check', 'theta', 'p_inj', 'q_inj']) {
      expect(cell('buses', '1', key)).not.toHaveAttribute('data-editable');
    }
  });

  it('says how to edit, and offers the filter, Copy and Export', () => {
    render(<BusesGrid />);
    expect(screen.getByTestId('buses-grid-hint')).toHaveTextContent(
      'Double-click a value to change it, or paste values copied from a spreadsheet.',
    );
    expect(screen.getByTestId('buses-grid-filter')).toBeInTheDocument();
    expect(screen.getByTestId('buses-grid-copy')).toBeInTheDocument();
    expect(screen.getByTestId('export-menu-trigger')).toBeInTheDocument();
  });

  it('writes a typed limit to the bus, as the number typed', async () => {
    const user = userEvent.setup();
    render(<BusesGrid />);
    await typeInto(user, cell('buses', '1', 'v_max_pu'), '1.08');
    expect(puts()).toEqual([['/sessions/s1/elements/Bus/1', { params: { v_max_pu: 1.08 } }]]);
  });

  it('writes a limit typed in kV per unit on the rated voltage of its own bus', async () => {
    const user = userEvent.setup();
    useUnitsStore.setState({ mode: 'actual' });
    render(<BusesGrid />);
    // Bus 2 is 115 kV: 120.75 kV is 1.05 pu. Bus 1 is 230 kV: 207 kV is 0.9 pu.
    expect(cell('buses', '2', 'v_max_pu')).toHaveTextContent('120.75');
    await typeInto(user, cell('buses', '2', 'v_max_pu'), '126.5');
    await typeInto(user, cell('buses', '1', 'v_min_pu'), '218.5');
    const [first, second] = puts().map(([, body]) => body as { params: Record<string, number> });
    expect(first?.params.v_max_pu).toBeCloseTo(1.1, 10);
    expect(second?.params.v_min_pu).toBeCloseTo(0.95, 10);
  });

  it('writes the limits of a kV paste on the rated voltage the same paste gives the bus', async () => {
    const user = userEvent.setup();
    useUnitsStore.setState({ mode: 'actual' });
    render(<BusesGrid />);
    // Bus 1 is rated 230 kV; the block rates it 220 kV with limits of 198 and 242 kV, which
    // are 0.9 and 1.1 pu on the new rating (on the old one they would be 0.861 and 1.052).
    await user.click(cell('buses', '1', 'vn_kv'));
    fireEvent.paste(screen.getByTestId('buses-grid'), {
      clipboardData: { getData: () => '220\t\t198\t242\n' },
    });
    await waitFor(() => expect(client.put).toHaveBeenCalled());
    expect(puts()).toEqual([
      ['/sessions/s1/elements/Bus/1', { params: { vn_kv: 220, v_min_pu: 0.9, v_max_pu: 1.1 } }],
    ]);
  });

  it('writes a per-unit paste of the rated voltage and limits as typed', async () => {
    const user = userEvent.setup();
    render(<BusesGrid />);
    await user.click(cell('buses', '1', 'vn_kv'));
    fireEvent.paste(screen.getByTestId('buses-grid'), {
      clipboardData: { getData: () => '220\t\t0.95\t1.05\n' },
    });
    await waitFor(() => expect(client.put).toHaveBeenCalled());
    expect(puts()).toEqual([
      ['/sessions/s1/elements/Bus/1', { params: { vn_kv: 220, v_min_pu: 0.95, v_max_pu: 1.05 } }],
    ]);
  });

  it('writes the rated voltage, area and zone', async () => {
    const user = userEvent.setup();
    render(<BusesGrid />);
    await typeInto(user, cell('buses', '1', 'vn_kv'), '220');
    await typeInto(user, cell('buses', '2', 'zone'), '3');
    expect(puts()).toEqual([
      ['/sessions/s1/elements/Bus/1', { params: { vn_kv: 220 } }],
      ['/sessions/s1/elements/Bus/2', { params: { zone: 3 } }],
    ]);
  });

  it('shows why a value was refused, under the bar', async () => {
    const user = userEvent.setup();
    const { ProblemDetailsError } = await import('@/api/client');
    client.put.mockRejectedValueOnce(
      new ProblemDetailsError({
        title: 'Unprocessable',
        status: 422,
        detail: 'no such bus',
      } as never),
    );
    render(<BusesGrid />);
    await typeInto(user, cell('buses', '1', 'v_max_pu'), '1.08');
    expect(await screen.findByTestId('buses-grid-edit-error')).toHaveTextContent(
      'Could not set upper voltage limit of Bus 1. no such bus.',
    );
  });

  it('pastes a column of limits from a spreadsheet, a request per bus', async () => {
    const user = userEvent.setup();
    render(<BusesGrid />);
    await user.click(cell('buses', '1', 'v_min_pu'));
    fireEvent.paste(screen.getByTestId('buses-grid'), {
      clipboardData: { getData: () => '0.92\t1.07\n0.96\t1.04\n' },
    });
    await waitFor(() => expect(client.put).toHaveBeenCalledTimes(2));
    expect(puts()).toEqual([
      ['/sessions/s1/elements/Bus/1', { params: { v_min_pu: 0.92, v_max_pu: 1.07 } }],
      ['/sessions/s1/elements/Bus/2', { params: { v_min_pu: 0.96, v_max_pu: 1.04 } }],
    ]);
  });

  it('filters the rows by any cell', async () => {
    const user = userEvent.setup();
    render(<BusesGrid />);
    await user.type(screen.getByTestId('buses-grid-filter'), '115');
    expect(visibleRowIds('buses')).toEqual(['2']);
  });

  it('keeps the grid free of editing before a case is loaded', () => {
    mockTopology = null;
    render(<BusesGrid />);
    expect(screen.queryByTestId('buses-grid-hint')).not.toBeInTheDocument();
    expect(screen.getByTestId('buses-grid-empty')).toBeInTheDocument();
  });
});

describe('a table after a run', () => {
  beforeEach(() => {
    mockTopology = { ...TOPOLOGY, state: 'committed' };
  });

  it('is changed as before it, by a value typed and by a paste', async () => {
    const user = userEvent.setup();
    render(<BusesGrid />);
    expect(screen.getByTestId('buses-grid-hint')).toHaveTextContent('Double-click a value');
    await user.dblClick(cell('buses', '1', 'v_max_pu'));
    await user.keyboard('1.07{Enter}');
    await waitFor(() =>
      expect(client.put).toHaveBeenCalledWith(
        '/sessions/s1/elements/Bus/1',
        expect.objectContaining({ body: { params: { v_max_pu: 1.07 } } }),
      ),
    );
    await user.click(cell('buses', '1', 'v_min_pu'));
    fireEvent.paste(screen.getByTestId('buses-grid'), {
      clipboardData: { getData: () => '0.92' },
    });
    await waitFor(() =>
      expect(client.put).toHaveBeenCalledWith(
        '/sessions/s1/elements/Bus/1',
        expect.objectContaining({ body: { params: { v_min_pu: 0.92 } } }),
      ),
    );
  });

  it('takes no paste while a run is under way, and says why', async () => {
    usePflowStore.setState({ isRunning: true });
    const user = userEvent.setup();
    render(<BusesGrid />);
    await user.click(cell('buses', '1', 'v_min_pu'));
    fireEvent.paste(screen.getByTestId('buses-grid'), {
      clipboardData: { getData: () => '0.92' },
    });
    await waitFor(() =>
      expect(toastMock.info).toHaveBeenCalledWith(
        'Nothing was pasted. Wait for the power flow to finish.',
      ),
    );
    expect(client.put).not.toHaveBeenCalled();
  });

  it('can still be filtered and copied', async () => {
    const user = userEvent.setup();
    render(<LinesGrid />);
    await user.type(screen.getByTestId('lines-grid-filter'), 'L2');
    expect(visibleRowIds('lines')).toEqual(['line-L2']);
    expect(screen.getByTestId('lines-grid-copy')).toBeEnabled();
  });
});

describe('<LinesGrid /> editing', () => {
  it('opens the line parameters and the rating, and leaves the results alone', () => {
    render(<LinesGrid />);
    for (const key of ['r_pu', 'x_pu', 'b_pu', 'u', 'rate_a_mva']) {
      expect(cell('lines', 'line-L1', key)).toHaveAttribute('data-editable', 'true');
    }
    for (const key of ['p_from', 'loss', 'loading', 'loading_check']) {
      expect(cell('lines', 'line-L1', key)).not.toHaveAttribute('data-editable');
    }
  });

  it('writes the typed value to the line by its idx', async () => {
    const user = userEvent.setup();
    render(<LinesGrid />);
    await typeInto(user, cell('lines', 'line-L1', 'x_pu'), '0.15');
    expect(puts()).toEqual([['/sessions/s1/elements/Line/L1', { params: { x_pu: 0.15 } }]]);
  });

  it('rates an unrated line, which says so, and takes a line out of service', async () => {
    const user = userEvent.setup();
    render(<LinesGrid />);
    expect(cell('lines', 'line-L2', 'rate_a_mva')).toHaveTextContent('not given');
    await user.dblClick(cell('lines', 'line-L2', 'rate_a_mva'));
    expect(screen.getByTestId('lines-grid-editor')).toHaveValue('');
    await user.keyboard('150{Enter}');
    await typeInto(user, cell('lines', 'line-L1', 'u'), '0');
    expect(puts()).toEqual([
      ['/sessions/s1/elements/Line/L2', { params: { rate_a_mva: 150 } }],
      ['/sessions/s1/elements/Line/L1', { params: { u: 0 } }],
    ]);
  });
});

describe('<GeneratorsGrid /> editing', () => {
  it('opens the set-points of a static generator, and nothing of a machine', () => {
    render(<GeneratorsGrid />);
    for (const row of ['pv-1', 'slack-2']) {
      expect(cell('generators', row, 'p_mw')).toHaveAttribute('data-editable', 'true');
      expect(cell('generators', row, 'v_set_pu')).toHaveAttribute('data-editable', 'true');
    }
    // A machine has no p0 or v0: its parameters are in the Machines table.
    expect(cell('generators', 'genrou-G1', 'p_mw')).not.toHaveAttribute('data-editable');
    expect(cell('generators', 'genrou-G1', 'p_mw')).toHaveTextContent('—');
    expect(cell('generators', 'pv-1', 'p')).not.toHaveAttribute('data-editable');
  });

  it('writes to the model of the row, PV or Slack', async () => {
    const user = userEvent.setup();
    render(<GeneratorsGrid />);
    await typeInto(user, cell('generators', 'pv-1', 'p_mw'), '45');
    await typeInto(user, cell('generators', 'slack-2', 'v_set_pu'), '1.05');
    expect(puts()).toEqual([
      ['/sessions/s1/elements/PV/1', { params: { p_mw: 45 } }],
      ['/sessions/s1/elements/Slack/2', { params: { v_set_pu: 1.05 } }],
    ]);
  });

  it('filters by kind', async () => {
    const user = userEvent.setup();
    render(<GeneratorsGrid />);
    await user.type(screen.getByTestId('generators-grid-filter'), 'pv');
    expect(visibleRowIds('generators')).toEqual(['pv-1']);
  });
});

describe('<LoadsGrid /> editing', () => {
  it('writes the set-points of a load', async () => {
    const user = userEvent.setup();
    render(<LoadsGrid />);
    expect(cell('loads', 'load-PQ_1', 'p')).not.toHaveAttribute('data-editable');
    await typeInto(user, cell('loads', 'load-PQ_1', 'p_mw'), '55');
    expect(puts()).toEqual([['/sessions/s1/elements/PQ/PQ_1', { params: { p_mw: 55 } }]]);
  });

  it('says what the load is to draw as its form does, and which values a power flow solved', () => {
    render(<LoadsGrid />);
    const heading = (key: string) => screen.getByTestId(`loads-grid-header-${key}`);
    expect(heading('p_mw')).toHaveTextContent('Active power (MW)');
    expect(heading('q_mvar')).toHaveTextContent('Reactive power (MVAr)');
    expect(cell('loads', 'load-PQ_1', 'p_mw')).toHaveTextContent('50');
    expect(heading('p_mw')).toHaveAttribute('title', expect.stringContaining('What it draws.'));
    expect(heading('p')).toHaveTextContent('P solved (MW)');
    expect(heading('q')).toHaveTextContent('Q solved (MVAr)');
  });
});

describe('<TransformersGrid />', () => {
  it('lists the transformers, which the table of the lines leaves out, with what a line has not', () => {
    render(<TransformersGrid />);
    expect(screen.getByRole('table', { name: 'Transformers' })).toBeInTheDocument();
    expect(visibleRowIds('transformers')).toEqual(['transformer-T1']);
    const shown = (key: string) => cell('transformers', 'transformer-T1', key);
    expect(shown('rate_mva')).toHaveTextContent('150');
    expect(shown('vn_from_kv')).toHaveTextContent('220');
    expect(shown('vn_to_kv')).toHaveTextContent('115');
    expect(shown('tap')).toHaveTextContent('1.02');
    expect(shown('x_pu')).toHaveTextContent('0.08');
    cleanup();
    render(<LinesGrid />);
    expect(visibleRowIds('lines')).toEqual(['line-L1', 'line-L2']);
  });

  it('writes its values as those of a transformer, whose ratio is not the one of the engine', async () => {
    const user = userEvent.setup();
    render(<TransformersGrid />);
    await typeInto(user, cell('transformers', 'transformer-T1', 'tap'), '1.05');
    await typeInto(user, cell('transformers', 'transformer-T1', 'shift_deg'), '30');
    await typeInto(user, cell('transformers', 'transformer-T1', 'u'), '0');
    await waitFor(() => expect(client.put).toHaveBeenCalledTimes(3));
    expect(puts()).toEqual([
      ['/sessions/s1/elements/Transformer/T1', { params: { tap: 1.05 } }],
      ['/sessions/s1/elements/Transformer/T1', { params: { shift_deg: 30 } }],
      ['/sessions/s1/elements/Transformer/T1', { params: { u: 0 } }],
    ]);
  });

  it('shows the flow and the loading, and picks the transformer on the diagram', async () => {
    const user = userEvent.setup();
    const picked = vi.fn();
    const unsubscribe = subscribeRouteEdit(picked);
    usePflowStore.setState({
      lastRun: {
        engine: 'andes',
        run_id: parseRunId('run-1'),
        converged: true,
        iterations: 3,
        mismatch: 1e-8,
        bus_voltages: {},
        bus_angles: {},
        line_flows: {
          T1: lineFlow(
            160,
            5,
            { from: 1, to: 2 },
            { p_to: -159, q_to: 1, loss: 1, rate_a: 150, loading_pct: 106.7 },
          ),
        },
      },
    });
    render(<TransformersGrid />);
    expect(cell('transformers', 'transformer-T1', 'p_from')).toHaveTextContent('160');
    expect(cell('transformers', 'transformer-T1', 'loading_check')).toHaveTextContent(
      'Over rating',
    );
    await user.click(screen.getByTestId('transformers-grid-row-transformer-T1'));
    expect(useCaseStore.getState().selectedElement).toEqual({ kind: 'transformer', idx: 'T1' });
    expect(useSldStore.getState().selectedNodeId).toBe('transformer-T1');
    expect(picked).toHaveBeenCalledWith('T1', 'edit');
    unsubscribe();
  });
});

describe('<ShuntsGrid /> editing', () => {
  it('writes B and G', async () => {
    const user = userEvent.setup();
    render(<ShuntsGrid />);
    await typeInto(user, cell('shunts', 'shunt-S1', 'b_mvar'), '25');
    await typeInto(user, cell('shunts', 'shunt-S1', 'g_mw'), '1');
    expect(puts()).toEqual([
      ['/sessions/s1/elements/Shunt/S1', { params: { b_mvar: 25 } }],
      ['/sessions/s1/elements/Shunt/S1', { params: { g_mw: 1 } }],
    ]);
  });
});
