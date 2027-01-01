/**
 * The elements of one kind that lack a value, as a table to type in: a row for each element, a
 * column for each value.
 *
 * Enter and the arrow keys go up and down a column, a block copied from a spreadsheet is
 * pasted from the cell it is pasted in, a column takes one value for all its rows, and a
 * suggestion is a button that says where the value comes from.
 *
 * Where the panel is too narrow for all the columns, a value has a row of its own under its
 * element, so that none is out of sight.
 */
import { useId, useRef, useState, type ClipboardEvent, type KeyboardEvent } from 'react';
import type { FillPlace } from '@/api/analysisTypes';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/Input';
import { cn } from '@/lib/cn';
import { selectKeyedElement, type KeyedElement } from '@/lib/elementKeys';
import { useWidth } from '@/lib/useWidth';
import { shortNumber, unitSuffix } from './options';
import {
  isBlock,
  kindHeading,
  pasteInto,
  placeId,
  suggestedText,
  suggestionGroups,
  takeSuggestions,
  textForAll,
  valueCount,
  type FillDrafts,
  type NeedColumn,
  type NeedRow,
  type NeedTable,
} from './needs';

/** The rows drawn at once. A value for all and a paste reach the others too. */
const ROWS_AT_ONCE = 50;

/** What the names and a column of values take, spacing included. */
const NAMES_PX = 128;
const COLUMN_PX = 96;

const HEADING = 'text-muted-foreground text-left text-[11px] font-medium';

const LINK =
  'text-primary max-w-28 rounded text-left break-words underline focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none';

function said(value: FillPlace['now']): string {
  return typeof value === 'number' ? shortNumber(value) : String(value);
}

