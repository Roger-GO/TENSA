/** A result names its elements as the case does, in every table and in what leaves the page. */
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { AnalysisDocument, AnalysisRoutine } from '@/api/analysisTypes';
import { recordsToCsv } from '@/components/export/exportToCsv';
import { MatrixResult, ResultsTables } from '@/components/analyses/ResultsTables';
import { StudyResults } from '@/components/analyses/StudyResults';
import { curvesCsv } from '@/components/analyses/studyCurves';
import { elementsByKey } from '@/lib/elementKeys';
import { useCaseStore } from '@/store/case';
import type { TopologySummary } from '@/api/types';
import { CONTINGENCY, RING, answerOf } from '../../helpers/analyses';

vi.mock('@/api/queries', () => ({}));
vi.mock('@/components/plots/UPlot', () => ({ UPlot: () => null }));
vi.mock('@/components/export/exportToCsv', async (original) => ({
  ...(await original<typeof import('@/components/export/exportToCsv')>()),
  recordsToCsv: vi.fn(() => new Blob([''])),
}));

/** The ring with every element named. */
const NAMES: Record<string, string> = {
  'branch:1-2-1': 'Mill feeder with a long name, north side',
  'branch:2-3-1': 'Mill feeder with a long name, south side',
  'gen:1-1': 'Grid',
  'load:3-1': 'Mill',
};
const named = (entries: readonly { key?: string | null; name: string }[]) =>
  entries.map((entry) => ({ ...entry, name: NAMES[entry.key ?? ''] ?? entry.name }));
const CASE = {
  ...RING,
  lines: named(RING.lines),
  generators: named(RING.generators),
  loads: named(RING.loads),
} as unknown as TopologySummary;

const rows = (...keys: string[]) => keys.map((key) => ({ key }));

beforeEach(() => {
  useCaseStore.setState({ topology: CASE });
  vi.mocked(recordsToCsv).mockClear();
});
afterEach(() => {
  cleanup();
  useCaseStore.setState({ topology: null, selectedElement: null });
});

function show(routine: AnalysisRoutine, tables: unknown) {
  render(
    <ResultsTables
      routine={routine}
      document={{ tables } as unknown as AnalysisDocument}
      prefix="x"
    />,
  );
}

describe('the tables of a result', () => {
  it.each([
    ['pflow', 'buses', 'bus:1', 'North'],
    ['pflow', 'branches', 'branch:1-2-1', 'Mill feeder with a long name, north side'],
    ['pflow', 'generators', 'gen:1-1', 'Grid'],
    ['pflow', 'loads', 'load:3-1', 'Mill'],
    ['opf', 'generators', 'gen:1-1', 'Grid'],
    ['opf', 'buses', 'bus:1', 'North'],
    ['opf', 'branches', 'branch:1-2-1', 'Mill feeder with a long name, north side'],
    ['short_circuit', 'buses', 'bus:2', 'South'],
  ] as const)('%s, %s: the name stands before the key', (routine, table, key, name) => {
    show(routine, { [routine]: { status: 'ok', [table]: rows(key) } });
    const cell = screen.getByTestId(`analysis-x-${table}-cell-${key}-key`);
    expect(cell).toHaveTextContent(`${name} ${key}`);
    expect(cell).toHaveAttribute('title', `${name} (${key})`);
  });

  it('are filtered by the name, and copied with it in a column of its own', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    show('pflow', { pflow: { converged: true, buses: rows('bus:1', 'bus:2', 'bus:3') } });
    const table = within(screen.getByTestId('analysis-x-buses'));
    fireEvent.change(screen.getAllByRole('textbox')[0]!, { target: { value: 'sou' } });
    expect(table.queryByTestId('analysis-x-buses-row-bus:1')).toBeNull();
    fireEvent.click(screen.getAllByRole('button', { name: /^copy/i })[0]!);
    const [heading, row] = (writeText.mock.calls[0]![0] as string).split('\n');
    expect(heading).toMatch(/^Name\tKey\t/);
    expect(row).toMatch(/^South\tbus:2\t/);
  });

  it('have no name column where the case names nothing', () => {
    show('pflow', { pflow: { converged: true, buses: rows('bus:3') } });
    expect(screen.getByTestId('analysis-x-buses-cell-bus:3-key').textContent).toBe('bus:3');
  });
});

