/**
 * Tests for ``<LoadsGrid />`` (v3 Unit 13).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, screen } from '@testing-library/react';
import { renderWithQuery as render } from '../../helpers/gridQuery';
import { withFields } from '../../helpers/withFields';
import userEvent from '@testing-library/user-event';

import { useCaseStore } from '@/store/case';
import { usePflowStore } from '@/store/pflow';
import { useSldStore } from '@/store/sld';
import { parseRunId, parseWorkspacePath } from '@/api/types';
import type { PflowResult, TopologySummary } from '@/api/types';

let mockTopology: TopologySummary | null = null;
vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return { ...actual, useCurrentTopology: () => mockTopology && withFields(mockTopology) };
});

import { PropertiesAccordion } from '@/components/inspector/PropertiesAccordion';
import { LoadsGrid } from '@/components/data-grid/LoadsGrid';

const TOPOLOGY: TopologySummary = {
  state: 'pre-setup',
  buses: [],
  lines: [],
  transformers: [],
  generators: [],
  loads: [{ idx: '0', name: 'Load0', kind: 'PQ', params: { bus: 3, p0: 90, q0: 30 } }],
};

/**
 * A kundur-like load: the case gives it as per-unit setpoints on a 100 MVA base
 * (p0 9.67, q0 1.0), the power flow solves it as 967 MW and 100 MVAr.
 */
const KUNDUR_TOPOLOGY: TopologySummary = {
  state: 'committed',
  buses: [],
  lines: [],
  transformers: [],
  generators: [],
  loads: [
    { idx: 'PQ_1', name: 'PQ_1', kind: 'PQ', params: { bus: 7, p0: 9.67, q0: 1.0 } },
    { idx: 'PQ_2', name: 'PQ_2', kind: 'PQ', params: { bus: 8, p0: 17.67, q0: 1.0 } },
  ],
};

function pfWithLoads(): PflowResult {
  return {
    run_id: parseRunId('run-1'),
    converged: true,
    iterations: 4,
    mismatch: 1e-6,
    bus_voltages: {},
    bus_angles: {},
    line_flows: {},
    load_consumption: {
      PQ_1: { p: 967, q: 100, bus: 7 },
      PQ_2: { p: 1767.5, q: 99.75, bus: 8 },
    },
  } as unknown as PflowResult;
}

/** The P and Q cells of a row, found by column key so a new column shifts nothing. */
function pq(rowId: string): (string | null)[] {
  return ['p', 'q'].map((key) => screen.getByTestId(`loads-grid-cell-${rowId}-${key}`).textContent);
}

beforeEach(() => {
  mockTopology = null;
  usePflowStore.setState({ lastRun: null, isRunning: false, error: null });
  useCaseStore.setState({
    selection: { primaryPath: parseWorkspacePath('ieee14.raw'), addfiles: [] },
    selectedElement: null,
  });
  useSldStore.setState({ selectedNodeId: null });
});

afterEach(() => {
  cleanup();
  mockTopology = null;
});

