/** Where the answers of several engines to one study differ, shown above the answers. */
import { useMemo } from 'react';
import type {
  AnalysisReadiness,
  StudyComparison,
  StudyEngineComparison,
} from '@/api/analysisTypes';
import { DataGrid, type ColumnConfig } from '@/components/data-grid/DataGrid';
import { coveredShort } from '@/lib/covered';
import { engineLabel } from '@/lib/engines';
import { withNames } from '@/lib/keyNames';
import { midSentence } from '@/lib/midSentence';
import { unitText } from '@/lib/quantityLabels';
import { useElementsByKey } from '@/lib/useElementsByKey';
import { agree, relativeDifference, sentence } from './differenceText';
import { elementColumn, widthOf } from './elementColumn';
import { StudyPlot } from './StudyPlot';
import { studyShape, valueText } from './study';
import { inFormWords } from './wording';
import type { EngineAnswer } from './studyCurves';

type Quantity = StudyComparison['quantities'][number];
type Disagreement = StudyComparison['disagreements'][number];

/** The table, summary or curves a quantity is of, and its column, in the server's words. */
function quantityName(quantity: string, analysis: AnalysisReadiness | null): string {
  const dot = quantity.indexOf('.');
  const [part, name] = [quantity.slice(0, dot), quantity.slice(dot + 1)];
  if (part === 'summary') {
    return analysis?.summary.find((column) => column.name === name)?.label ?? name;
  }
  if (part === 'curves') {
    return analysis?.curves.find((entry) => entry.name === name)?.label ?? name;
  }
  const table = analysis?.tables.find((entry) => entry.name === part);
  const column = table?.columns.find((entry) => entry.name === name);
  return `${table?.label ?? part}, ${midSentence(column?.label ?? name)}`;
}

function EngineDifference({
  comparison: { engine, study },
  base,
  analysis,
  told,
}: {
  comparison: StudyEngineComparison;
  base: string;
  /** Whether the line above has its sentence already. */
  told: boolean;
  analysis: AnalysisReadiness | null;
}) {
  const other = engineLabel(engine);
  const elements = useElementsByKey();
  const part = coveredShort(study.covered);
  const quantityColumns: ColumnConfig<Quantity>[] = [
    {
      key: 'quantity',
      label: 'Quantity',
      minWidth: 180,
      wrap: true,
      accessor: (row) => quantityName(row.quantity, analysis),
    },
    {
      key: 'largest',
      label: part === null ? 'Largest difference' : `Largest difference, ${part}`,
      minWidth: part === null ? 128 : 208,
      numeric: true,
      accessor: (row) => row.largest,
      format: valueText,
    },
    {
      key: 'relative',
      label: 'Of the largest value (%)',
      title: 'The largest difference as a part of the largest value of the quantity.',
      minWidth: 128,
      numeric: true,
      accessor: (row) => relativeDifference(row) * 100,
      format: (value) => (typeof value === 'number' ? String(Number(value.toPrecision(2))) : ''),
    },
    {
      key: 'rms',
      label: 'RMS difference',
      minWidth: 112,
      numeric: true,
      accessor: (row) => row.rms,
      format: valueText,
    },
    {
      key: 'unit',
      label: 'Unit',
      minWidth: 64,
      accessor: (row) => unitText(row.unit),
    },
    elementColumn({ key: 'at', label: 'Largest at' }, study.quantities, (row) => row.at, elements),
    {
      key: 'compared',
      label: 'Values compared',
      minWidth: 112,
      numeric: true,
      accessor: (row) => row.compared,
      format: valueText,
    },
  ];
  const text = (value: Disagreement['other']) => (value === null ? 'none' : valueText(value));
  const disagreementColumns: ColumnConfig<Disagreement>[] = [
    {
      key: 'quantity',
      label: 'Quantity',
      // This list can be long, where rows are of one height: the name gets the room it needs.
      minWidth: widthOf(study.disagreements.map((row) => quantityName(row.quantity, analysis))),
      accessor: (row) => quantityName(row.quantity, analysis),
    },
    elementColumn({ key: 'at', label: 'At' }, study.disagreements, (row) => row.at, elements),
    { key: 'base', label: base, minWidth: 112, accessor: (row) => text(row.reference) },
    { key: 'other', label: other, minWidth: 112, accessor: (row) => text(row.other) },
  ];
  return (
    <section
      aria-label={`${other} compared with ${base}`}
      data-testid={`study-difference-${engine}`}
      className="flex flex-col gap-2"
    >
      {told ? null : (
        <p className="text-foreground text-xs" data-testid="study-difference-sentence">
          {sentence(study, other, base)}
        </p>
      )}
      {(study.notes ?? []).map((note) => (
        <p key={note} className="text-foreground text-xs">
          {withNames(note, elements)}
        </p>
      ))}
      {study.quantities.length > 0 ? (
        <DataGrid
          columns={quantityColumns}
          rows={study.quantities}
          rowIdAccessor={(row) => row.quantity}
          emptyState="No differences."
          testId={`study-difference-quantities-${engine}`}
          ariaLabel={`${other} differences compared with ${base}`}
          filterable
          copyable
          exportPanel={`${study.routine}-differences-${engine}`}
          className="max-h-72"
        />
      ) : null}
      {study.disagreements.length > 0 ? (
        <DataGrid
          columns={disagreementColumns}
          rows={study.disagreements}
          rowIdAccessor={(row) => `${row.quantity}|${row.at}`}
          emptyState="Nothing answered differently."
          testId={`study-difference-disagreements-${engine}`}
          ariaLabel={`What ${other} and ${base} answer differently`}
          filterable
          copyable
          exportPanel={`${study.routine}-differences-${engine}`}
          className="max-h-72"
        />
      ) : null}
      {(
        [
          [base, study.only.reference],
          [other, study.only.other],
        ] as const
      ).map(([name, rows]) =>
        rows.length === 0 ? null : (
          <details key={name} className="text-muted-foreground text-xs">
            <summary className="cursor-pointer focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none">
              Only {name} has {rows.length} {rows.length === 1 ? 'row' : 'rows'}
            </summary>
            <ul className="max-h-40 overflow-auto pl-4">
              {rows.map((row) => (
                <li key={row}>{withNames(row, elements)}</li>
              ))}
            </ul>
          </details>
        ),
      )}
    </section>
  );
}

