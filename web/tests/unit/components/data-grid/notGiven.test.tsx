/**
 * A value the case does not give reads as not given in every table and in the
 * Inspector. The engine holds a number in its place (0.9 and 1.1 pu for the
 * voltage limits of a bus), which the topology lists like the case's own; the
 * `fields` of the topology and the case document tell the two apart. Both
 * answers here are what a server sent for a small system built from scratch.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderWithQuery as render } from '../../helpers/gridQuery';
import { useCaseStore } from '@/store/case';
import { usePflowStore } from '@/store/pflow';
import { useSessionStore } from '@/store/session';
import { parseRunId, parseSessionId, parseWorkspacePath } from '@/api/types';
import type { PflowResult } from '@/api/types';
import { BusesGrid } from '@/components/data-grid/BusesGrid';
import { GeneratorsGrid } from '@/components/data-grid/GeneratorsGrid';
import { LinesGrid } from '@/components/data-grid/LinesGrid';
import { LoadsGrid } from '@/components/data-grid/LoadsGrid';
import { ShuntsGrid } from '@/components/data-grid/ShuntsGrid';
import { GovernorsGrid, MachinesGrid } from '@/components/data-grid/ModelParamsGrid';
import { ViolationsGrid } from '@/components/data-grid/ViolationsGrid';
import { ElementFormFields } from '@/components/inspector/ElementFormFields';
import { captureDownloads, exportAs, readBlob } from '../../helpers/downloads';

const LOOSE_BUS = { Vn: 110, vmax: 1.1, vmin: 0.9, u: 1, v0: 1, a0: 0 };

const TOPOLOGY = {
  state: 'pre-setup',
  buses: [
    { idx: 1, name: 'North', kind: 'Bus', group: 'ACNode', key: 'bus:1', params: LOOSE_BUS },
    {
      idx: 2,
      name: 'South',
      kind: 'Bus',
      group: 'ACNode',
      key: 'bus:2',
      params: { ...LOOSE_BUS, area: 1 },
    },
  ],
  lines: [
    {
      idx: 'L1',
      name: 'L1',
      kind: 'Line',
      group: 'ACLine',
      key: 'branch:1-2-1',
      params: { bus1: 1, bus2: 2, r: 1e-8, x: 0.1, b: 0, rate_a: 0, u: 1 },
    },
  ],
  transformers: [],
  generators: [
    {
      idx: 'G',
      name: 'G',
      kind: 'PV',
      group: 'StaticGen',
      key: 'gen:1-1',
      params: { bus: 1, p0: 0.1, v0: 1, pmax: 999, pmin: -1, qmax: 999, qmin: -999, u: 1 },
    },
    {
      idx: 'M',
      name: 'M',
      kind: 'GENROU',
      group: 'SynGen',
      key: 'gen:1-1/machine',
      params: { bus: 1, gen: 'G', M: 8, D: 0, xd: 1.9, u: 1 },
    },
  ],
  loads: [
    {
      idx: 'D',
      name: 'D',
      kind: 'PQ',
      group: 'StaticLoad',
      key: 'load:2-1',
      params: { bus: 2, p0: 0.1, q0: 0, u: 1 },
    },
  ],
  shunts: [
    {
      idx: 'C',
      name: 'C',
      kind: 'Shunt',
      group: 'StaticShunt',
      key: 'shunt:2-1',
      params: { bus: 2, g: 0, b: 0.1, u: 1 },
    },
  ],
  controllers: [
    {
      idx: 'T',
      name: 'T',
      kind: 'TGOV1',
      group: 'TurbineGov',
      key: 'gen:1-1/governor',
      params: { syn: 'M', R: 0.04, VMAX: 1.2, u: 1 },
    },
  ],
  others: [],
  freq_hz: 60,
  base_mva: 100,
  buses_without_vn: [],
};

const NO_RECORD = { more: {}, in_service: true, name: null };

const DOCUMENT = {
  tensa_case: 1,
  name: 'untitled',
  base_mva: 100,
  freq_hz: 60,
  buses: [
    {
      ...NO_RECORD,
      key: 'bus:1',
      number: 1,
      vn_kv: 110,
      v_max_pu: null,
      v_min_pu: null,
      area: null,
      zone: null,
    },
    // The same two numbers, given.
    {
      ...NO_RECORD,
      key: 'bus:2',
      number: 2,
      vn_kv: 110,
      v_max_pu: 1.1,
      v_min_pu: 0.9,
      area: 1,
      zone: null,
    },
  ],
  lines: [
    { ...NO_RECORD, key: 'branch:1-2-1', r_pu: null, x_pu: 0.1, b_pu: null, rate_a_mva: null },
  ],
  transformers: [],
  generators: [
    {
      ...NO_RECORD,
      key: 'gen:1-1',
      p_mw: 10,
      v_set_pu: null,
      q_min_mvar: null,
      q_max_mvar: null,
      op: null,
    },
  ],
  loads: [{ ...NO_RECORD, key: 'load:2-1', p_mw: 10, q_mvar: null }],
  shunts: [{ ...NO_RECORD, key: 'shunt:2-1', g_mw: null, b_mvar: 10 }],
  dynamics: [],
  devices: [
    {
      key: 'gen:1-1/machine',
      kind: 'GENROU',
      refs: { bus: 'bus:1', gen: 'gen:1-1' },
      params: { M: 8 },
      values: null,
    },
    {
      key: 'gen:1-1/governor',
      kind: 'TGOV1',
      refs: { syn: 'gen:1-1/machine' },
      params: { R: 0.04 },
      values: null,
    },
  ],
  notes: [],
  ext: {},
};

/** Bus North over the limit an engine takes for it, South under its own. */
const SOLVED = {
  run_id: parseRunId('run-1'),
  converged: true,
  iterations: 3,
  mismatch: 1e-9,
  bus_voltages: { '1': 1.12, '2': 0.88 },
  bus_angles: { '1': 0, '2': 0 },
  line_flows: {},
  generator_outputs: { G: { p: 10, q: 4, v: 1.12, bus: 1, q_min: -99900, q_max: 99900 } },
  load_consumption: {},
  summary: {},
} as unknown as PflowResult;

