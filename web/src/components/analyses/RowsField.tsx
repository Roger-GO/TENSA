/**
 * The table an analysis asks for (relays, tap changers, conductors), a row at a time.
 *
 * A row can come from the case (`POST /sessions/{id}/analyses/rows`), from a paste, or be
 * added blank with the usual values of its columns in it. Rows are folded to a line each,
 * since a case can have a hundred loads and a side panel is narrow.
 */
import { useId, useState } from 'react';
import type { AnalysisOption, OptionColumn } from '@/api/analysisTypes';
import { useAnalysisRows } from '@/api/queries';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/Input';
import { cn } from '@/lib/cn';
import { elementsOfKinds, type KeyedElement } from '@/lib/elementKeys';
import { FIELD_CONTROL } from './fieldControl';
import { KeyPicker } from './KeyPicker';
import {
  draftOfRow,
  pastedRows,
  typicalRow,
  unitSuffix,
  type CellProblem,
  type RowDraft,
} from './options';

const ROWS_SHOWN = 20;
const LINE_CELLS = 4;

function cellText(column: OptionColumn, cell: string | boolean | undefined): string {
  if (typeof cell === 'boolean') return cell ? column.label : '';
  return cell === undefined ? '' : (column.choice_labels[cell] ?? cell);
}

/** A folded row: what it is of, then its first values. */
function rowLine(columns: readonly OptionColumn[], row: RowDraft): string {
  const [first, ...rest] = columns.filter((column) => cellText(column, row[column.name]) !== '');
  if (first === undefined) return 'empty';
  const values = rest.slice(0, LINE_CELLS).map((column) => {
    const text = cellText(column, row[column.name]);
    return column.kind === 'number' ? `${column.label} ${text}${unitText(column.unit)}` : text;
  });
  return [cellText(first, row[first.name]), ...values].join(', ');
}

function unitText(unit: string): string {
  return unit === '' || unit === '1' ? '' : ` ${unit}`;
}

export interface RowsFieldProps {
  id: string;
  /** The analysis, which the rows of the case are asked for. */
  routine: string;
  option: AnalysisOption;
  rows: readonly RowDraft[];
  elements: ReadonlyMap<string, KeyedElement>;
  invalid: boolean;
  /** The cell that stops the run. */
  problem: CellProblem | undefined;
  onChange: (rows: RowDraft[]) => void;
}

export function RowsField({
  id,
  routine,
  option,
  rows,
  elements,
  invalid,
  problem,
  onChange,
}: RowsFieldProps) {
  const [open, setOpen] = useState<number | null>(null);
  const [shown, setShown] = useState(ROWS_SHOWN);
  const [pasted, setPasted] = useState('');
  const setCell = (index: number, column: string, cell: string | boolean) =>
    onChange(rows.map((row, i) => (i === index ? { ...row, [column]: cell } : row)));
  const drawn = Math.max(shown, (problem?.row ?? 0) + 1);
  return (
    <div className="flex flex-col gap-2">
      {rows.slice(0, drawn).map((row, index) => {
        const unfolded = open === index || problem?.row === index;
        return (
          <fieldset
            key={index}
            aria-label={`Row ${index + 1} of ${option.label}`}
            className="border-border flex min-w-0 flex-col gap-1.5 rounded border p-1.5"
          >
            <div className="flex min-w-0 items-center gap-1">
              <button
                type="button"
                aria-expanded={unfolded}
                onClick={() => setOpen(open === index ? null : index)}
                className="hover:bg-muted/60 min-w-0 flex-1 truncate rounded px-1 py-0.5 text-left text-xs focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none"
                title={rowLine(option.columns, row)}
              >
                <span className="text-muted-foreground">{index + 1}. </span>
                {rowLine(option.columns, row)}
              </button>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="h-6 shrink-0 px-1.5"
                aria-label={`Remove row ${index + 1} of ${option.label}`}
                onClick={() => {
                  setOpen(null);
                  onChange(rows.filter((_, i) => i !== index));
                }}
              >
                Remove
              </Button>
            </div>
            {unfolded
              ? option.columns.map((column) => (
                  <Cell
                    key={column.name}
                    id={`${id}-${index}-${column.name}`}
                    column={column}
                    place={index + 1}
                    cell={row[column.name]}
                    elements={elements}
                    invalid={problem?.row === index && problem.column === column.name}
                    onChange={(cell) => setCell(index, column.name, cell)}
                  />
                ))
              : null}
          </fieldset>
        );
      })}
      {rows.length > drawn ? (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="self-start"
          onClick={() => setShown(drawn + ROWS_SHOWN)}
        >
          Show more rows ({rows.length - drawn} not shown)
        </Button>
      ) : null}
      {option.from_case !== '' ? (
        <FromCase
          routine={routine}
          option={option}
          elements={elements}
          onAdd={(added) => {
            setOpen(null);
            onChange([...rows, ...added]);
          }}
        />
      ) : null}
      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          data-invalid={invalid || undefined}
          variant="outline"
          size="sm"
          onClick={() => {
            setOpen(rows.length);
            setShown(Math.max(shown, rows.length + 1));
            onChange([...rows, typicalRow(option.columns)]);
          }}
        >
          Add a row
        </Button>
        {rows.length > 1 ? (
          <Button type="button" variant="ghost" size="sm" onClick={() => onChange([])}>
            Remove all {rows.length}
          </Button>
        ) : null}
      </div>
      <details className="text-xs">
        <summary className="text-muted-foreground cursor-pointer focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none">
          Paste rows
        </summary>
        <div className="mt-1 flex flex-col gap-1">
          <label htmlFor={`${id}-paste`} className="text-muted-foreground text-[11px]">
            One row a line, from a spreadsheet or with commas, the columns in this order:{' '}
            {option.columns.map((column) => `${column.label}${unitSuffix(column.unit)}`).join(', ')}
          </label>
          <textarea
            id={`${id}-paste`}
            rows={3}
            value={pasted}
            onChange={(event) => setPasted(event.target.value)}
            className={cn(FIELD_CONTROL, 'py-1 font-mono')}
          />
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="self-start"
            disabled={pasted.trim() === ''}
            onClick={() => {
              onChange([...rows, ...pastedRows(pasted, option.columns)]);
              setPasted('');
            }}
          >
            Add these rows
          </Button>
        </div>
      </details>
    </div>
  );
}

