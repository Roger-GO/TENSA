/**
 * Pure readers and row builders for the analysis result tables and plots.
 * Missing values stay missing: table cells are empty and plot gaps are NaN.
 */
import type uPlot from 'uplot';
import type { AnalysisDocument, AnalysisRoutine } from '@/api/analysisTypes';
import { quantityLabel } from '@/lib/quantityLabels';

export type Cell = string | number | null;

export interface TableRow {
  id: string;
  [column: string]: Cell | undefined;
}

export interface MatrixTable {
  kind: string;
  rowKeys: readonly string[];
  columnKeys: readonly string[];
  /** Row-major values. A missing entry is an empty cell. */
  values: (number | null)[][];
}

export const MATRIX_ROW_WINDOW = 50;
export const MATRIX_COLUMN_WINDOW = 12;

export function degrees(radians: number | null | undefined): number | null {
  return radians == null ? null : (radians * 180) / Math.PI;
}

/** DataGrid calls this for null too; never turn a missing value into zero. */
export function cellText(value: Cell | undefined): string {
  if (value == null) return '';
  if (typeof value === 'number') {
    if (!Number.isFinite(value)) return '';
    return String(Number(value.toFixed(6)));
  }
  return value;
}

function record(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function strings(value: unknown): string[] | null {
  return Array.isArray(value) && value.every((entry) => typeof entry === 'string')
    ? (value as string[])
    : null;
}

function numericRow(value: unknown, width: number): (number | null)[] | null {
  if (!Array.isArray(value)) return null;
  const row = value
    .slice(0, width)
    .map((entry) => (typeof entry === 'number' && Number.isFinite(entry) ? entry : null));
  while (row.length < width) row.push(null);
  return row;
}

/**
 * Read the matrix shapes used by the analysis engines. The axes may be called
 * rows/columns, row_keys/column_keys or bus_keys/branch_keys, and the values
 * data, values or matrix. Rows of objects with a key are accepted as well.
 */
export function readMatrix(value: unknown): MatrixTable | null {
  const root = record(value);
  if (root === null) return null;
  const rowKeys =
    strings(root['row_keys']) ??
    strings(root['rows']) ??
    strings(root['bus_keys']) ??
    strings(root['branch_keys']);
  const columnKeys =
    strings(root['column_keys']) ??
    strings(root['columns']) ??
    strings(root['col_keys']) ??
    strings(root['branch_keys']) ??
    strings(root['bus_keys']);
  const rawValues = root['data'] ?? root['values'] ?? root['matrix'];
  if (
    rowKeys === null ||
    columnKeys === null ||
    !Array.isArray(rawValues) ||
    rowKeys.length === 0 ||
    columnKeys.length === 0
  ) {
    return null;
  }
  const values: (number | null)[][] = [];
  for (let index = 0; index < rowKeys.length; index += 1) {
    const row = numericRow(rawValues[index], columnKeys.length);
    if (row === null) return null;
    values.push(row);
  }
  const kind = typeof root['kind'] === 'string' ? root['kind'] : 'Matrix';
  return { kind, rowKeys, columnKeys, values };
}

/** The rows of a matrix whose key, or the name it is called by, has every word typed. */
export function matrixRowsWith(
  matrix: MatrixTable,
  typed: string,
  called: (key: string) => string,
): MatrixTable {
  const words = typed.trim().toLowerCase().split(/\s+/);
  const kept = matrix.rowKeys.flatMap((key, index) => {
    const text = `${key} ${called(key)}`.toLowerCase();
    return words.every((word) => text.includes(word)) ? [index] : [];
  });
  return {
    ...matrix,
    rowKeys: kept.map((index) => matrix.rowKeys[index]!),
    values: kept.map((index) => matrix.values[index]!),
  };
}

/** One visible window of a matrix, with the first column holding the row key. */
export function matrixWindow(
  matrix: MatrixTable,
  rowStart: number,
  columnStart: number,
): { columns: string[]; rows: TableRow[]; rowEnd: number; columnEnd: number } {
  const safeRow = Math.max(0, Math.min(rowStart, Math.max(0, matrix.rowKeys.length - 1)));
  const safeColumn = Math.max(0, Math.min(columnStart, Math.max(0, matrix.columnKeys.length - 1)));
  const rowEnd = Math.min(matrix.rowKeys.length, safeRow + MATRIX_ROW_WINDOW);
  const columnEnd = Math.min(matrix.columnKeys.length, safeColumn + MATRIX_COLUMN_WINDOW);
  const keys = [...matrix.columnKeys.slice(safeColumn, columnEnd)];
  const rows = matrix.rowKeys.slice(safeRow, rowEnd).map((key, offset) => {
    const row: TableRow = { id: key, row: key };
    keys.forEach((column, columnOffset) => {
      row[column] = matrix.values[safeRow + offset]?.[safeColumn + columnOffset] ?? null;
    });
    return row;
  });
  return { columns: keys, rows, rowEnd, columnEnd };
}

export type TdsQuantity = 'voltage' | 'angle' | 'rotor_speed' | 'rotor_angle';

export const TDS_QUANTITIES: readonly { value: TdsQuantity; label: string; unit: string }[] = [
  { value: 'voltage', label: quantityLabel('voltage'), unit: 'pu' },
  { value: 'angle', label: quantityLabel('angle'), unit: 'degrees' },
  { value: 'rotor_speed', label: quantityLabel('rotor_speed'), unit: 'pu' },
  { value: 'rotor_angle', label: quantityLabel('rotor_angle'), unit: 'degrees' },
];

export function quantityUnit(quantity: TdsQuantity): string {
  return TDS_QUANTITIES.find((entry) => entry.value === quantity)?.unit ?? '';
}

export function seriesElements(
  documents: readonly AnalysisDocument[],
  quantity: TdsQuantity,
): string[] {
  const elements = new Set<string>();
  for (const document of documents) {
    for (const series of document.series ?? []) {
      if (series.quantity === quantity) elements.add(series.of);
    }
  }
  return [...elements].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
}

export function shownValue(quantity: TdsQuantity, value: number | null): number | null {
  if (value === null) return null;
  return quantity === 'angle' || quantity === 'rotor_angle' ? degrees(value) : value;
}

export interface SinglePlot {
  data: uPlot.AlignedData;
  labels: string[];
  unit: string;
}

/** Build one engine's aligned plot columns for the picked elements. */
export function buildTdsPlot(
  document: AnalysisDocument,
  quantity: TdsQuantity,
  elements: readonly string[],
): SinglePlot {
  const wanted = new Set(elements);
  const selected = (document.series ?? []).filter(
    (series) => series.quantity === quantity && wanted.has(series.of),
  );
  const times = selected[0]?.t ?? [];
  const x = Float64Array.from(times);
  const columns = elements.map((element) => {
    const series = selected.find((entry) => entry.of === element);
    const values = new Float64Array(times.length);
    values.fill(NaN);
    if (series !== undefined) {
      for (let index = 0; index < Math.min(times.length, series.y.length); index += 1) {
        const value = shownValue(quantity, series.y[index] ?? null);
        values[index] = value === null ? NaN : value;
      }
    }
    return values;
  });
  return {
    data: [x, ...columns],
    labels: [...elements],
    unit: quantityUnit(quantity),
  };
}

export interface ResultColumn {
  key: string;
  label: string;
  numeric: boolean;
  minWidth: number;
  /** Whether it holds the keys of elements, which have names of their own. */
  element?: true;
}

export interface ResultTable {
  id: string;
  label: string;
  columns: ResultColumn[];
  rows: TableRow[];
}

const KEY: ResultColumn = {
  key: 'key',
  label: 'Key',
  numeric: false,
  minWidth: 120,
  element: true,
};

const number = (key: string, label: string, minWidth = 88): ResultColumn => ({
  key,
  label,
  numeric: true,
  minWidth,
});

/** Which limit a unit or a branch stands at, as the server says it. */
const AT_LIMIT: ResultColumn = {
  key: 'at_limit',
  label: 'At a limit',
  numeric: false,
  minWidth: 120,
};

const POWER = [KEY, number('p_mw', 'P (MW)'), number('q_mvar', 'Q (MVAr)')];
const VOLTAGE = [KEY, number('v_pu', 'Voltage (pu)'), number('angle_deg', 'Angle (degrees)', 112)];

const keyed = <T extends { key: string }>(rows: readonly T[] | null | undefined) =>
  (rows ?? []).map((row) => ({ ...row, id: row.key }));

const atBuses = <T extends { key: string; angle_rad?: number | null }>(
  rows: readonly T[] | null | undefined,
) => keyed(rows).map((row) => ({ ...row, angle_deg: degrees(row.angle_rad) }));

/** A row at no limit says so, as the tables of the other optimisations do. */
const saidOfLimits = <T extends { key: string; at_limit?: string | null }>(
  rows: readonly T[] | null | undefined,
) => keyed(rows).map((row) => ({ ...row, at_limit: row.at_limit ?? 'No' }));

/**
 * The tables of a built-in analysis, or null when the document has none for it. A matrix
 * and a time-domain run have none: `readMatrix` and `buildTdsPlot` read those.
 */
export function resultTables(
  routine: AnalysisRoutine,
  document: AnalysisDocument,
): ResultTable[] | null {
  const { pflow, eig, opf, short_circuit } = document.tables ?? {};
  if ((routine === 'pflow' || routine === 'dcpf') && pflow != null) {
    return [
      { id: 'buses', label: 'Buses', rows: atBuses(pflow.buses), columns: VOLTAGE },
      {
        id: 'branches',
        label: 'Branches',
        rows: keyed(pflow.branches),
        columns: [
          KEY,
          number('p_from_mw', 'P from (MW)'),
          number('q_from_mvar', 'Q from (MVAr)'),
          number('p_to_mw', 'P to (MW)'),
          number('q_to_mvar', 'Q to (MVAr)'),
        ],
      },
      { id: 'generators', label: 'Generators', rows: keyed(pflow.generators), columns: POWER },
      { id: 'loads', label: 'Loads', rows: keyed(pflow.loads), columns: POWER },
    ];
  }
  if (routine === 'eig' && eig != null) {
    return [
      {
        id: 'modes',
        label: 'Modes',
        // The modes to look at come first: the growing ones, then the least damped.
        rows: (eig.eigenvalues ?? [])
          .map((mode, index) => ({
            id: String(index),
            key: String(index),
            re: mode.re,
            im: mode.im,
            frequency_hz: mode.frequency_hz,
            damping_pct: mode.damping_ratio * 100,
            stability: mode.re > 0 ? 'Positive real part' : '',
          }))
          .sort((a, b) => a.damping_pct - b.damping_pct || b.re - a.re),
        columns: [
          { key: 'key', label: 'Mode', numeric: false, minWidth: 64 },
          number('re', 'Real (1/s)'),
          number('im', 'Imaginary (1/s)'),
          number('frequency_hz', 'Frequency (Hz)', 112),
          number('damping_pct', 'Damping (%)'),
          { key: 'stability', label: 'Stability', numeric: false, minWidth: 136 },
        ],
      },
    ];
  }
  if (routine === 'opf' && opf != null) {
    return [
      {
        id: 'generators',
        label: 'Generators',
        rows: saidOfLimits(opf.generators),
        columns: [...POWER, AT_LIMIT],
      },
      {
        id: 'buses',
        label: 'Buses',
        rows: atBuses(opf.buses),
        columns: [...VOLTAGE, number('price_usd_mwh', 'Price (USD/MWh)', 128)],
      },
      {
        id: 'branches',
        label: 'Branches',
        rows: saidOfLimits(opf.branches),
        columns: [
          KEY,
          number('p_from_mw', 'P from (MW)'),
          number('loading_pct', 'Loading (%)'),
          AT_LIMIT,
        ],
      },
    ];
  }
  if (routine === 'short_circuit' && short_circuit != null) {
    return [
      {
        id: 'buses',
        label: 'Short-circuit current and power by bus',
        rows: keyed(short_circuit.buses),
        columns: [KEY, number('ik_ka', 'Current (kA)'), number('sk_mva', 'Power (MVA)')],
      },
    ];
  }
  return null;
}

/** Whether a mode grows, and which one is the least damped. */
function modesInWords(modes: { re: number; im: number; damping_ratio: number }[]): string[] {
  if (modes.length === 0) return [];
  const growing = modes.filter((mode) => mode.re > 0).length;
  const lines = [
    growing === 0
      ? `None of the ${modes.length} modes has a positive real part.`
      : `${growing} of the ${modes.length} modes ${growing === 1 ? 'has' : 'have'} a positive real part: the system is unstable at this operating point.`,
  ];
  const [least] = modes
    .filter((mode) => mode.im !== 0)
    .sort((a, b) => a.damping_ratio - b.damping_ratio);
  if (least !== undefined) {
    const hertz = Math.abs(least.im) / (2 * Math.PI);
    lines.push(
      `Least damped oscillation: ${hertz.toFixed(3)} Hz with a damping of ${(least.damping_ratio * 100).toFixed(1)} %.`,
    );
  }
  return lines;
}

/** What a built-in analysis says of itself beside its tables. */
export function resultLines(document: AnalysisDocument): string[] {
  const { eig, opf, short_circuit } = document.tables ?? {};
  if (eig != null) return modesInWords(eig.eigenvalues ?? []);
  if (opf != null) {
    const cost = opf.objective_usd_h;
    return [
      `Status: ${opf.status}. Objective: ${cost == null ? 'not reported' : `${cellText(cost)} USD/h`}.`,
    ];
  }
  return short_circuit == null
    ? []
    : [`Method: ${short_circuit.method}.`, `Prefault: ${short_circuit.prefault}.`];
}
