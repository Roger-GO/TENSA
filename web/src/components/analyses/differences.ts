/** Pure sentence, row and multi-engine plot builders for analysis differences. */
import type uPlot from 'uplot';
import type { AnalysisComparison, AnalysisDocument } from '@/api/analysisTypes';
import type {
  EigenvaluePairOut,
  SeriesDifferenceOut,
  TableRowDifferenceOut,
} from '@/api/queries/compare';
import { engineLabel } from '@/lib/engines';
import { quantityUnit, shownValue, type TdsQuantity } from './tables';

export interface DifferenceRows {
  table: TableRowDifferenceOut[];
  series: SeriesDifferenceOut[];
  modes: EigenvaluePairOut[];
}

export function outsideRows(comparison: AnalysisComparison): DifferenceRows {
  return {
    table: (comparison.power_flow?.rows ?? []).filter((row) => row.within_tolerance === false),
    series: comparison.series.filter((row) => row.within_tolerance === false),
    modes: comparison.eigenvalues.filter((row) => !row.within_tolerance),
  };
}

function compact(value: number): string {
  if (value === 0) return '0';
  const magnitude = Math.abs(value);
  if (magnitude >= 1000 || magnitude < 0.001) return value.toExponential(2);
  return String(Number(value.toPrecision(3)));
}

function names(labels: readonly string[]): string {
  const ordered = [...labels].sort((a, b) => a.localeCompare(b));
  if (ordered.length <= 1) return ordered[0] ?? '';
  return `${ordered.slice(0, -1).join(', ')} and ${ordered[ordered.length - 1] ?? ''}`;
}

function tableSentence(comparison: AnalysisComparison, base: string): string {
  const label = engineLabel(comparison.engine);
  const rows = comparison.power_flow?.rows ?? [];
  const outside = rows.filter((row) => row.within_tolerance === false);
  const total = new Set(rows.map((row) => row.key)).size;
  const count = new Set(outside.map((row) => row.key)).size;
  const largest = [...outside].sort((a, b) => Math.abs(b.diff) - Math.abs(a.diff))[0];
  const noun = total === 1 ? 'element' : 'elements';
  let sentence = `${label} differs from ${base} at ${count} of ${total} ${noun}.`;
  if (largest !== undefined) {
    sentence += ` The largest is ${compact(Math.abs(largest.diff))} ${largest.unit} at ${largest.key}.`;
  }
  return sentence;
}

function seriesSentence(comparison: AnalysisComparison, base: string): string {
  const label = engineLabel(comparison.engine);
  const outside = comparison.series.filter((row) => row.within_tolerance === false);
  const largest = [...outside].sort((a, b) => b.max_diff - a.max_diff)[0];
  let sentence = `${label} differs from ${base} in ${outside.length} of ${comparison.series.length} series.`;
  if (largest !== undefined) {
    sentence += ` The largest is ${compact(largest.max_diff)} ${largest.unit} at ${largest.key}.`;
  }
  return sentence;
}

function modeSentence(comparison: AnalysisComparison, base: string): string {
  const outside = comparison.eigenvalues.filter((row) => !row.within_tolerance);
  return `${engineLabel(comparison.engine)} differs from ${base} in ${outside.length} of ${comparison.eigenvalues.length} mode pairs.`;
}

/** One short verdict per other engine, or one shared verdict when all agree. */
export function differenceSentences(
  comparisons: readonly AnalysisComparison[],
  baseEngine: string,
): string[] {
  const base = engineLabel(baseEngine);
  const differing = comparisons.filter(
    (comparison) =>
      comparison.power_flow?.rows.some((row) => row.within_tolerance === false) === true ||
      comparison.series.some((row) => row.within_tolerance === false) ||
      comparison.eigenvalues.some((row) => !row.within_tolerance),
  );
  if (differing.length === 0) {
    return [
      `${names(comparisons.map((comparison) => engineLabel(comparison.engine)))} agree with ${base} within the tolerances.`,
    ];
  }
  return differing.map((comparison) => {
    if ((comparison.power_flow?.rows.length ?? 0) > 0) return tableSentence(comparison, base);
    if (comparison.series.length > 0) return seriesSentence(comparison, base);
    return modeSentence(comparison, base);
  });
}

export interface ComparisonSeries {
  engine: string;
  element: string;
  t: readonly number[];
  y: readonly (number | null)[];
}

export interface ComparisonPlot {
  data: uPlot.AlignedData;
  series: { engine: string; element: string; label: string; elementIndex: number }[];
  unit: string;
}

/**
 * Align series with independent time axes on one sorted union axis. Each line
 * has NaN away from its own samples, so uPlot does not invent values there.
 */
export function buildComparisonPlot(
  documents: readonly { engine: string; document: AnalysisDocument }[],
  quantity: TdsQuantity,
  elements: readonly string[],
): ComparisonPlot {
  const picked: ComparisonSeries[] = [];
  for (const entry of documents) {
    for (const element of elements) {
      const series = (entry.document.series ?? []).find(
        (candidate) => candidate.quantity === quantity && candidate.of === element,
      );
      if (series !== undefined) {
        picked.push({ engine: entry.engine, element, t: series.t, y: series.y });
      }
    }
  }
  const times = [...new Set(picked.flatMap((series) => [...series.t]))].sort((a, b) => a - b);
  const x = Float64Array.from(times);
  const columns: Float64Array[] = [];
  const descriptions: ComparisonPlot['series'] = [];
  for (const series of picked) {
    const at = new Map<number, number | null>();
    for (let index = 0; index < series.t.length; index += 1) {
      const time = series.t[index];
      if (time !== undefined) at.set(time, series.y[index] ?? null);
    }
    const column = new Float64Array(times.length);
    for (let index = 0; index < times.length; index += 1) {
      const value = shownValue(quantity, at.get(times[index] ?? 0) ?? null);
      column[index] = value === null ? NaN : value;
    }
    columns.push(column);
    descriptions.push({
      engine: series.engine,
      element: series.element,
      label: `${engineLabel(series.engine)}: ${series.element}`,
      elementIndex: Math.max(0, elements.indexOf(series.element)),
    });
  }
  return { data: [x, ...columns], series: descriptions, unit: quantityUnit(quantity) };
}
