/** The tabular results of one engine. */
import { useMemo, useState } from 'react';
import type { AnalysisDocument, AnalysisRoutine } from '@/api/analysisTypes';
import { DataGrid, type ColumnConfig } from '@/components/data-grid/DataGrid';
import { Button } from '@/components/ui/button';
import { midSentence } from '@/lib/midSentence';
import { cellText, degrees, matrixWindow, readMatrix, type TableRow } from './tables';

const numberColumn = (key: string, label: string, minWidth = 88): ColumnConfig<TableRow> => ({
  key,
  label,
  minWidth,
  numeric: true,
  accessor: (row) => row[key] ?? null,
  format: cellText,
});

const keyColumn: ColumnConfig<TableRow> = {
  key: 'key',
  label: 'Key',
  minWidth: 120,
  accessor: (row) => row['key'] ?? null,
  format: cellText,
};

function Grid({
  id,
  label,
  rows,
  columns,
}: {
  id: string;
  label: string;
  rows: TableRow[];
  columns: ColumnConfig<TableRow>[];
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
        className="max-h-80"
      />
    </section>
  );
}

function PflowTables({ document, prefix }: { document: AnalysisDocument; prefix: string }) {
  const table = document.tables?.pflow;
  if (table === null || table === undefined) {
    return <p className="text-muted-foreground text-xs">This result has no power flow table.</p>;
  }
  const buses = (table.buses ?? []).map((row) => ({
    id: row.key,
    key: row.key,
    v_pu: row.v_pu,
    angle_deg: degrees(row.angle_rad),
  }));
  const branches = (table.branches ?? []).map((row) => ({ ...row, id: row.key }));
  const generators = (table.generators ?? []).map((row) => ({ ...row, id: row.key }));
  const loads = (table.loads ?? []).map((row) => ({ ...row, id: row.key }));
  return (
    <div className="flex flex-col gap-2">
      <nav aria-label="Result sections" className="flex flex-wrap gap-2 text-xs">
        {[
          ['buses', 'Buses'],
          ['branches', 'Branches'],
          ['generators', 'Generators'],
          ['loads', 'Loads'],
        ].map(([section, label]) => (
          <a
            key={section}
            href={`#${prefix}-${section}`}
            className="text-primary underline focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none"
          >
            {label}
          </a>
        ))}
      </nav>
      {!table.converged ? (
        <p role="alert" className="text-danger text-xs">
          The power flow did not converge.
        </p>
      ) : null}
      <Grid
        id={`${prefix}-buses`}
        label="Buses"
        rows={buses}
        columns={[
          keyColumn,
          numberColumn('v_pu', 'Voltage (pu)'),
          numberColumn('angle_deg', 'Angle (degrees)', 112),
        ]}
      />
      <Grid
        id={`${prefix}-branches`}
        label="Branches"
        rows={branches}
        columns={[
          keyColumn,
          numberColumn('p_from_mw', 'P from (MW)'),
          numberColumn('q_from_mvar', 'Q from (MVAr)'),
          numberColumn('p_to_mw', 'P to (MW)'),
          numberColumn('q_to_mvar', 'Q to (MVAr)'),
        ]}
      />
      <Grid
        id={`${prefix}-generators`}
        label="Generators"
        rows={generators}
        columns={[keyColumn, numberColumn('p_mw', 'P (MW)'), numberColumn('q_mvar', 'Q (MVAr)')]}
      />
      <Grid
        id={`${prefix}-loads`}
        label="Loads"
        rows={loads}
        columns={[keyColumn, numberColumn('p_mw', 'P (MW)'), numberColumn('q_mvar', 'Q (MVAr)')]}
      />
    </div>
  );
}

