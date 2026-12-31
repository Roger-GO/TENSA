/** What a study answered, read by the columns the server says its answer has. */
import type {
  AnalysisReadiness,
  StudyAnswer,
  StudyColumn,
  StudyCurves,
  StudyTable,
  StudyValue,
} from '@/api/analysisTypes';
import { unitSuffix } from './options';

/** Seven figures, so a small value is not shown as nothing. */
export function valueText(value: StudyValue): string {
  if (value === null) return '';
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (typeof value === 'number') {
    return Number.isFinite(value) ? String(Number(value.toPrecision(7))) : '';
  }
  return value;
}

/** A value as it reads under its column: one that is missing says why, where the column can. */
export function studyText(column: StudyColumn, value: StudyValue | undefined): string {
  return valueText(value ?? null) || (column.none ?? '');
}

/** Whether a value is one the reader has to see: load without supply, a limit passed. */
export function isAlarm(column: StudyColumn, value: StudyValue | undefined): boolean {
  return column.alarm === true && (value === false || (typeof value === 'number' && value > 0));
}

function plainColumn(name: string, value: StudyValue | undefined): StudyColumn {
  const words = name.replaceAll('_', ' ');
  return {
    name,
    label: words.charAt(0).toUpperCase() + words.slice(1),
    kind: typeof value === 'number' ? 'number' : typeof value === 'boolean' ? 'flag' : 'text',
    unit: '',
  };
}

export interface StudyShape {
  summary: StudyColumn[];
  tables: StudyTable[];
  curves: StudyCurves[];
}

/**
 * The parts of an answer in the server's order. A part the list of analyses does
 * not name (a run made before the list was read) is shown under its own name.
 */
export function studyShape(answer: StudyAnswer, analysis: AnalysisReadiness | null): StudyShape {
  const summary = Object.entries(answer.summary).map(
    ([name, value]) =>
      analysis?.summary.find((column) => column.name === name) ?? plainColumn(name, value),
  );
  const tables = Object.entries(answer.tables).map(([name, rows]) => {
    const declared = analysis?.tables.find((table) => table.name === name);
    if (declared !== undefined) return declared;
    const columns = Object.entries(rows[0] ?? {}).map(([column, value]) =>
      plainColumn(column, value),
    );
    return { name, label: plainColumn(name, null).label, by: [], columns };
  });
  const curves = Object.keys(answer.curves).map(
    (name) =>
      analysis?.curves.find((entry) => entry.name === name) ?? {
        name,
        label: plainColumn(name, null).label,
        x: '',
        x_unit: '',
        unit: '',
      },
  );
  return { summary, tables, curves };
}

export function columnLabel(column: { label: string; unit: string }): string {
  return `${column.label}${unitSuffix(column.unit)}`;
}
