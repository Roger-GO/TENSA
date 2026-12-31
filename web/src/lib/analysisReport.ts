/**
 * The runs of the Analysis tab, on one engine or several, as the HTML report writes them.
 *
 * Everything is read by the functions the results view reads it by, so an analysis or an
 * engine that is added is in the report as soon as it is on the screen.
 */
import {
  isDocumentComparison,
  type AnalysisOutcome,
  type AnalysisReadiness,
  type AnalysisRoutine,
  type DocumentComparison,
  type StudyAnswer,
} from '@/api/analysisTypes';
import { sentence } from '@/components/analyses/differenceText';
import { differenceSentences, outsideRows } from '@/components/analyses/differences';
import { endedApart, endOf, endText, notesOf, reasonOf } from '@/components/analyses/outcomeText';
import { outOfStepText, withUnitNames } from '@/lib/outOfStep';
import { noSolutionLines, solvedOutcomes } from '@/components/analyses/noSolution';
import { MAX_LINES } from '@/components/analyses/plotStyle';
import { columnLabel, studyShape, studyText } from '@/components/analyses/study';
import { lineNames, type EngineAnswer } from '@/components/analyses/studyCurves';
import {
  cellText,
  MATRIX_COLUMN_WINDOW,
  MATRIX_ROW_WINDOW,
  matrixWindow,
  readMatrix,
  resultLines,
  resultTables,
  seriesElements,
  shownValue,
  TDS_QUANTITIES,
} from '@/components/analyses/tables';
import { inFormWords } from '@/components/analyses/wording';
import { coveredShort } from '@/lib/covered';
import { engineLabel } from '@/lib/engines';
import {
  formatReportTime,
  MAX_CHART_SERIES,
  type ReportAnalysis,
  type ReportBlock,
  type ReportSeries,
} from '@/lib/htmlReport';
import { quantityLabel, unitText } from '@/lib/quantityLabels';
import { useAnalysesStore, type AnalysisRun } from '@/store/analyses';

const text = (value: string): ReportBlock => ({ kind: 'text', text: value });

const numbers = (values: readonly (number | null)[]) => values.map((value) => value ?? NaN);

/** How many elements a chart takes, with a line of each for every engine. */
function room(engines: number): number {
  return Math.max(1, Math.min(MAX_LINES, Math.floor(MAX_CHART_SERIES / engines)));
}

/** `Voltage`, or `Voltage of the first 12 of 140 elements`. */
function chartTitle(label: string, drawn: number, all: number, what: string): string {
  return drawn === all ? label : `${label}, the first ${drawn} of ${all} ${what}`;
}

function seriesCharts(outcomes: readonly AnalysisOutcome[]): ReportBlock[] {
  const documents = outcomes.flatMap(({ engine, document }) =>
    document === null ? [] : [{ engine, document }],
  );
  return TDS_QUANTITIES.flatMap(({ value: quantity, label, unit }): ReportBlock[] => {
    const elements = seriesElements(
      documents.map((entry) => entry.document),
      quantity,
    );
    const drawn = elements.slice(0, room(documents.length));
    const series = drawn.flatMap((element) =>
      documents.flatMap(({ engine, document }): ReportSeries[] => {
        const found = (document.series ?? []).find(
          (entry) => entry.quantity === quantity && entry.of === element,
        );
        if (found === undefined) return [];
        const name = documents.length > 1 ? `${engineLabel(engine)}: ${element}` : element;
        const y = numbers(found.y.map((value) => shownValue(quantity, value)));
        return [{ name, t: found.t, y }];
      }),
    );
    if (series.length === 0) return [];
    const title = chartTitle(label, drawn.length, elements.length, 'elements');
    return [{ kind: 'chart', chart: { title, unit, series } }];
  });
}

function curveCharts(
  answers: readonly EngineAnswer[],
  analysis: AnalysisReadiness | null,
): ReportBlock[] {
  const curves = new Map(
    answers.flatMap(({ answer }) =>
      studyShape(answer, analysis).curves.map((entry) => [entry.name, entry] as const),
    ),
  );
  return [...curves.values()].flatMap((entry): ReportBlock[] => {
    const names = lineNames(answers, entry.name);
    const drawn = names.slice(0, room(answers.length));
    const series = drawn.flatMap((line) =>
      answers.flatMap(({ engine, answer }): ReportSeries[] => {
        const held = answer.curves[entry.name];
        const values = held?.lines[line];
        if (held === undefined || values === undefined) return [];
        const name = answers.length > 1 ? `${engineLabel(engine)}: ${line}` : line;
        return [{ name, t: numbers(held.x), y: numbers(values) }];
      }),
    );
    if (series.length === 0) return [];
    const title = chartTitle(entry.label, drawn.length, names.length, 'lines');
    const xLabel = columnLabel({ label: entry.x, unit: entry.x_unit });
    return [{ kind: 'chart', chart: { title, unit: unitText(entry.unit), series, xLabel } }];
  });
}