describe('a matrix', () => {
  it('names its rows and columns, and is filtered over all of its rows', () => {
    // Bus 2 comes after the first window of fifty rows.
    const rowKeys = [...Array.from({ length: 60 }, (_, i) => `bus:${i + 100}`), 'bus:2'];
    render(
      <MatrixResult
        prefix="x"
        value={{
          kind: 'ybus',
          rows: rowKeys,
          columns: ['bus:1'],
          values: rowKeys.map((_, i) => [i]),
        }}
      />,
    );
    expect(screen.getByRole('columnheader', { name: /North \(bus:1\)/ })).toBeInTheDocument();
    fireEvent.change(screen.getByRole('textbox', { name: 'Filter the rows by key or name' }), {
      target: { value: 'south' },
    });
    expect(screen.getByTestId('analysis-x-matrix-cell-bus:2-row')).toHaveTextContent('South bus:2');
    expect(screen.getByTestId('analysis-x-matrix-cell-bus:2-bus:1')).toHaveTextContent('60');
    expect(screen.getByText(/of the 1 found/)).toBeInTheDocument();
  });
});

describe('the table of a study', () => {
  const answer = answerOf('contingency', {
    method: 'The AC power flow of every outage, from the solution of the whole system',
    summary: { studied: 2, worst_key: 'branch:1-2-1' },
    tables: {
      outages: [
        {
          key: 'branch:1-2-1',
          solved: true,
          max_loading_pct: 120,
          max_loading_key: 'branch:2-3-1',
        },
        { key: 'branch:2-3-1', solved: true, max_loading_pct: 90, max_loading_key: 'branch:1-2-1' },
      ],
    },
  });
  const view = () =>
    render(<StudyResults engine="andes" answer={answer} analysis={CONTINGENCY} prefix="x" />);
  const TABLE = 'study-x-table-outages';

  it('keeps a column of elements wide enough to tell two of them apart', () => {
    view();
    for (const column of ['key', 'max_loading_key']) {
      const cell = screen.getByTestId(`${TABLE}-cell-0-${column}`);
      const letters = (cell.textContent ?? '').length;
      expect(letters).toBeGreaterThan(40);
      // The grid's figures are 7.2 px wide.
      expect(parseFloat(cell.style.minWidth)).toBeGreaterThan(letters * 7.2);
    }
  });

  it('exports the name and the key of every element of a row', async () => {
    view();
    await userEvent.click(screen.getByRole('button', { name: /export/i }));
    await userEvent.click(await screen.findByTestId('export-menu-csv'));
    const { columns, rows: written } = vi.mocked(recordsToCsv).mock.calls[0]![0];
    expect(columns.slice(0, 2)).toEqual(['Taken out, name', 'Taken out']);
    expect(written[0]!.slice(0, 2)).toEqual([NAMES['branch:1-2-1'], 'branch:1-2-1']);
    expect(written[0]).toContain(NAMES['branch:2-3-1']);
  });

  it('gives the method the whole width of the summary, and names the element in it', () => {
    view();
    expect(screen.getByText(/The AC power flow of every outage/).parentElement).toHaveClass(
      'col-span-full',
    );
    expect(screen.getByTestId('study-x-summary-studied').parentElement).not.toHaveClass(
      'col-span-full',
    );
    expect(screen.getByTestId('study-x-summary-worst_key')).toHaveTextContent(
      `${NAMES['branch:1-2-1']} (branch:1-2-1)`,
    );
  });
});

it('exports the curves of a study with the names of their lines', () => {
  curvesCsv(
    { name: 'voltage', label: 'Voltage', x: 'Loading', x_unit: '1', unit: 'pu' },
    [
      {
        engine: 'andes',
        answer: answerOf('cpf', { curves: { voltage: { x: [0], lines: { 'bus:1': [1] } } } }),
      },
    ],
    elementsByKey(CASE),
  );
  expect(vi.mocked(recordsToCsv).mock.calls[0]![0]).toEqual({
    columns: ['Name', 'Line', 'Loading', 'Voltage (pu)'],
    rows: [['North', 'bus:1', 0, 1]],
  });
});
