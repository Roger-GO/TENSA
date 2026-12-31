/** The answer of a study on one engine: its summary, its tables and its curves. */
import { useMemo } from 'react';
import type { AnalysisReadiness, StudyAnswer, StudyTable, StudyValue } from '@/api/analysisTypes';
import { DataGrid, type ColumnConfig } from '@/components/data-grid/DataGrid';
import { cn } from '@/lib/cn';
import { selectKeyedElement, type KeyedElement } from '@/lib/elementKeys';
import { withNames } from '@/lib/keyNames';
import { useElementsByKey } from '@/lib/useElementsByKey';
import { useKept } from '@/lib/useKept';
import { elementColumn } from './elementColumn';
import { KeyText } from './ElementLink';
import { ONE_OF_TABLES } from './plotStyle';
import { StudyPlot } from './StudyPlot';
import { inFormWords } from './wording';
import { columnLabel, isAlarm, studyShape, studyText, valueText } from './study';

type Row = Record<string, StudyValue>;
interface IndexedRow {
  id: string;
  row: Row;
}

/** The longest text one column of the summary holds without breaking it over several lines. */
const ONE_COLUMN = 28;

/** What a cell sorts and filters by. A flag reads as its word. */
function cell(value: StudyValue | undefined): string | number | null {
  if (value === undefined || value === null) return null;
  return typeof value === 'boolean' ? valueText(value) : value;
}

function StudyTableView({
  table,
  rows,
  elements,
  solved,
  testId,
}: {
  table: StudyTable;
  rows: readonly Row[];
  elements: ReadonlyMap<string, KeyedElement>;
  /** Whether the analysis came to an end, so that an empty table is an answer. */
  solved: boolean;
  testId: string;
}) {
  const [picked, setPicked] = useKept<string | null>(`${testId}:row`, null);
  const indexed = useMemo<IndexedRow[]>(
    () => rows.map((row, index) => ({ id: String(index), row })),
    [rows],
  );
  // A column this engine gives nothing for is named under the table, not drawn empty.
  const empty = table.columns.filter(
    (column) => rows.length > 0 && rows.every((row) => studyText(column, row[column.name]) === ''),
  );
  const columns = table.columns
    .filter((column) => !empty.includes(column))
    .map((column): ColumnConfig<IndexedRow> => {
      const label = columnLabel(column);
      if (column.kind === 'key') {
        return elementColumn(
          { key: column.name, label },
          indexed,
          ({ row }) => {
            const value = row[column.name] ?? null;
            return value === null ? null : String(value);
          },
          elements,
        );
      }
      return {
        key: column.name,
        label,
        minWidth: Math.max(80, Math.min(200, label.length * 7 + 24)),
        numeric: column.kind === 'number',
        accessor: ({ row }) => {
          const value = cell(row[column.name]);
          return typeof value === 'string' ? withNames(value, elements) : value;
        },
        format: (value) => (value === null ? (column.none ?? '') : valueText(value)),
        alarm: ({ row }) => isAlarm(column, row[column.name]),
      };
    });
  const elementsOf = (row: Row): KeyedElement[] =>
    table.columns.flatMap((column) => {
      const value = row[column.name];
      const element = typeof value === 'string' ? elements.get(value) : undefined;
      return element === undefined ? [] : [element];
    });
  const namesElements = rows.some((row) => elementsOf(row).length > 0);
  const pickedRow = picked === null ? undefined : rows[Number(picked)];
  const pickedElements = pickedRow === undefined ? [] : elementsOf(pickedRow);
  return (
    <section aria-label={table.label} className="flex flex-col gap-1">
      <h4 className="text-foreground text-xs font-semibold">
        {table.label}{' '}
        <span className="text-muted-foreground font-normal">
          {rows.length} {rows.length === 1 ? 'row' : 'rows'}
        </span>
      </h4>
      {rows.length === 0 && solved && table.empty != null ? (
        <p className="text-foreground text-xs" data-testid={`${testId}-nothing`}>
          Nothing was found. {table.empty}
        </p>
      ) : (
        <DataGrid
          columns={columns}
          rows={indexed}
          rowIdAccessor={(row) => row.id}
          emptyState="This table has no rows."
          testId={testId}
          ariaLabel={table.label}
          filterable
          copyable
          exportPanel={testId}
          className={ONE_OF_TABLES}
          {...(namesElements
            ? {
                selectedRowId: picked,
                onRowClick: (id: string) => {
                  setPicked(id);
                  const first = elementsOf(rows[Number(id)] ?? {})[0];
                  if (first !== undefined) selectKeyedElement(first);
                },
              }
            : {})}
        />
      )}
      {pickedElements.length > 1 ? (
        <p className="text-muted-foreground flex flex-wrap gap-2 text-xs">
          <span>Elements of the picked row:</span>
          {pickedElements.map((element, index) => (
            <KeyText key={`${index}-${element.key}`} value={element.key} elements={elements} />
          ))}
        </p>
      ) : null}
      {empty.length > 0 ? (
        <p className="text-muted-foreground text-xs">
          Not given by this engine: {empty.map((column) => column.label).join(', ')}.
        </p>
      ) : null}
    </section>
  );
}