/** Each record of the document as the topology carries it: what it gives, by its own names. */
const GIVEN = Object.fromEntries(
  [DOCUMENT.buses, DOCUMENT.lines, DOCUMENT.generators, DOCUMENT.loads, DOCUMENT.shunts].flatMap(
    (records) =>
      records.map((record) => [
        record.key,
        Object.fromEntries(Object.entries(record).filter(([, value]) => value !== null)),
      ]),
  ),
);
const said = <Entry extends { key: string }>(entry: Entry) => ({
  ...entry,
  fields: GIVEN[entry.key] ?? {},
});
const SAID = {
  ...TOPOLOGY,
  buses: TOPOLOGY.buses.map(said),
  lines: TOPOLOGY.lines.map(said),
  generators: TOPOLOGY.generators.map(said),
  loads: TOPOLOGY.loads.map(said),
  shunts: TOPOLOGY.shunts.map(said),
};

let topology: unknown = SAID;

function answer(url: string): Response {
  const body = url.endsWith('/case/neutral')
    ? DOCUMENT
    : url.endsWith('/topology')
      ? topology
      : null;
  return new Response(JSON.stringify(body ?? { title: 'Not here', status: 404 }), {
    status: body === null ? 404 : 200,
    headers: { 'Content-Type': 'application/json' },
  });
}

const cell = (id: string) => screen.findByTestId(id);

beforeEach(() => {
  topology = SAID;
  vi.spyOn(globalThis as unknown as { fetch: typeof fetch }, 'fetch').mockImplementation((input) =>
    Promise.resolve(answer(String(input instanceof Request ? input.url : input))),
  );
  useSessionStore.setState({ sessionId: parseSessionId('s-1'), recoveryInProgress: false });
  useCaseStore.setState({
    selection: { primaryPath: parseWorkspacePath('small.xlsx'), addfiles: [] },
    selectedElement: null,
  });
  usePflowStore.setState({ lastRun: null, lastSolved: null, isRunning: false, error: null });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  useSessionStore.setState({ sessionId: null });
  useCaseStore.setState({ selection: null, selectedElement: null });
  usePflowStore.setState({ lastRun: null, lastSolved: null });
});