function documentDifferences(comparison: DocumentComparison, base: string): ReportBlock[] {
  const other = engineLabel(comparison.engine);
  const outside = outsideRows(comparison);
  const part = coveredShort(comparison.covered);
  const models = comparison.model_notes ?? [];
  const blocks: ReportBlock[] = [];
  if (models.length > 0) {
    blocks.push(
      text(`What ${base} and ${other} do not model alike, which shows in the differences:`),
      { kind: 'list', items: models },
    );
  }
  if (outside.table.length > 0) {
    blocks.push({
      kind: 'table',
      label: `${other} compared with ${base}: values outside the tolerance`,
      columns: [
        { label: 'Quantity' },
        { label: 'Element' },
        { label: 'Unit' },
        { label: base, numeric: true },
        { label: other, numeric: true },
        { label: 'Difference', numeric: true },
        { label: 'Tolerance', numeric: true },
      ],
      rows: outside.table.map((row) => [
        quantityLabel(row.quantity),
        row.key,
        unitText(row.unit),
        ...[row.reference, row.value, row.diff, row.tolerance].map(cellText),
      ]),
    });
  }
  if (outside.series.length > 0) {
    blocks.push({
      kind: 'table',
      label: `${other} compared with ${base}: curves outside the tolerance at some instant`,
      columns: [
        { label: 'Quantity' },
        { label: 'Element' },
        { label: 'Unit' },
        { label: 'RMS difference', numeric: true },
        {
          label: part === null ? 'Largest difference' : `Largest difference, ${part}`,
          numeric: true,
        },
        { label: 'Largest at (s)', numeric: true },
        { label: `Moves over in ${base}`, numeric: true },
      ],
      rows: outside.series.map((row) => [
        quantityLabel(row.quantity),
        row.key,
        unitText(row.unit),
        ...[row.rms_diff, row.max_diff, row.max_diff_t, row.swing_ref].map(cellText),
      ]),
    });
  }
  if (comparison.eigenvalues.length > 0) {
    blocks.push({
      kind: 'table',
      label: `Modes of ${base} and ${other}, matched`,
      columns: [
        `${base} mode`,
        `${other} mode`,
        `${base} frequency (Hz)`,
        `${other} frequency (Hz)`,
        `${base} damping (%)`,
        `${other} damping (%)`,
        'Difference (1/s)',
      ].map((label) => ({ label, numeric: true })),
      rows: comparison.eigenvalues.map((row) =>
        [
          row.index_ref,
          row.index_new,
          row.frequency_hz_ref,
          row.frequency_hz_new,
          row.damping_ratio_ref * 100,
          row.damping_ratio_new * 100,
          row.distance,
        ].map(cellText),
      ),
    });
  }
  return blocks;
}

function differences(run: AnalysisRun, first: string): ReportBlock[] {
  const base = engineLabel(first);
  const { comparisons } = run.response;
  const documents = comparisons.filter(isDocumentComparison);
  return [
    ...differenceSentences(documents, first).map(text),
    ...documents.flatMap((comparison) => documentDifferences(comparison, base)),
    ...comparisons.flatMap((comparison) =>
      isDocumentComparison(comparison)
        ? []
        : [text(sentence(comparison.study, engineLabel(comparison.engine), base))],
    ),
  ];
}

function studyBlocks(answer: StudyAnswer, analysis: AnalysisReadiness | null): ReportBlock[] {
  const { summary, tables } = studyShape(answer, analysis);
  const status = answer.status === '' ? '' : `: ${inFormWords(answer.status, analysis)}`;
  return [
    ...(answer.converged ? [] : [text(`The analysis did not converge${status}.`)]),
    ...(answer.method === '' ? [] : [text(`Method: ${inFormWords(answer.method, analysis)}`)]),
    ...(summary.length === 0
      ? []
      : [
          {
            kind: 'table' as const,
            label: 'Summary',
            columns: [{ label: 'Quantity' }, { label: 'Value', numeric: true }],
            rows: summary.map((column) => [
              columnLabel(column),
              studyText(column, answer.summary[column.name]) || 'not given',
            ]),
          },
        ]),
    ...tables.map((table): ReportBlock => {
      const rows = answer.tables[table.name] ?? [];
      // A column this engine gives nothing for takes no room on paper.
      const columns = table.columns.filter((column) =>
        rows.some((row) => studyText(column, row[column.name]) !== ''),
      );
      return {
        kind: 'table',
        label: table.label,
        columns: columns.map((column) => ({
          label: columnLabel(column),
          numeric: column.kind === 'number',
        })),
        rows: rows.map((row) => columns.map((column) => studyText(column, row[column.name]))),
      };
    }),
  ];
}

