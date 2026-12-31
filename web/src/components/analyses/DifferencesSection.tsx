/** Inline differences from the first engine that ran, open where there are any. */
import type { DocumentComparison, AnalysisOutcome, AnalysisRoutine } from '@/api/analysisTypes';
import type { TableRowDifferenceOut } from '@/api/queries/compare';
import { DataGrid, type ColumnConfig } from '@/components/data-grid/DataGrid';
import { Button } from '@/components/ui/button';
import { coveredShort } from '@/lib/covered';
import type { KeyedElement } from '@/lib/elementKeys';
import { engineLabel } from '@/lib/engines';
import { withNames } from '@/lib/keyNames';
import { quantityLabel, unitText } from '@/lib/quantityLabels';
import { useElementsByKey } from '@/lib/useElementsByKey';
import { useKept } from '@/lib/useKept';
import {
  differenceSentences,
  isSettled,
  notComparedLines,
  outsideRows,
  valueRows,
} from './differences';
import { elementColumn, widthOf } from './elementColumn';
import { cellText } from './tables';
import { ResultsTds } from './ResultsTds';

const tableColumns = (
  base: string,
  other: string,
  rows: readonly TableRowDifferenceOut[],
  elements: ReadonlyMap<string, KeyedElement>,
): ColumnConfig<TableRowDifferenceOut>[] => [
  {
    key: 'quantity',
    label: 'Quantity',
    minWidth: widthOf(rows.map((row) => quantityLabel(row.quantity))),
    accessor: (row) => quantityLabel(row.quantity),
  },
  elementColumn({ key: 'key', label: 'Element' }, rows, (row) => row.key, elements),
  { key: 'unit', label: 'Unit', minWidth: 64, accessor: (row) => unitText(row.unit) },
  {
    key: 'base',
    label: base,
    minWidth: 96,
    numeric: true,
    accessor: (row) => row.reference,
    format: cellText,
  },
  {
    key: 'other',
    label: other,
    minWidth: 96,
    numeric: true,
    accessor: (row) => row.value,
    format: cellText,
  },
  {
    key: 'diff',
    label: 'Difference',
    minWidth: 96,
    numeric: true,
    accessor: (row) => row.diff,
    format: cellText,
  },
  {
    key: 'tolerance',
    label: 'Tolerance',
    minWidth: 88,
    numeric: true,
    accessor: (row) => row.tolerance,
    format: cellText,
  },
];

const counted = (count: number, noun: string) => `${count} ${noun}${count === 1 ? '' : 's'}`;