describe('a value the case does not give', () => {
  it('reads as not given in the Buses table, and the same number given reads as the number', async () => {
    render(<BusesGrid />);
    await waitFor(async () =>
      expect(await cell('buses-grid-cell-1-v_min_pu')).toHaveTextContent('not given'),
    );
    expect(await cell('buses-grid-cell-1-v_max_pu')).toHaveTextContent('not given');
    expect(await cell('buses-grid-cell-1-zone')).toHaveTextContent('not given');
    expect(await cell('buses-grid-cell-1-vn_kv')).toHaveTextContent('110');
    expect(await cell('buses-grid-cell-2-v_min_pu')).toHaveTextContent('0.9');
    expect(await cell('buses-grid-cell-2-v_max_pu')).toHaveTextContent('1.1');
    // What the bus is judged on in its place is not hidden.
    expect((await cell('buses-grid-cell-1-v_min_pu')).title).toContain('0.9 is taken');
    expect((await cell('buses-grid-cell-2-v_min_pu')).title).toBe('');
  });

  it('is exported as empty', async () => {
    const downloads = captureDownloads();
    try {
      render(<BusesGrid />);
      await waitFor(async () =>
        expect(await cell('buses-grid-cell-1-v_min_pu')).toHaveTextContent('not given'),
      );
      await exportAs(userEvent.setup(), 'csv');
      const [, first, second] = (await readBlob(downloads.blobs[0]!)).split(/\r?\n/);
      expect(first?.split(',').slice(4, 6)).toEqual(['', '']);
      expect(second?.split(',').slice(4, 6)).toEqual(['0.9', '1.1']);
    } finally {
      downloads.restore();
    }
  });

  it('reads as not given in the tables of the network', async () => {
    render(
      <>
        <LinesGrid />
        <LoadsGrid />
        <ShuntsGrid />
      </>,
    );
    await waitFor(async () =>
      expect(await cell('lines-grid-cell-line-L1-r_pu')).toHaveTextContent('not given'),
    );
    expect(await cell('lines-grid-cell-line-L1-x_pu')).toHaveTextContent('0.1');
    expect(await cell('lines-grid-cell-line-L1-rate_a_mva')).toHaveTextContent('not given');
    expect(await cell('loads-grid-cell-load-D-p_mw')).toHaveTextContent('10');
    expect(await cell('loads-grid-cell-load-D-q_mvar')).toHaveTextContent('not given');
    expect(await cell('shunts-grid-cell-shunt-C-g_mw')).toHaveTextContent('not given');
    expect(await cell('shunts-grid-cell-shunt-C-b_mvar')).toHaveTextContent('10');
  });

  it('is no limit a generator is held to, and a machine keeps its dash', async () => {
    usePflowStore.setState({ lastRun: SOLVED, lastSolved: SOLVED });
    render(<GeneratorsGrid />);
    await waitFor(async () =>
      expect(await cell('generators-grid-cell-pv-G-v_set_pu')).toHaveTextContent('not given'),
    );
    const limit = await cell('generators-grid-cell-pv-G-q_min');
    expect(limit).toHaveTextContent('not given');
    expect(limit).toHaveAttribute('title', 'The case sets no limit here.');
    expect(await cell('generators-grid-cell-pv-G-p_mw')).toHaveTextContent('10');
    expect(await cell('generators-grid-cell-pv-G-p_max_mw')).toHaveTextContent('not given');
    expect(await cell('generators-grid-cell-pv-G-q_max')).toHaveTextContent('not given');
    expect(await cell('generators-grid-cell-pv-G-q_check')).toHaveTextContent('—');
    // The machine shows the limits of its static generator, and has no set-point to leave out.
    expect(await cell('generators-grid-cell-genrou-M-q_max')).toHaveTextContent('not given');
    expect(await cell('generators-grid-cell-genrou-M-v_set_pu')).toHaveTextContent('—');
  });

  it('reads as not given in the tables of the dynamic models', async () => {
    render(
      <>
        <MachinesGrid />
        <GovernorsGrid />
      </>,
    );
    await waitFor(async () =>
      expect(await cell('machines-grid-cell-GENROU-M-xd')).toHaveTextContent('not given'),
    );
    // H is M over two, and M is given.
    expect(await cell('machines-grid-cell-GENROU-M-H')).toHaveTextContent('4');
    expect(await cell('governors-grid-cell-TGOV1-T-R')).toHaveTextContent('0.04');
    expect(await cell('governors-grid-cell-TGOV1-T-VMAX')).toHaveTextContent('not given');
  });

  it('is told apart in the Violations table from a limit of the case', async () => {
    usePflowStore.setState({ lastRun: SOLVED, lastSolved: SOLVED });
    render(<ViolationsGrid />);
    const row = await screen.findByTestId('violations-grid-row-bus-1');
    await waitFor(() => expect(row).toHaveTextContent('Above vmax (not given: a usual limit)'));
    expect(screen.getByTestId('violations-grid-row-bus-2')).not.toHaveTextContent('not given');
  });

  it('reads as not given in the Inspector, with what is taken for it', async () => {
    useCaseStore.setState({ selectedElement: { kind: 'bus', idx: '1' } });
    render(<ElementFormFields />);
    const properties = await screen.findByTestId('inspector-properties');
    await waitFor(() =>
      expect(within(properties).getByTestId('inspector-stands-in-v_min_pu')).toHaveTextContent(
        '0.900000 is taken where one is needed',
      ),
    );
    expect(within(properties).getAllByText('not given')).toHaveLength(2);
    expect(within(properties).queryByTestId('inspector-stands-in-vn_kv')).toBeNull();
  });

  it('is shown as the engine has it where the topology does not say what the case gives', async () => {
    topology = TOPOLOGY;
    render(<BusesGrid />);
    expect(await cell('buses-grid-cell-1-v_min_pu')).toHaveTextContent('0.9');
  });
});