function Cell({
  id,
  column,
  place,
  cell,
  elements,
  invalid,
  onChange,
}: {
  id: string;
  column: OptionColumn;
  place: number;
  cell: string | boolean | undefined;
  elements: ReadonlyMap<string, KeyedElement>;
  invalid: boolean;
  onChange: (cell: string | boolean) => void;
}) {
  const label = `${column.label}${unitSuffix(column.unit)}`;
  if (column.kind === 'flag') {
    return (
      <label className="flex items-center gap-2 text-xs">
        <input
          type="checkbox"
          checked={cell === true}
          onChange={(event) => onChange(event.target.checked)}
        />
        {label}
      </label>
    );
  }
  const text = typeof cell === 'string' ? cell : '';
  const help = column.help === '' ? undefined : `${id}-help`;
  return (
    <div className="flex min-w-0 flex-col gap-0.5">
      <label htmlFor={id} className="text-muted-foreground text-[11px]">
        {label}
        {column.required ? <span className="text-danger"> (required)</span> : null}
      </label>
      {column.kind === 'key' ? (
        <KeyPicker
          id={id}
          label={`${column.label}, row ${place}`}
          elements={elements}
          kinds={column.elements}
          value={text === '' ? [] : [text]}
          invalid={invalid}
          {...(help === undefined ? {} : { describedBy: help })}
          onChange={(keys) => onChange(keys[0] ?? '')}
        />
      ) : column.choices.length > 0 ? (
        <select
          id={id}
          value={text}
          aria-invalid={invalid || undefined}
          aria-describedby={help}
          onChange={(event) => onChange(event.target.value)}
          className={cn(FIELD_CONTROL, 'h-7')}
        >
          <option value="">{column.required ? 'Choose' : 'Not set'}</option>
          {column.choices.map((choice) => (
            <option key={choice} value={choice}>
              {column.choice_labels[choice] ?? choice}
            </option>
          ))}
        </select>
      ) : (
        <Input
          id={id}
          value={text}
          onChange={onChange}
          aria-invalid={invalid || undefined}
          aria-describedby={help}
          inputMode={column.kind === 'number' ? 'decimal' : 'text'}
          className="h-7 px-1.5 text-xs"
        />
      )}
      {help !== undefined ? (
        <p id={help} className="text-muted-foreground text-[11px] leading-snug">
          {column.help}
        </p>
      ) : null}
    </div>
  );
}

/** Rows the server makes of what the case holds: for the elements picked, or for all. */
function FromCase({
  routine,
  option,
  elements,
  onAdd,
}: {
  routine: string;
  option: AnalysisOption;
  elements: ReadonlyMap<string, KeyedElement>;
  onAdd: (rows: RowDraft[]) => void;
}) {
  const id = useId();
  const ask = useAnalysisRows();
  const [keys, setKeys] = useState<string[]>([]);
  const wholeCase = option.rows_of.length === 0;
  const count = elementsOfKinds(elements, option.rows_of).size;
  const add = (picked: string[] | null) =>
    ask.mutate(
      { routine, option: option.name, keys: picked },
      {
        onSuccess: (answer) => {
          onAdd(answer.rows.map((row) => draftOfRow(option.columns, row)));
          setKeys([]);
        },
      },
    );
  return (
    <div
      role="group"
      aria-label={`Rows from the case for ${option.label}`}
      data-testid={`rows-from-case-${option.name}`}
      className="border-border flex min-w-0 flex-col gap-1 rounded border border-dashed p-1.5"
    >
      <p className="text-foreground text-xs font-medium">From the case</p>
      <p className="text-muted-foreground text-[11px] leading-snug">{option.from_case}</p>
      {wholeCase ? null : (
        <KeyPicker
          id={`${id}-keys`}
          label={`rows of ${option.label}`}
          elements={elements}
          kinds={option.rows_of}
          value={keys}
          multiple
          onChange={setKeys}
        />
      )}
      <div className="flex flex-wrap gap-2">
        {wholeCase || keys.length === 0 ? null : (
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={ask.isPending}
            onClick={() => add(keys)}
          >
            Add {keys.length === 1 ? 'this row' : `these ${keys.length} rows`}
          </Button>
        )}
        {keys.length === 0 ? (
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={ask.isPending}
            onClick={() => add(null)}
          >
            {wholeCase || count === 0 ? 'Add these rows' : `Add all ${count}`}
          </Button>
        ) : null}
      </div>
      {ask.isError ? (
        <p role="alert" className="text-danger text-xs">
          {ask.error.message}
        </p>
      ) : null}
      {(ask.data?.notes ?? []).map((note) => (
        <p key={note} role="status" className="text-muted-foreground text-[11px]">
          {note}
        </p>
      ))}
    </div>
  );
}
