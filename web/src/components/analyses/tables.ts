/**
 * Pure readers and row builders for the analysis result tables and plots.
 * Missing values stay missing: table cells are empty and plot gaps are NaN.
 */
import type uPlot from 'uplot';
import type { AnalysisDocument } from '@/api/analysisTypes';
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