function ComparisonPart({
  comparison,
  base,
  routine,
}: {
  comparison: DocumentComparison;
  base: string;
  routine: AnalysisRoutine;
}) {
  const [showAll, setShowAll] = useKept(`differences:${comparison.engine}:all`, false);
  const elements = useElementsByKey();
  const outside = outsideRows(comparison);
  const part = coveredShort(comparison.covered);
  const withinPart = (label: string) => (part === null ? label : `${label}, ${part}`);
  const other = engineLabel(comparison.engine);
  const outsideCount = outside.table.length + outside.series.length + outside.modes.length;
  // With none outside its tolerance there is nothing to single out.
  const all = showAll || outsideCount === 0;
  const tableRows = all ? valueRows(comparison) : outside.table;
  const seriesRows = all ? comparison.series : outside.series;
  const modeRows = all ? comparison.eigenvalues : outside.modes;
  const allCount =
    valueRows(comparison).length + comparison.series.length + comparison.eigenvalues.length;
  const modelNotes = comparison.model_notes ?? [];
  // What a reader needs before the numbers: two methods, or two dispatches of one cost.
  const tableNotes = [
    ...(comparison.opf?.notes ?? []),
    ...(comparison.short_circuit?.notes ?? []),
    ...(comparison.matrix?.notes ?? []),
  ];
  const unmatched: string[] = [];
  const sides = [
    comparison.power_flow?.unmatched,
    comparison.opf?.unmatched,
    comparison.short_circuit?.unmatched,
    comparison.matrix?.unmatched_rows,
    comparison.matrix?.unmatched_cols,
  ];
  const onlyBase = new Set(sides.flatMap((side) => side?.missing_in_comparison ?? [])).size;
  const onlyOther = new Set(sides.flatMap((side) => side?.missing_in_reference ?? [])).size;
  if (onlyBase > 0) unmatched.push(`Only ${base} has ${counted(onlyBase, 'element')}.`);
  if (onlyOther > 0) unmatched.push(`Only ${other} has ${counted(onlyOther, 'element')}.`);
  if (comparison.unmatched_series_reference.length > 0) {
    unmatched.push(`Only ${base} has ${comparison.unmatched_series_reference.length} series.`);
  }
  if (comparison.unmatched_series_comparison.length > 0) {
    unmatched.push(`Only ${other} has ${comparison.unmatched_series_comparison.length} series.`);
  }
  if (comparison.unmatched_eigenvalues_reference.length > 0) {
    unmatched.push(
      `Only ${base} has ${counted(comparison.unmatched_eigenvalues_reference.length, 'mode')}.`,
    );
  }
  if (comparison.unmatched_eigenvalues_comparison.length > 0) {
    unmatched.push(
      `Only ${other} has ${counted(comparison.unmatched_eigenvalues_comparison.length, 'mode')}.`,
    );
  }
  return (
    <section
      data-testid={`analysis-difference-${comparison.engine}`}
      className="flex flex-col gap-2"
    >
      <h3 className="text-foreground text-xs font-semibold">
        {other} compared with {base}
      </h3>
      {modelNotes.length > 0 ? (
        <div
          data-testid={`analysis-difference-models-${comparison.engine}`}
          className="text-foreground text-xs"
        >
          <p>What the two do not model alike, which shows in the differences:</p>
          <ul className="list-disc pl-5">
            {modelNotes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {tableNotes.map((note) => (
        <p key={note} className="text-foreground text-xs">
          {withNames(note, elements)}
        </p>
      ))}
      {tableRows.length > 0 ? (
        <DataGrid
          columns={tableColumns(base, other, tableRows, elements)}
          rows={tableRows}
          rowIdAccessor={(row) => `${row.quantity}|${row.key}`}
          emptyState="No table differences."
          testId={`analysis-difference-table-${comparison.engine}`}
          ariaLabel={`${other} table differences compared with ${base}`}
          filterable
          copyable
          className="max-h-72"
        />
      ) : null}
      {seriesRows.length > 0 ? (
        <DataGrid
          columns={[
            {
              key: 'quantity',
              label: 'Quantity',
              minWidth: 104,
              wrap: true,
              accessor: (row) => quantityLabel(row.quantity),
            },
            elementColumn({ key: 'key', label: 'Element' }, seriesRows, (row) => row.key, elements),
            { key: 'unit', label: 'Unit', minWidth: 64, accessor: (row) => unitText(row.unit) },
            {
              key: 'max',
              label: withinPart('Largest difference'),
              minWidth: part === null ? 120 : 200,
              numeric: true,
              accessor: (row) => row.max_diff,
              format: cellText,
            },
            {
              key: 'maxAt',
              label: 'Largest at (s)',
              minWidth: 104,
              numeric: true,
              accessor: (row) => row.max_diff_t,
              format: cellText,
            },
            {
              key: 'rms',
              label: withinPart('RMS difference'),
              minWidth: part === null ? 112 : 176,
              numeric: true,
              accessor: (row) => row.rms_diff,
              format: cellText,
            },
            {
              key: 'tolerance',
              label: 'Tolerance',
              minWidth: 88,
              numeric: true,
              accessor: (row) => row.tolerance,
              format: cellText,
            },
          ]}
          rows={seriesRows}
          rowIdAccessor={(row) => `${row.quantity}|${row.key}`}
          emptyState="No series differences."
          testId={`analysis-difference-series-${comparison.engine}`}
          ariaLabel={`${other} series differences compared with ${base}`}
          filterable
          copyable
          className="max-h-72"
        />
      ) : null}
      {modeRows.length > 0 ? (
        <DataGrid
          columns={[
            {
              key: 'baseMode',
              label: `${base} mode`,
              minWidth: 88,
              numeric: true,
              accessor: (row) => row.index_ref,
              format: String,
            },
            {
              key: 'otherMode',
              label: `${other} mode`,
              minWidth: 88,
              numeric: true,
              accessor: (row) => row.index_new,
              format: String,
            },
            {
              key: 'baseFrequency',
              label: `${base} frequency (Hz)`,
              minWidth: 128,
              numeric: true,
              accessor: (row) => row.frequency_hz_ref,
              format: cellText,
            },
            {
              key: 'otherFrequency',
              label: `${other} frequency (Hz)`,
              minWidth: 128,
              numeric: true,
              accessor: (row) => row.frequency_hz_new,
              format: cellText,
            },
            {
              key: 'baseDamping',
              label: `${base} damping (%)`,
              minWidth: 120,
              numeric: true,
              accessor: (row) => row.damping_ratio_ref * 100,
              format: cellText,
            },
            {
              key: 'otherDamping',
              label: `${other} damping (%)`,
              minWidth: 120,
              numeric: true,
              accessor: (row) => row.damping_ratio_new * 100,
              format: cellText,
            },
            {
              key: 'distance',
              label: 'Difference (1/s)',
              minWidth: 104,
              numeric: true,
              accessor: (row) => row.distance,
              format: cellText,
            },
          ]}
          rows={modeRows}
          rowIdAccessor={(row) => `${row.index_ref}|${row.index_new}`}
          emptyState="No mode differences."
          testId={`analysis-difference-modes-${comparison.engine}`}
          ariaLabel={`${other} mode pairs compared with ${base}`}
          filterable
          copyable
          className="max-h-72"
        />
      ) : null}
      {unmatched.map((line) => (
        <p key={line} className="text-muted-foreground text-xs">
          {line}
        </p>
      ))}
      {notComparedLines(comparison).map((line) => (
        <p key={line} className="text-muted-foreground text-xs">
          {withNames(line, elements)}
        </p>
      ))}
      {comparison.errors.map((error) => (
        <p key={error} className="text-muted-foreground text-xs">
          {error}
        </p>
      ))}
      {outsideCount > 0 && allCount > outsideCount ? (
        <div>
          <Button type="button" variant="ghost" size="sm" onClick={() => setShowAll(!showAll)}>
            {showAll ? 'Show only outside the tolerances' : 'Show all'}
          </Button>
        </div>
      ) : null}
      {routine === 'tds' ? (
        <p className="text-muted-foreground text-xs">
          The plot below draws each element in one colour and each engine in its own line style. The
          legend names both.
        </p>
      ) : null}
    </section>
  );
}

export function DifferencesSection({
  routine,
  outcomes,
  comparisons,
}: {
  routine: AnalysisRoutine;
  outcomes: readonly AnalysisOutcome[];
  comparisons: readonly DocumentComparison[];
}) {
  const elements = useElementsByKey();
  const ran = outcomes.filter((outcome) => outcome.ran && outcome.document !== null);
  const base = ran[0];
  if (ran.length <= 1 || base === undefined || comparisons.length === 0) return null;
  const baseLabel = engineLabel(base.engine);
  const sentences = differenceSentences(comparisons, base.engine).map((sentence) =>
    withNames(sentence, elements),
  );
  // Engines that agree are told in one line, with the numbers a click away. The curves
  // of a time-domain run are the comparison itself, and stay in view.
  const settled = routine !== 'tds' && comparisons.every(isSettled);
  return (
    <details
      open={!settled}
      data-testid="analysis-differences"
      className="border-border rounded border p-2"
    >
      <summary className="text-foreground cursor-pointer text-sm font-semibold focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none">
        Differences
        {settled ? (
          <span className="ml-2 text-xs font-normal" data-testid="analysis-difference-sentence">
            {sentences.join(' ')}
          </span>
        ) : null}
      </summary>
      <div className="mt-2 flex flex-col gap-3">
        {settled
          ? null
          : sentences.map((sentence) => (
              <p
                key={sentence}
                className="text-foreground text-xs"
                data-testid="analysis-difference-sentence"
              >
                {sentence}
              </p>
            ))}
        {comparisons.map((comparison) => (
          <ComparisonPart
            key={comparison.engine}
            comparison={comparison}
            base={baseLabel}
            routine={routine}
          />
        ))}
        {routine === 'tds' ? (
          <ResultsTds outcomes={ran} comparison testId="analysis-difference-tds" />
        ) : null}
      </div>
    </details>
  );
}
