/** The tabular results of one engine. */
import { useMemo, useState } from 'react';
import type { AnalysisDocument, AnalysisRoutine } from '@/api/analysisTypes';
import { DataGrid, type ColumnConfig } from '@/components/data-grid/DataGrid';
import { Button } from '@/components/ui/button';
import { midSentence } from '@/lib/midSentence';
import { ONE_OF_TABLES, ONLY_TABLE } from './plotStyle';
import {
  cellText,
  matrixWindow,
  readMatrix,
  resultLines,
  resultTables,
  type ResultColumn,
  type ResultTable,
  type TableRow,
} from './tables';

const numberColumn = (key: string, label: string, minWidth = 88): ColumnConfig<TableRow> => ({
  key,
  label,
  minWidth,
  numeric: true,
  accessor: (row) => row[key] ?? null,
  format: cellText,
});

function Grid({
  id,
  label,
  rows,
  columns,
  alone,
}: {
  id: string;
  label: string;
  rows: TableRow[];
  columns: ColumnConfig<TableRow>[];
  /** The only table of the result, which then takes the room there is. */
  alone: boolean;
}) {
  return (
    <section id={id} className="scroll-mt-2">
      <h4 className="text-foreground py-1 text-xs font-semibold">{label}</h4>
      <DataGrid
        columns={columns}
        rows={rows}
        rowIdAccessor={(row) => row.id}
        emptyState={`No ${midSentence(label)} in this result.`}
        testId={`analysis-${id}`}
        ariaLabel={label}
        filterable
        copyable
        className={alone ? ONLY_TABLE : ONE_OF_TABLES}
      />
    </section>
  );
}

/** What an analysis that has no table in this result calls it. */
const TABLE_NAME: Partial<Record<AnalysisRoutine, string>> = {
  pflow: 'power flow',
  dcpf: 'power flow',
  eig: 'eigenvalue',
  opf: 'OPF',
  short_circuit: 'short-circuit',
};

const gridColumn = ({ key, label, numeric, minWidth }: ResultColumn): ColumnConfig<TableRow> => ({
  key,
  label,
  minWidth,
  numeric,
  accessor: (row) => row[key] ?? null,
  format: cellText,
});

function Tables({
  tables,
  document,
  prefix,
}: {
  tables: ResultTable[];
  document: AnalysisDocument;
  prefix: string;
}) {
  const lines = resultLines(document);
  return (
    <div className="flex flex-col gap-2">
      {tables.length > 3 ? (
        <nav aria-label="Result sections" className="flex flex-wrap gap-2 text-xs">
          {tables.map(({ id, label }) => (
            <a
              key={id}
              href={`#${prefix}-${id}`}
              className="text-primary underline focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none"
            >
              {label}
            </a>
          ))}
        </nav>
      ) : null}
      {document.tables?.pflow?.converged === false ? (
        <p role="alert" className="text-danger text-xs">
          The power flow did not converge.
        </p>
      ) : null}
      {lines.length > 0 ? (
        <div className="text-foreground text-xs" data-testid={`analysis-${prefix}-said`}>
          {lines.map((line) => (
            <p key={line}>{line}</p>
          ))}
        </div>
      ) : null}
      {tables.map(({ id, label, rows, columns }) => (
        <Grid
          key={id}
          id={`${prefix}-${id}`}
          label={label}
          rows={rows}
          columns={columns.map(gridColumn)}
          alone={tables.length === 1}
        />
      ))}
    </div>
  );
}

export function MatrixResult({ value, prefix }: { value: unknown; prefix: string }) {
  const matrix = useMemo(() => readMatrix(value), [value]);
  const [rowStart, setRowStart] = useState(0);
  const [columnStart, setColumnStart] = useState(0);
  if (matrix === null) {
    return <p className="text-muted-foreground text-xs">This result has no readable matrix.</p>;
  }
  const window = matrixWindow(matrix, rowStart, columnStart);
  const columns: ColumnConfig<TableRow>[] = [
    {
      key: 'row',
      label: 'Row key',
      minWidth: 120,
      accessor: (row) => row['row'] ?? null,
      format: cellText,
    },
    ...window.columns.map((key) => numberColumn(key, key, 96)),
  ];
  return (
    <section aria-label="Matrix result" className="flex flex-col gap-2">
      <p className="text-foreground text-xs" data-testid="analysis-matrix-size">
        {matrix.kind}: {matrix.rowKeys.length} rows by {matrix.columnKeys.length} columns.
      </p>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span>
          Rows {rowStart + 1} to {window.rowEnd}; columns {columnStart + 1} to {window.columnEnd}
        </span>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={rowStart === 0}
          onClick={() => setRowStart(Math.max(0, rowStart - 50))}
        >
          Previous rows
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={window.rowEnd >= matrix.rowKeys.length}
          onClick={() => setRowStart(rowStart + 50)}
        >
          Next rows
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={columnStart === 0}
          onClick={() => setColumnStart(Math.max(0, columnStart - 12))}
        >
          Previous columns
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={window.columnEnd >= matrix.columnKeys.length}
          onClick={() => setColumnStart(columnStart + 12)}
        >
          Next columns
        </Button>
      </div>
      <DataGrid
        columns={columns}
        rows={window.rows}
        rowIdAccessor={(row) => row.id}
        emptyState="This matrix window has no rows."
        testId={`analysis-${prefix}-matrix`}
        ariaLabel="Matrix values by row and column key"
        copyable
        className={ONLY_TABLE}
      />
    </section>
  );
}

export function ResultsTables({
  routine,
  document,
  prefix,
}: {
  routine: AnalysisRoutine;
  document: AnalysisDocument;
  prefix: string;
}) {
  if (routine === 'matrices') {
    return <MatrixResult key={prefix} value={document.tables?.matrix} prefix={prefix} />;
  }
  const tables = resultTables(routine, document);
  if (tables !== null) return <Tables tables={tables} document={document} prefix={prefix} />;
  const name = TABLE_NAME[routine];
  return (
    <p className="text-muted-foreground text-xs">
      {name === undefined
        ? 'This analysis has no table to show.'
        : `This result has no ${name} table.`}
    </p>
  );
}
