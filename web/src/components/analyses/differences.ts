/** Pure sentence, row and multi-engine plot builders for analysis differences. */
import type uPlot from 'uplot';
import type { DocumentComparison, AnalysisDocument } from '@/api/analysisTypes';
import type {
  EigenvaluePairOut,
  SeriesDifferenceOut,
  TableRowDifferenceOut,
} from '@/api/queries/compare';
import { coveredLead } from '@/lib/covered';
import { engineLabel } from '@/lib/engines';
import { quantityInText, quantityLabel } from '@/lib/quantityLabels';
import { quantityUnit, shownValue, type TdsQuantity } from './tables';

export interface DifferenceRows {
  table: TableRowDifferenceOut[];
  series: SeriesDifferenceOut[];
  modes: EigenvaluePairOut[];
}

/**
 * Every compared value that is not a series or a mode, of whichever analysis: a power
 * flow, an optimal power flow with its cost, a short circuit, the entries of a matrix.
 */
export function valueRows(comparison: DocumentComparison): TableRowDifferenceOut[] {
  const { power_flow, opf, short_circuit, matrix } = comparison;
  const objective = opf?.objective;
  return [
    ...(power_flow?.rows ?? []),
    ...(objective != null
      ? [
          {
            ...objective,
            quantity: 'cost',
            key: 'the whole system',
            unit: 'USD/h',
            tolerance: null,
          },
        ]
      : []),
    ...(opf?.rows ?? []),
    ...(short_circuit?.rows ?? []),
    ...(matrix?.differences ?? []).map((row) => ({
      ...row,
      quantity: row.part === '' ? matrix!.kind : `${matrix!.kind}, ${row.part}`,
      key: `${row.row_key}, ${row.col_key}`,
      unit: '',
    })),
  ];
}

/** Elements a line names before it only counts them. */
const NAMED = 3;

/** What could not be compared: one line for a quantity and a reason, not one for an element. */
export function notComparedLines(comparison: DocumentComparison): string[] {
  const groups = new Map<string, { quantity: string; reason: string; keys: string[] }>();
  for (const { quantity, key, reason } of [
    ...(comparison.power_flow?.not_comparable ?? []),
    ...(comparison.opf?.not_comparable ?? []),
    ...comparison.not_comparable,
  ]) {
    const name = `${quantity}|${reason}`;
    const group = groups.get(name) ?? { quantity, reason, keys: [] };
    group.keys.push(key);
    groups.set(name, group);
  }
  return [...groups.values()].map(({ quantity, reason, keys }) => {
    const rest = keys.length - NAMED;
    const elements = keys.slice(0, NAMED).join(', ') + (rest > 0 ? ` and ${rest} more` : '');
    return `${quantityLabel(quantity)} at ${elements} is not compared: ${reason}.`;
  });
}