export function StudyResults({
  engine,
  answer,
  analysis,
  prefix,
}: {
  engine: string;
  answer: StudyAnswer;
  analysis: AnalysisReadiness | null;
  prefix: string;
}) {
  const elements = useElementsByKey();
  const shape = useMemo(() => studyShape(answer, analysis), [answer, analysis]);
  const answers = useMemo(() => [{ engine, answer }], [engine, answer]);
  return (
    <div className="flex flex-col gap-4" data-testid={`study-${prefix}`}>
      {!answer.converged ? (
        <p role="alert" className="text-danger text-xs">
          The analysis did not converge
          {answer.status === '' ? '' : `: ${inFormWords(answer.status, analysis)}`}.
        </p>
      ) : null}
      <dl
        aria-label="Summary"
        className="grid grid-cols-[repeat(auto-fill,minmax(11rem,1fr))] gap-x-4 gap-y-2 text-xs"
      >
        {answer.method !== '' ? (
          <div className="col-span-full">
            <dt className="text-muted-foreground">Method</dt>
            <dd className="text-foreground">{inFormWords(answer.method, analysis)}</dd>
          </div>
        ) : null}
        {shape.summary.map((column) => {
          const value = answer.summary[column.name] ?? null;
          return (
            <div
              key={column.name}
              className={
                typeof value === 'string' && value.length > ONE_COLUMN ? 'col-span-full' : undefined
              }
            >
              <dt className="text-muted-foreground">{columnLabel(column)}</dt>
              <dd
                className={cn(
                  'font-medium break-words',
                  isAlarm(column, value) ? 'text-danger' : 'text-foreground',
                )}
                data-testid={`study-${prefix}-summary-${column.name}`}
              >
                {value === null ? (
                  <span className="text-muted-foreground font-normal">
                    {studyText(column, value) || 'not given'}
                  </span>
                ) : column.kind === 'key' && typeof value === 'string' ? (
                  <KeyText value={value} elements={elements} />
                ) : (
                  withNames(valueText(value), elements)
                )}
              </dd>
            </div>
          );
        })}
      </dl>
      {shape.curves.map((curves) => (
        <StudyPlot
          key={curves.name}
          curves={curves}
          answers={answers}
          testId={`study-${prefix}-curves-${curves.name}`}
        />
      ))}
      {shape.tables.map((table) => (
        <StudyTableView
          key={table.name}
          table={table}
          rows={answer.tables[table.name] ?? []}
          elements={elements}
          solved={answer.converged}
          testId={`study-${prefix}-table-${table.name}`}
        />
      ))}
    </div>
  );
}
