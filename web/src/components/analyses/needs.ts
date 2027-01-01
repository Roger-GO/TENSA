/**
 * What an analysis waits for, between the server's list of places and the form that fills
 * them in: the places as tables with a row for each element, a value as it is typed, and a
 * block of cells pasted from a spreadsheet.
 */
import type { AnalysisMissing, FillPlace, FillValue } from '@/api/analysisTypes';

/** What was typed, by `placeId`. A choice is kept as the text of its value. */
export type FillDrafts = Readonly<Record<string, string>>;

export function placeId(place: Pick<FillPlace, 'key' | 'field'>): string {
  return `${place.key}|${place.field}`;
}

export interface NeedColumn {
  field: string;
  label: string;
  unit: string;
}

export interface NeedRow {
  key: string;
  name: string;
  /** By field. A row has none for what its element has already. */
  places: ReadonlyMap<string, FillPlace>;
}

/** The elements of one kind that lack a value, with a column for each field. */
export interface NeedTable {
  kind: FillPlace['kind'];
  columns: NeedColumn[];
  rows: NeedRow[];
}

const KIND_HEADING: Readonly<Record<FillPlace['kind'], string>> = {
  system: 'System',
  bus: 'Bus',
  line: 'Line',
  transformer: 'Transformer',
  generator: 'Generator',
  load: 'Load',
};

export function kindHeading(kind: FillPlace['kind']): string {
  return KIND_HEADING[kind];
}

/** The places as tables, one for each kind of element, in the order the server gives them. */
export function tablesOf(places: readonly FillPlace[]): NeedTable[] {
  const tables = new Map<string, NeedTable>();
  const rows = new Map<string, { places: Map<string, FillPlace> }>();
  for (const place of places) {
    let table = tables.get(place.kind);
    if (table === undefined) {
      table = { kind: place.kind, columns: [], rows: [] };
      tables.set(place.kind, table);
    }
    if (!table.columns.some((column) => column.field === place.field)) {
      table.columns.push({ field: place.field, label: place.label, unit: place.unit });
    }
    let row = rows.get(place.key);
    if (row === undefined) {
      row = { places: new Map() };
      rows.set(place.key, row);
      table.rows.push({ key: place.key, name: place.name, places: row.places });
    }
    row.places.set(place.field, place);
  }
  return [...tables.values()];
}

/** The places of several needs, each once: two needs can wait for one value. */
export function placesOnce(needs: readonly AnalysisMissing[]): FillPlace[] {
  const found = new Map<string, FillPlace>();
  for (const need of needs) {
    for (const place of need.places) {
      if (!found.has(placeId(place))) found.set(placeId(place), place);
    }
  }
  return [...found.values()];
}

/** A typed value as it is sent, or why it cannot be. Nothing typed is neither. */
export function readPlace(
  place: FillPlace,
  text: string | undefined,
): { value?: FillValue; error?: string } {
  const typed = text?.trim() ?? '';
  if (typed === '') return {};
  if (place.choice !== null) return { value: place.choice.value };
  const value = Number(typed);
  return Number.isFinite(value) ? { value } : { error: 'Enter a number.' };
}

/** What is typed for `places`, as the fill request takes it, with the cells that cannot go. */
export function readFill(
  places: readonly FillPlace[],
  drafts: FillDrafts,
): {
  values: Record<string, Record<string, FillValue>>;
  count: number;
  errors: Record<string, string>;
} {
  const values: Record<string, Record<string, FillValue>> = {};
  const errors: Record<string, string> = {};
  let count = 0;
  for (const place of places) {
    const { value, error } = readPlace(place, drafts[placeId(place)]);
    if (error !== undefined) errors[placeId(place)] = error;
    if (value === undefined) continue;
    (values[place.key] ??= {})[place.field] = value;
    count += 1;
  }
  return { values, count, errors };
}

/** The value of a suggestion as the field shows it. */
export function suggestedText(place: FillPlace): string | null {
  return place.suggestion === null ? null : String(place.suggestion.value);
}

/** One source of suggestions of a column, with the places it is for. */
export interface SuggestionGroup {
  label: string;
  source: string;
  places: FillPlace[];
}

/** The suggestions of a table that are not taken yet, by column and by where they come from. */
export function suggestionGroups(table: NeedTable, drafts: FillDrafts): SuggestionGroup[] {
  const groups = new Map<string, SuggestionGroup>();
  for (const column of table.columns) {
    for (const row of table.rows) {
      const place = row.places.get(column.field);
      if (place?.suggestion == null || (drafts[placeId(place)] ?? '').trim() !== '') continue;
      const id = `${column.field}|${place.suggestion.source}`;
      const group = groups.get(id);
      if (group === undefined) {
        groups.set(id, { label: column.label, source: place.suggestion.source, places: [place] });
      } else {
        group.places.push(place);
      }
    }
  }
  return [...groups.values()];
}

/** The places of several needs that have a suggestion nobody took or typed over. */
export function openSuggestions(
  needs: readonly AnalysisMissing[],
  drafts: FillDrafts,
): FillPlace[] {
  return placesOnce(needs).filter(
    (place) => place.suggestion !== null && (drafts[placeId(place)] ?? '').trim() === '',
  );
}

/** The drafts that take the suggestion of each of `places`. */
export function takeSuggestions(places: readonly FillPlace[]): Record<string, string> {
  return Object.fromEntries(
    places.flatMap((place) => {
      const text = suggestedText(place);
      return text === null ? [] : [[placeId(place), text]];
    }),
  );
}

/** `text` in every number of a column. */
export function textForAll(table: NeedTable, field: string, text: string): Record<string, string> {
  return Object.fromEntries(
    table.rows.flatMap((row) => {
      const place = row.places.get(field);
      return place === undefined || place.choice !== null ? [] : [[placeId(place), text]];
    }),
  );
}

export interface Pasted {
  drafts: Record<string, string>;
  /** Cells with something in them that had no place: past the table, or where the case has a value. */
  left: number;
}

/**
 * Cells copied from a spreadsheet (tabs between columns, a line for each row), put in the
 * table from the cell at `row` and `column` on. An empty cell leaves what is there.
 */
export function pasteInto(table: NeedTable, row: number, column: number, text: string): Pasted {
  const drafts: Record<string, string> = {};
  let left = 0;
  text
    .replace(/\r\n?/g, '\n')
    .split('\n')
    .forEach((line, down) =>
      line.split('\t').forEach((cell, across) => {
        const typed = cell.trim();
        if (typed === '') return;
        const field = table.columns[column + across]?.field;
        const place = field === undefined ? undefined : table.rows[row + down]?.places.get(field);
        if (place === undefined || place.choice !== null) left += 1;
        else drafts[placeId(place)] = typed;
      }),
    );
  return { drafts, left };
}

/** Whether a paste is a block of cells, and not one value that goes in the field it is in. */
export function isBlock(text: string): boolean {
  return /[\t\n\r]/.test(text.replace(/[\r\n]+$/, ''));
}

/** `1 value`, `6 values`. */
export function valueCount(count: number): string {
  return `${count} ${count === 1 ? 'value' : 'values'}`;
}