export function StudyDifferences({
  answers,
  comparisons,
  analysis,
}: {
  /** The engines that answered, in the order they were asked. */
  answers: readonly EngineAnswer[];
  comparisons: readonly StudyEngineComparison[];
  analysis: AnalysisReadiness | null;
}) {
  const base = answers[0];
  const curves = useMemo(
    () => (base === undefined ? [] : studyShape(base.answer, analysis).curves),
    [analysis, base],
  );
  if (base === undefined || answers.length < 2) return null;
  const methods = answers.map(({ engine, answer }) => ({ engine, method: answer.method }));
  const oneMethod = new Set(methods.map(({ method }) => method)).size < 2;
  // Engines that agree are told in one line, with the numbers a click away; curves laid
  // over each other stay in view.
  const settled = comparisons.length > 0 && comparisons.every(({ study }) => agree(study));
  return (
    <details
      open={!settled || curves.length > 0}
      data-testid="study-differences"
      className="border-border rounded border p-2"
    >
      <summary className="text-foreground cursor-pointer text-sm font-semibold focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none">
        Differences
        {settled ? (
          <span className="ml-2 text-xs font-normal" data-testid="study-difference-sentence">
            {comparisons
              .map(({ engine, study }) =>
                sentence(study, engineLabel(engine), engineLabel(base.engine)),
              )
              .join(' ')}
          </span>
        ) : null}
      </summary>
      <div className="mt-2 flex flex-col gap-3">
        {comparisons.map((comparison) => (
          <EngineDifference
            key={comparison.engine}
            comparison={comparison}
            base={engineLabel(base.engine)}
            analysis={analysis}
            told={settled}
          />
        ))}
        {oneMethod ? null : (
          <dl
            aria-label="How each engine worked it out"
            data-testid="study-methods"
            className="flex flex-col gap-1 text-xs"
          >
            {methods.map(({ engine, method }) => (
              <div key={engine}>
                <dt className="text-foreground inline font-medium">{engineLabel(engine)}: </dt>
                <dd className="text-muted-foreground inline">
                  {method === '' ? 'no method given' : inFormWords(method, analysis)}
                </dd>
              </div>
            ))}
          </dl>
        )}
        {curves.map((entry) => (
          <StudyPlot
            key={entry.name}
            curves={entry}
            answers={answers}
            testId={`study-difference-curves-${entry.name}`}
          />
        ))}
      </div>
    </details>
  );
}