function matrixBlocks(value: unknown): ReportBlock[] {
  const matrix = readMatrix(value);
  if (matrix === null) return [text('This result has no readable matrix.')];
  const { rowKeys, columnKeys } = matrix;
  const size = `${matrix.kind}: ${rowKeys.length} rows by ${columnKeys.length} columns.`;
  if (rowKeys.length > MATRIX_ROW_WINDOW || columnKeys.length > MATRIX_COLUMN_WINDOW) {
    return [text(`${size} It is too large to print; the Analyses tab of TENSA has its values.`)];
  }
  const window = matrixWindow(matrix, 0, 0);
  return [
    text(size),
    {
      kind: 'table',
      label: 'Values',
      columns: [{ label: 'Row' }, ...window.columns.map((label) => ({ label, numeric: true }))],
      rows: window.rows.map((row) => ['row', ...window.columns].map((key) => cellText(row[key]))),
    },
  ];
}

function engineBlocks(
  routine: AnalysisRoutine,
  outcome: AnalysisOutcome,
  analysis: AnalysisReadiness | null,
): ReportBlock[] {
  const { document } = outcome;
  const study = document?.tables?.study ?? null;
  const notes = [...new Set([...notesOf(outcome), ...(study?.notes ?? [])])];
  const blocks: ReportBlock[] = [];
  if (outcome.out_of_step) {
    blocks.push(text(outOfStepText(withUnitNames(outcome.out_of_step), endedApart(outcome))));
  }
  if (!outcome.ran || outcome.problem !== null) {
    const reason = reasonOf(outcome, analysis);
    blocks.push(text(`${reason.text} ${reason.after}`.trim()));
  } else if (document === null) blocks.push(text('This engine returned no results.'));
  else if (study !== null) blocks.push(...studyBlocks(study, analysis));
  else if (routine === 'matrices') blocks.push(...matrixBlocks(document.tables?.matrix));
  else {
    if (document.tables?.pflow?.converged === false) {
      blocks.push(text('The power flow did not converge.'));
    }
    blocks.push(...resultLines(document).map(text));
    for (const { label, columns, rows } of resultTables(routine, document) ?? []) {
      blocks.push({
        kind: 'table',
        label,
        columns,
        rows: rows.map((row) => columns.map((column) => cellText(row[column.key]))),
      });
    }
  }
  if (notes.length > 0) {
    blocks.push(text('Notes'), {
      kind: 'list',
      items: notes.map((note) => inFormWords(note, analysis)),
    });
  }
  return blocks;
}

function reportOf(routine: AnalysisRoutine, run: AnalysisRun): ReportAnalysis {
  const { outcomes } = run.response;
  const { analysis } = run;
  const answered = solvedOutcomes(run.response);
  const studies = answered.flatMap(({ engine, document }): EngineAnswer[] => {
    const answer = document?.tables?.study ?? null;
    return answer === null ? [] : [{ engine, answer }];
  });
  const first = answered[0];
  return {
    title: analysis?.label ?? quantityLabel(routine),
    ranAt: formatReportTime(new Date(run.at)),
    remarks: [
      ...outcomes.map(endText),
      ...run.waiting.map((engine) => `${engineLabel(engine)}: still running`),
      ...(outcomes.length > 1
        ? noSolutionLines(run.response, analysis).map((line) => line.text)
        : []),
      ...(run.stale ? ['The case was edited after this run'] : []),
    ],
    blocks: [
      ...(first === undefined ? [] : differences(run, first.engine)),
      ...(studies.length > 0 ? curveCharts(studies, analysis) : seriesCharts(answered)),
      ...outcomes.flatMap((outcome): ReportBlock[] => {
        const blocks = engineBlocks(routine, outcome, analysis);
        if (blocks.length === 0) return [];
        const failed = endOf(outcome) === 'failed' ? ' (failed)' : '';
        const heading = `${engineLabel(outcome.engine)}${failed}`;
        return outcomes.length === 1 && failed === ''
          ? blocks
          : [{ kind: 'heading', text: heading }, ...blocks];
      }),
    ],
  };
}

/** Every run of the Analysis tab that has an answer, in the order the analyses were run. */
export function reportAnalyses(): ReportAnalysis[] {
  const { runs } = useAnalysesStore.getState();
  return (Object.entries(runs) as [AnalysisRoutine, AnalysisRun][]).map(([routine, run]) =>
    reportOf(routine, run),
  );
}