export function NeedTableForm({
  table,
  drafts,
  errors,
  elements,
  onChange,
}: {
  table: NeedTable;
  drafts: FillDrafts;
  errors: Readonly<Record<string, string>>;
  elements: ReadonlyMap<string, KeyedElement>;
  onChange: (change: Record<string, string>) => void;
}) {
  const id = useId();
  const tableRef = useRef<HTMLTableElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const width = useWidth(boxRef);
  const stacked = width > 0 && width < NAMES_PX + table.columns.length * COLUMN_PX;
  const [limit, setLimit] = useState(ROWS_AT_ONCE);
  const [left, setLeft] = useState(0);
  // The cell last typed in of each column, whose value `for all` takes.
  const [last, setLast] = useState<Record<string, string>>({});
  const rows = table.rows.slice(0, limit);
  const groups = suggestionGroups(table, drafts);

  const change = (drafted: Record<string, string>) => {
    setLeft(0);
    onChange(drafted);
  };
  const forAll = (field: string): string => {
    const typed = (drafts[last[field] ?? ''] ?? '').trim();
    if (typed !== '') return typed;
    const first = table.rows.find((row) => {
      const place = row.places.get(field);
      return place !== undefined && (drafts[placeId(place)] ?? '').trim() !== '';
    });
    return first === undefined ? '' : (drafts[`${first.key}|${field}`] ?? '').trim();
  };
  const go = (event: KeyboardEvent, row: number, column: number) => {
    const by = event.key === 'ArrowUp' ? -1 : event.key === 'ArrowDown' ? 1 : 0;
    const step = by !== 0 ? by : event.key === 'Enter' && !event.ctrlKey && !event.metaKey ? 1 : 0;
    if (step === 0) return;
    event.preventDefault();
    const lines = stacked ? rows.length * table.columns.length : rows.length;
    for (let at = row + step; at >= 0 && at < lines; at += step) {
      const cell = tableRef.current?.querySelector<HTMLInputElement>(
        `input[data-row="${at}"][data-column="${column}"]`,
      );
      if (cell != null) {
        cell.focus();
        cell.select();
        return;
      }
    }
  };
  const paste = (event: ClipboardEvent, row: number, column: number) => {
    const text = event.clipboardData.getData('text/plain');
    if (!isBlock(text)) return;
    event.preventDefault();
    const pasted = pasteInto(table, row, column, text);
    onChange(pasted.drafts);
    setLeft(pasted.left);
  };

  const forAllButton = (column: NeedColumn, className = '') => {
    const text = forAll(column.field);
    const numbers = table.rows.filter((row) => row.places.get(column.field)?.choice === null);
    if (numbers.length < 2) return null;
    return (
      <button
        type="button"
        disabled={text === ''}
        aria-label={
          text === ''
            ? `Use one value for all: ${column.label}`
            : `Use ${text} for all ${numbers.length}: ${column.label}`
        }
        onClick={() => change(textForAll(table, column.field, text))}
        className={cn(
          'text-primary rounded text-left font-normal underline focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none disabled:no-underline disabled:opacity-60',
          className,
        )}
      >
        {text === '' ? 'Use for all' : `Use ${text} for all`}
      </button>
    );
  };
  /** The cell of a value; `line` is the row it is on, as the arrow keys count them. */
  const cell = (at: number, across: number, line: number, place: FillPlace) => (
    <PlaceCell
      id={`${id}-${at}-${across}`}
      place={place}
      row={line}
      column={stacked ? 0 : across}
      text={drafts[placeId(place)] ?? ''}
      error={errors[placeId(place)]}
      onChange={(text) => {
        setLast((now) => ({ ...now, [place.field]: placeId(place) }));
        change({ [placeId(place)]: text });
      }}
      onKeyDown={(event) => go(event, line, stacked ? 0 : across)}
      onPaste={(event) => paste(event, at, across)}
    />
  );
  const heading = (column: NeedColumn) => `${column.label}${unitSuffix(column.unit)}`;

  return (
    <div ref={boxRef} className="flex min-w-0 flex-col gap-1">
      {stacked ? (
        <table
          ref={tableRef}
          data-testid="need-table-stacked"
          className="w-full border-separate border-spacing-y-1"
        >
          {rows.map((row, at) => (
            <tbody key={row.key}>
              <tr>
                <th scope="rowgroup" colSpan={2} className="pt-1 text-left text-[11px] font-medium">
                  <ElementName row={row} element={elements.get(row.key)} />
                </th>
              </tr>
              {table.columns.map((column, across) => {
                const place = row.places.get(column.field);
                if (place === undefined) return null;
                return (
                  <tr key={column.field} className="align-top">
                    <th scope="row" className={cn(HEADING, 'pt-1.5 pr-2 pl-2')}>
                      {heading(column)}
                    </th>
                    <td>{cell(at, across, at * table.columns.length + across, place)}</td>
                  </tr>
                );
              })}
            </tbody>
          ))}
        </table>
      ) : (
        <div className="min-w-0 overflow-x-auto">
          <table ref={tableRef} className="border-separate border-spacing-x-2 border-spacing-y-1">
            <thead>
              <tr className="align-bottom">
                <th scope="col" className={cn(HEADING, 'bg-background sticky left-0')}>
                  {kindHeading(table.kind)}
                </th>
                {table.columns.map((column) => (
                  <th key={column.field} scope="col" className={cn(HEADING, 'max-w-24 min-w-20')}>
                    <span>{heading(column)}</span>
                    {forAllButton(column, 'block')}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, at) => (
                <tr key={row.key} className="align-top">
                  <th
                    scope="row"
                    className="bg-background sticky left-0 pt-1 text-left text-[11px] font-normal"
                  >
                    <ElementName row={row} element={elements.get(row.key)} />
                  </th>
                  {table.columns.map((column, across) => {
                    const place = row.places.get(column.field);
                    return (
                      <td key={column.field}>
                        {place === undefined ? (
                          <span className="text-muted-foreground text-[11px]">given</span>
                        ) : (
                          cell(at, across, at, place)
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {/* Over the columns there is no room for it: a value for all goes with its name here. */}
      {stacked
        ? table.columns
            .filter((column) => forAll(column.field) !== '' && forAllButton(column) !== null)
            .map((column) => (
              <p key={column.field} className="text-muted-foreground text-[11px]">
                {column.label}: {forAllButton(column)}
              </p>
            ))
        : null}
      {table.rows.length > rows.length ? (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="h-6 self-start px-2"
          onClick={() => setLimit(limit + ROWS_AT_ONCE)}
        >
          Show more: {table.rows.length - rows.length} of {table.rows.length} are not shown
        </Button>
      ) : null}
      {left > 0 ? (
        <p role="status" className="text-warning text-[11px]">
          {valueCount(left)} of what was pasted had no field to go in, past the last row or column
          or where the case has a value already.
        </p>
      ) : null}
      {groups.map((group) => (
        <div
          key={`${group.label}|${group.source}`}
          className="text-muted-foreground flex min-w-0 items-start justify-between gap-2 text-[11px]"
        >
          <span className="min-w-0">
            {group.label}: {group.source}
          </span>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-6 shrink-0 px-2"
            aria-label={`${group.places.length === 1 ? 'Use' : `Use for ${group.places.length}`}: ${group.label}, ${group.source}`}
            onClick={() => change(takeSuggestions(group.places))}
          >
            {group.places.length === 1 ? 'Use' : `Use for ${group.places.length}`}
          </Button>
        </div>
      ))}
    </div>
  );
}

/** The element of a row, which shows it on the diagram while the case draws it. */
function ElementName({ row, element }: { row: NeedRow; element: KeyedElement | undefined }) {
  if (element === undefined) return <span className="text-foreground">{row.name}</span>;
  return (
    <button
      type="button"
      title={`${row.name} (${row.key}): show on the diagram`}
      onClick={() => selectKeyedElement(element)}
      className={LINK}
    >
      {row.name}
    </button>
  );
}

function PlaceCell({
  id,
  place,
  row,
  column,
  text,
  error,
  onChange,
  onKeyDown,
  onPaste,
}: {
  id: string;
  place: FillPlace;
  row: number;
  column: number;
  text: string;
  error: string | undefined;
  onChange: (text: string) => void;
  onKeyDown: (event: KeyboardEvent) => void;
  onPaste: (event: ClipboardEvent) => void;
}) {
  const suggested = suggestedText(place);
  const told = place.now === null ? null : `now ${said(place.now)}`;
  const describedBy =
    [told === null ? '' : `${id}-now`, error === undefined ? '' : `${id}-error`].join(' ').trim() ||
    undefined;
  if (place.choice !== null) {
    const chosen = text.trim() !== '';
    return (
      <div className="flex flex-col gap-0.5">
        <Button
          type="button"
          variant={chosen ? 'primary' : 'outline'}
          size="sm"
          className="h-7 self-start px-2"
          aria-pressed={chosen}
          aria-label={`${place.choice.label}: ${place.name}`}
          aria-invalid={error === undefined ? undefined : true}
          aria-describedby={describedBy}
          title={place.suggestion === null ? undefined : `Suggested: ${place.suggestion.source}`}
          onClick={() => onChange(chosen ? '' : String(place.choice?.value))}
        >
          {place.choice.label}
        </Button>
        {error === undefined ? null : (
          <span id={`${id}-error`} className="text-danger text-[11px]">
            {error}
          </span>
        )}
      </div>
    );
  }
  return (
    <div className="flex w-20 flex-col gap-0.5">
      <Input
        id={id}
        value={text}
        aria-label={`${place.label}${unitSuffix(place.unit)}, ${place.name}`}
        aria-invalid={error === undefined ? undefined : true}
        aria-describedby={describedBy}
        inputMode="decimal"
        autoComplete="off"
        data-row={row}
        data-column={column}
        onChange={onChange}
        onKeyDown={onKeyDown}
        onPaste={onPaste}
        className={cn('h-7 px-1.5 text-xs')}
      />
      {told === null ? null : (
        <span id={`${id}-now`} className="text-muted-foreground text-[11px]">
          {told}
        </span>
      )}
      {suggested !== null && text.trim() !== suggested ? (
        <button
          type="button"
          title={place.suggestion?.source}
          aria-label={`Use ${suggested}${place.unit === '' ? '' : ` ${place.unit}`} for ${place.label}, ${place.name}: ${place.suggestion?.source}`}
          onClick={() => onChange(suggested)}
          className="text-primary self-start rounded text-[11px] underline focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none"
        >
          Use {suggested}
        </button>
      ) : null}
      {error === undefined ? null : (
        <span id={`${id}-error`} className="text-danger text-[11px]">
          {error}
        </span>
      )}
    </div>
  );
}