describe('<LoadsGrid />', () => {
  it('renders one row per load with load- prefixed rowId', () => {
    mockTopology = TOPOLOGY;
    render(<LoadsGrid />);
    expect(screen.getByTestId('loads-grid-row-load-0')).toBeInTheDocument();
  });

  describe('a record of how a load varies with the voltage', () => {
    const load = (idx: string, bus: number) => ({
      idx,
      name: idx,
      kind: 'PQ',
      group: 'StaticLoad',
      params: { bus, p0: 0.5, q0: 0.1, u: 1 },
    });
    const record = (idx: string, pq: string, shares: number[], u = 1) => {
      const [kpp, kpi, kpz, kqp, kqi, kqz] = shares as [
        number,
        number,
        number,
        number,
        number,
        number,
      ];
      return {
        idx,
        name: idx,
        kind: 'ZIP',
        group: 'DynLoad',
        params: { pq, kpp, kpi, kpz, kqp, kqi, kqz, u },
      };
    };
    const withRecords = {
      ...TOPOLOGY,
      loads: [
        load('A', 1),
        load('B', 1),
        load('C', 1),
        load('D', 1),
        record('ZIP_1', 'A', [40, 30, 30, 0, 0, 100]),
        record('ZIP_2', 'B', [100, 0, 0, 100, 0, 0]),
        record('ZIP_3', 'C', [0, 0, 100, 0, 0, 100], 0),
        record('ZIP_4', 'gone', [0, 0, 100, 0, 0, 100]),
      ],
    } as TopologySummary;
    const dependence = (id: string) => screen.getByTestId(`loads-grid-cell-load-${id}-dependence`);

    it('is a column of the load it is of, and no row', () => {
      mockTopology = withRecords;
      render(<LoadsGrid />);
      for (const id of ['ZIP_1', 'ZIP_2', 'ZIP_3']) {
        expect(screen.queryByTestId(`loads-grid-row-load-${id}`)).toBeNull();
      }
      expect(dependence('A')).toHaveTextContent('mixed');
      expect(dependence('A').title).toBe(
        'ZIP ZIP_1. Active power: 40% constant power, 30% constant current, 30% constant impedance. Reactive power: 100% constant impedance.',
      );
      expect(dependence('B')).toHaveTextContent('constant power');
      expect(dependence('C')).toHaveTextContent('constant impedance (off)');
      expect(dependence('D')).toHaveTextContent('—');
    });

    it('keeps its row when it names no listed load', () => {
      mockTopology = withRecords;
      render(<LoadsGrid />);
      expect(screen.getByTestId('loads-grid-row-load-ZIP_4')).toBeInTheDocument();
      expect(dependence('ZIP_4')).toHaveTextContent('constant impedance');
    });

    it('is reached from the row of its load, in the Inspector, and leads back', async () => {
      const user = userEvent.setup();
      mockTopology = withRecords;
      render(
        <>
          <LoadsGrid />
          <PropertiesAccordion />
        </>,
      );
      await user.click(screen.getByTestId('loads-grid-row-load-A'));
      await user.click(screen.getByTestId('load-dependence-row-ZIP-ZIP_1'));
      expect(useCaseStore.getState().selectedElement).toEqual({
        kind: 'load',
        idx: 'ZIP_1',
        modelClass: 'ZIP',
      });
      expect(screen.getByTestId('inspector-properties')).toHaveTextContent('kpz');
      // The load stays picked on the diagram and in the table.
      expect(useSldStore.getState().selectedNodeId).toBe('load-A');
      expect(screen.getByTestId('loads-grid-row-load-A')).toHaveAttribute('data-selected', 'true');
      await user.click(screen.getByTestId('load-dependence-row-PQ-A'));
      expect(useCaseStore.getState().selectedElement?.idx).toBe('A');
      // A load with no record has no such section.
      await user.click(screen.getByTestId('loads-grid-row-load-D'));
      expect(screen.queryByTestId('load-dependence-section')).toBeNull();
    });

    it('marks the row of its load when it is what is selected', () => {
      mockTopology = withRecords;
      useSldStore.setState({ selectedNodeId: 'load-ZIP_2' });
      render(<LoadsGrid />);
      expect(screen.getByTestId('loads-grid-row-load-B')).toHaveAttribute('data-selected', 'true');
    });
  });

  it('row click sets selectedElement to {kind:"load", idx}', async () => {
    const user = userEvent.setup();
    mockTopology = TOPOLOGY;
    render(<LoadsGrid />);
    await user.click(screen.getByTestId('loads-grid-row-load-0'));
    expect(useCaseStore.getState().selectedElement).toEqual({ kind: 'load', idx: '0' });
    expect(useSldStore.getState().selectedNodeId).toBe('load-0');
  });

  it('shows no consumption before power flow has run, not the per-unit setpoint', () => {
    mockTopology = KUNDUR_TOPOLOGY;
    render(<LoadsGrid />);
    expect(pq('load-PQ_1')).toEqual(['—', '—']);
    expect(pq('load-PQ_2')).toEqual(['—', '—']);
  });

  it('fills P and Q from the PF result, in MW and MVAr, as the diagram prints them', () => {
    mockTopology = KUNDUR_TOPOLOGY;
    usePflowStore.setState({ lastRun: pfWithLoads(), isRunning: false, error: null });
    render(<LoadsGrid />);
    expect(pq('load-PQ_1')).toEqual(['967.000', '100.000']);
    expect(pq('load-PQ_2')).toEqual(['1767.500', '99.750']);
  });

  it('leaves P and Q empty when the power flow did not converge', () => {
    mockTopology = KUNDUR_TOPOLOGY;
    usePflowStore.setState({
      lastRun: { ...pfWithLoads(), converged: false } as PflowResult,
      isRunning: false,
      error: null,
    });
    render(<LoadsGrid />);
    expect(pq('load-PQ_1')).toEqual(['—', '—']);
  });

  it('leaves a load the PF result has no row for empty', () => {
    mockTopology = KUNDUR_TOPOLOGY;
    const pf = pfWithLoads();
    delete (pf.load_consumption as Record<string, unknown>)['PQ_1'];
    usePflowStore.setState({ lastRun: pf, isRunning: false, error: null });
    render(<LoadsGrid />);
    expect(pq('load-PQ_1')).toEqual(['—', '—']);
    expect(pq('load-PQ_2')).toEqual(['1767.500', '99.750']);
  });

  it('explains on the P and Q headings where the figures come from', () => {
    mockTopology = KUNDUR_TOPOLOGY;
    render(<LoadsGrid />);
    for (const key of ['p', 'q']) {
      expect(screen.getByTestId(`loads-grid-header-${key}`)).toHaveAttribute(
        'title',
        expect.stringContaining('power flow'),
      );
    }
  });
});

describe('<LoadsGrid /> with a motor among the loads', () => {
  it('lists it with a dash for its power, though a load of the same idx was solved', () => {
    mockTopology = {
      ...KUNDUR_TOPOLOGY,
      loads: [{ idx: 'PQ_2', name: 'Pump', kind: 'CIM5BL', group: 'Motor', params: { bus: 7 } }],
    };
    usePflowStore.setState({ lastRun: pfWithLoads(), isRunning: false, error: null });
    render(<LoadsGrid />);
    expect(screen.getByTestId('loads-grid-row-load-PQ_2')).toHaveTextContent('Pump');
    expect(screen.getByTestId('loads-grid-cell-load-PQ_2-p')).toHaveTextContent('—');
  });
});
