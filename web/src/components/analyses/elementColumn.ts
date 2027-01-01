/** The column of a results table that says which element a row is of. */
import type { ColumnConfig } from '@/components/data-grid/DataGrid';
import type { KeyedElement } from '@/lib/elementKeys';
import { namesIn } from '@/lib/keyNames';

/** The width of one figure of the grid's type, and the room a cell keeps round its text. */
const LETTER_PX = 7.3;
const CELL_ROOM_PX = 24;
/** A name longer than this is cut, and read whole on hover. */
const MOST_LETTERS = 64;

/** The width that shows the longest of these texts whole, up to a length that is cut. */
export function widthOf(texts: readonly string[]): number {
  const letters = Math.max(0, ...texts.map((text) => text.length));
  return Math.ceil(Math.min(letters, MOST_LETTERS) * LETTER_PX) + CELL_ROOM_PX;
}

/**
 * A column of keys with the names of their elements. It is never narrower than its longest
 * cell, so what tells two elements apart shows before a number column takes room to spare.
 */
export function elementColumn<Row>(
  { key, label }: { key: string; label: string },
  rows: readonly Row[],
  keyOf: (row: Row) => string | null,
  elements: ReadonlyMap<string, KeyedElement>,
): ColumnConfig<Row> {
  let letters = label.length;
  let named = false;
  for (const row of rows) {
    const value = keyOf(row) ?? '';
    const name = namesIn(value, elements);
    if (name !== '') named = true;
    letters = Math.max(letters, value.length + (name === '' ? 0 : name.length + 1));
  }
  return {
    key,
    label,
    minWidth: Math.ceil(Math.min(letters, MOST_LETTERS) * LETTER_PX) + CELL_ROOM_PX,
    accessor: keyOf,
    format: (value) => (value === null ? '' : String(value)),
    ...(named
      ? {
          name: {
            label: label === 'Key' ? 'Name' : `${label}, name`,
            of: (row: Row) => namesIn(keyOf(row) ?? '', elements),
          },
        }
      : {}),
  };
}