export function outsideRows(comparison: DocumentComparison): DifferenceRows {
  return {
    table: valueRows(comparison).filter((row) => row.within_tolerance === false),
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

function tableSentence(comparison: DocumentComparison, base: string): string {
  const label = engineLabel(comparison.engine);
  const rows = valueRows(comparison);
  const outside = rows.filter((row) => row.within_tolerance === false);
  // The server lists the largest entries of a matrix and counts them all.
  const matrix = comparison.matrix;
  const total = matrix?.compared_entries ?? new Set(rows.map((row) => row.key)).size;
  const count = matrix?.outside_tolerance ?? new Set(outside.map((row) => row.key)).size;
  const noun = matrix != null ? 'entries' : total === 1 ? 'element' : 'elements';
  const largest = [...outside].sort((a, b) => Math.abs(b.diff) - Math.abs(a.diff))[0];
  let sentence = `${label} differs from ${base} at ${count} of ${total} ${noun}.`;
  if (largest !== undefined) {
    const amount = [compact(Math.abs(largest.diff)), largest.unit].filter(Boolean).join(' ');
    sentence += ` The largest is ${amount} at ${largest.key}.`;
  }
  return sentence;
}

/** How far two series are apart for how far the quantity moves, which orders pu beside rad. */
function apart(row: DocumentComparison['series'][number]): number {
  return row.rms_diff / Math.max(row.swing_ref, row.tolerance ?? 0, Number.EPSILON);
}

function seriesSentence(comparison: DocumentComparison, base: string): string {
  const label = engineLabel(comparison.engine);
  const outside = outsideRows(comparison).series;
  const count = `${outside.length} of ${comparison.series.length} series`;
  const largest = [...outside].sort((a, b) => apart(b) - apart(a))[0];
  if (largest === undefined) return `${label} differs from ${base} in ${count}.`;
  const { max_diff, max_diff_t, rms_diff, swing_ref, tolerance, unit, quantity, key } = largest;
  const where = `the ${quantityInText(quantity)} of ${key}`;
  const amounts = `${compact(rms_diff)} ${unit} RMS apart, ${compact(max_diff)} ${unit} at most, at ${Number(max_diff_t.toFixed(4))} s`;
  // Past half of its own movement a curve does not follow the other in any sense.
  if (swing_ref > (tolerance ?? 0) && rms_diff > swing_ref / 2)
    return `${label} does not follow ${base}. The furthest apart is ${where}, which moves over ${compact(swing_ref)} ${unit} in ${base} and is ${amounts}. ${count} ${outside.length === 1 ? 'goes' : 'go'} past the tolerance.`;
  // Every pair of integrators is past a tight tolerance at some instant, so what is said
  // first is how closely the curves go together.
  const lead =
    swing_ref > (tolerance ?? 0)
      ? `${label} follows ${base} to within ${percent(rms_diff / swing_ref)} RMS of how far a quantity moves. The furthest apart is ${where}, which moves over ${compact(swing_ref)} ${unit} and is ${amounts}.`
      : `${label} differs from ${base}. The furthest apart is ${where}, which hardly moves in ${base} and is ${amounts}.`;
  return `${lead} ${count} ${outside.length === 1 ? 'goes' : 'go'} past the tolerance at some instant.`;
}

/** A part as percent with two figures, `0.35 %`. */
function percent(part: number): string {
  return `${Number((part * 100).toPrecision(2))} %`;
}

const IN_BOTH = ' in what both have, and some of the results are in one of them only';

/** What of a run is not in the figures of its comparison. */
const AT_AN_EVENT =
  'The step in which something is switched is left out: the engines record the jump a step apart.';

/** The units that trip in the runs, whose series are compared until they do. */
function trippedSentences(comparisons: readonly DocumentComparison[]): string[] {
  const gone = new Map(
    comparisons.flatMap((comparison) => Object.entries(comparison.tripped ?? {})),
  );
  return [...gone].map(
    ([key, at]) =>
      `${key} trips at ${Number(at.toPrecision(4))} s, and what it does is compared until then: off the network, each engine gives something else for it.`,
  );
}

function modeSentence(comparison: DocumentComparison, base: string): string {
  const outside = comparison.eigenvalues.filter((row) => !row.within_tolerance);
  return `${engineLabel(comparison.engine)} differs from ${base} in ${outside.length} of ${comparison.eigenvalues.length} mode pairs.`;
}

export type Verdict = 'agrees' | 'differs' | 'no-tolerance' | 'one-converged' | 'nothing-compared';

export function verdictOf(comparison: DocumentComparison): Verdict {
  const { power_flow } = comparison;
  if (power_flow != null && power_flow.converged_reference !== power_flow.converged_comparison)
    return 'one-converged';
  const outside = outsideRows(comparison);
  if (
    outside.table.length + outside.series.length + outside.modes.length > 0 ||
    (comparison.matrix?.outside_tolerance ?? 0) > 0
  )
    return 'differs';
  const judged = [...valueRows(comparison), ...comparison.series, ...comparison.eigenvalues];
  if (judged.some((row) => row.within_tolerance === true)) return 'agrees';
  if (judged.length > 0) return 'no-tolerance';
  return (comparison.matrix?.compared_entries ?? 0) > 0 ? 'agrees' : 'nothing-compared';
}

/** What only one of the two results has: elements, series and modes. */
function inOneOnly(comparison: DocumentComparison): unknown[] {
  const sides = [
    comparison.power_flow?.unmatched,
    comparison.opf?.unmatched,
    comparison.short_circuit?.unmatched,
    comparison.matrix?.unmatched_rows,
    comparison.matrix?.unmatched_cols,
  ];
  return [
    ...sides.flatMap((side) => [
      ...(side?.missing_in_comparison ?? []),
      ...(side?.missing_in_reference ?? []),
    ]),
    ...comparison.unmatched_series_reference,
    ...comparison.unmatched_series_comparison,
    ...comparison.unmatched_eigenvalues_reference,
    ...comparison.unmatched_eigenvalues_comparison,
  ];
}

/**
 * Whether the sentence that the engines agree is all there is to say of a comparison:
 * nothing is in one of them only, was left out, or is modelled in two ways, and both ran to
 * the end.
 */
export function isSettled(comparison: DocumentComparison): boolean {
  return (
    verdictOf(comparison) === 'agrees' &&
    comparison.covered == null &&
    [
      ...inOneOnly(comparison),
      ...comparison.errors,
      ...(comparison.model_notes ?? []),
      ...notComparedLines(comparison),
    ].length === 0
  );
}

function sentenceOf(comparison: DocumentComparison, verdict: Verdict, base: string): string {
  const label = engineLabel(comparison.engine);
  switch (verdict) {
    case 'one-converged':
      return comparison.power_flow?.converged_comparison === true
        ? `${label} converged and ${base} did not.`
        : `${base} converged and ${label} did not.`;
    case 'no-tolerance':
      return `${label} was compared with ${base}, and none of the quantities has a tolerance to judge by.`;
    case 'nothing-compared':
      return `${label} could not be compared with ${base}: the results have no value in common.`;
    default:
      if (outsideRows(comparison).table.length > 0 || comparison.matrix != null)
        return tableSentence(comparison, base);
      if (outsideRows(comparison).series.length > 0) return seriesSentence(comparison, base);
      return modeSentence(comparison, base);
  }
}

/**
 * What came of each comparison: one sentence for all that agree, one for each other. One that
 * covers less than was asked begins with how far it goes.
 */
export function differenceSentences(
  comparisons: readonly DocumentComparison[],
  baseEngine: string,
): string[] {
  const base = engineLabel(baseEngine);
  const judged = comparisons.map((comparison) => ({ comparison, verdict: verdictOf(comparison) }));
  // Two engines can agree in every mode they share and share a third of them.
  const agreement = (partly: boolean, where: string): string[] => {
    const agreeing = judged
      .filter(
        ({ comparison, verdict }) =>
          verdict === 'agrees' &&
          comparison.covered == null &&
          inOneOnly(comparison).length > 0 === partly,
      )
      .map(({ comparison }) => engineLabel(comparison.engine));
    if (agreeing.length === 0) return [];
    return [agrees(agreeing, where)];
  };
  const agrees = (engines: readonly string[], where: string) =>
    `${names(engines)} ${engines.length === 1 ? 'agrees' : 'agree'} with ${base} within the tolerances${where}.`;
  const inPart = ({ comparison, verdict }: (typeof judged)[number]) => {
    const label = engineLabel(comparison.engine);
    const lead = coveredLead(comparison.covered, base, label);
    return `${lead}${verdict === 'agrees' ? agrees([label], inOneOnly(comparison).length > 0 ? IN_BOTH : '') : sentenceOf(comparison, verdict, base)}`;
  };
  return [
    ...judged
      .filter(({ comparison, verdict }) => verdict !== 'agrees' || comparison.covered != null)
      .map(inPart),
    ...agreement(false, ''),
    ...agreement(true, IN_BOTH),
    ...(comparisons.some(
      (comparison) =>
        (comparison.events ?? []).length > 0 && outsideRows(comparison).series.length > 0,
    )
      ? [AT_AN_EVENT]
      : []),
    ...trippedSentences(comparisons),
  ];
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