function EigTable({ document, prefix }: { document: AnalysisDocument; prefix: string }) {
  const modes = document.tables?.eig?.eigenvalues ?? [];
  const rows = modes.map((mode, index) => ({
    id: String(index),
    key: String(index),
    re: mode.re,
    im: mode.im,
    frequency_hz: mode.frequency_hz,
    damping_pct: mode.damping_ratio * 100,
    stability: mode.re > 0 ? 'Positive real part' : '',
  }));
  return (
    <Grid
      id={`${prefix}-modes`}
      label="Modes"
      rows={rows}
      columns={[
        { ...keyColumn, label: 'Mode', minWidth: 64 },
        numberColumn('re', 'Real (1/s)'),
        numberColumn('im', 'Imaginary (1/s)'),
        numberColumn('frequency_hz', 'Frequency (Hz)', 112),
        numberColumn('damping_pct', 'Damping (%)'),
        {
          key: 'stability',
          label: 'Stability',
          minWidth: 136,
          accessor: (row) => row['stability'] ?? null,
          format: cellText,
        },
      ]}
    />
  );
}

function OpfTables({ document, prefix }: { document: AnalysisDocument; prefix: string }) {
  const table = document.tables?.opf;
  if (table === null || table === undefined) {
    return <p className="text-muted-foreground text-xs">This result has no OPF table.</p>;
  }
  return (
    <div className="flex flex-col gap-2">
      <p className="text-foreground text-xs" data-testid="analysis-opf-summary">
        Status: {table.status}. Objective:{' '}
        {table.objective_usd_h == null
          ? 'not reported'
          : `${cellText(table.objective_usd_h)} USD/h`}
        .
      </p>
      <Grid
        id={`${prefix}-generators`}
        label="Generators"
        rows={(table.generators ?? []).map((row) => ({ ...row, id: row.key }))}
        columns={[keyColumn, numberColumn('p_mw', 'P (MW)'), numberColumn('q_mvar', 'Q (MVAr)')]}
      />
      <Grid
        id={`${prefix}-buses`}
        label="Buses"
        rows={(table.buses ?? []).map((row) => ({
          id: row.key,
          key: row.key,
          v_pu: row.v_pu,
          angle_deg: degrees(row.angle_rad),
          price_usd_mwh: row.price_usd_mwh,
        }))}
        columns={[
          keyColumn,
          numberColumn('v_pu', 'Voltage (pu)'),
          numberColumn('angle_deg', 'Angle (degrees)', 112),
          numberColumn('price_usd_mwh', 'Price (USD/MWh)', 128),
        ]}
      />
      <Grid
        id={`${prefix}-branches`}
        label="Branches"
        rows={(table.branches ?? []).map((row) => ({ ...row, id: row.key }))}
        columns={[
          keyColumn,
          numberColumn('p_from_mw', 'P from (MW)'),
          numberColumn('loading_pct', 'Loading (%)'),
        ]}
      />
    </div>
  );
}

function ShortCircuitTable({ document, prefix }: { document: AnalysisDocument; prefix: string }) {
  const table = document.tables?.short_circuit;
  if (table === null || table === undefined) {
    return <p className="text-muted-foreground text-xs">This result has no short-circuit table.</p>;
  }
  return (
    <div className="flex flex-col gap-2">
      <p className="text-foreground text-xs">Method: {table.method}.</p>
      <p className="text-foreground text-xs">Prefault: {table.prefault}.</p>
      <Grid
        id={`${prefix}-buses`}
        label="Short-circuit current and power by bus"
        rows={(table.buses ?? []).map((row) => ({ ...row, id: row.key }))}
        columns={[
          keyColumn,
          numberColumn('ik_ka', 'Current (kA)'),
          numberColumn('sk_mva', 'Power (MVA)'),
        ]}
      />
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
        className="max-h-80"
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
  if (routine === 'pflow' || routine === 'dcpf') {
    return <PflowTables document={document} prefix={prefix} />;
  }
  if (routine === 'eig') return <EigTable document={document} prefix={prefix} />;
  if (routine === 'opf') return <OpfTables document={document} prefix={prefix} />;
  if (routine === 'short_circuit') {
    return <ShortCircuitTable document={document} prefix={prefix} />;
  }
  if (routine === 'matrices') {
    return <MatrixResult key={prefix} value={document.tables?.matrix} prefix={prefix} />;
  }
  return <p className="text-muted-foreground text-xs">This analysis has no table to show.</p>;
}
