/**
 * What an analysis is asked, between the form and the request.
 *
 * The server lists the options of every analysis with their kinds, limits and
 * defaults, and the form is drawn from that list, so nothing here knows an
 * analysis or an option by name. The form keeps a draft of each option as it is
 * typed; `readOption` turns a draft into the value the request carries, or says
 * in a sentence why it cannot.
 *
 * An option left as it came is not sent: the server fills its default in, or
 * the engine's own where it has none.
 */
import type {
  AnalysisEngine,
  AnalysisOption,
  AnalysisReadiness,
  OptionColumn,
} from '@/api/analysisTypes';

/** One row of a `rows` option as it is typed, by column name. */
export type RowDraft = Record<string, string | boolean>;

/** An option as the form keeps it; undefined while it is as it came. */
export type OptionDraft = string | boolean | readonly string[] | readonly RowDraft[];

export type OptionDrafts = Readonly<Record<string, OptionDraft | undefined>>;

/** The cell of a `rows` option that cannot be sent, by its place and its column. */
export interface CellProblem {
  row: number;
  column: string;
}

export interface ReadOption {
  /** Undefined when there is nothing to send. */
  value?: unknown;
  error?: string;
  cell?: CellProblem;
}

/** A number as a form shows it: 1/120 as 0.0083333, not with sixteen digits. */
export function shortNumber(value: number): string {
  return String(Number(value.toPrecision(5)));
}

/** ' (pu)' after a label; '1' is a plain number and '' is none. */
export function unitSuffix(unit: string): string {
  return unit === '' || unit === '1' ? '' : ` (${unit})`;
}

function numberProblem(option: AnalysisOption, value: number): string | null {
  if (!Number.isFinite(value)) return 'Enter a number.';
  if (option.kind === 'integer' && !Number.isInteger(value)) return 'Enter a whole number.';
  if (option.minimum !== null && value < option.minimum) {
    return `Must be ${shortNumber(option.minimum)} or more.`;
  }
  if (option.maximum !== null && value > option.maximum) {
    return `Must be ${shortNumber(option.maximum)} or less.`;
  }
  return null;
}

/** The numbers of a list that was typed or pasted: commas, spaces, tabs or new lines between. */
export function splitNumbers(text: string): string[] {
  return text.split(/[\s,;]+/).filter((part) => part !== '');
}

/** Whether nothing was typed in a row, which is then left out of the request. */
function isBlank(row: RowDraft): boolean {
  return Object.values(row).every((cell) => typeof cell !== 'string' || cell.trim() === '');
}

/** A new row with the usual value in each column that has one. */
export function typicalRow(columns: readonly OptionColumn[]): RowDraft {
  return draftOfRow(
    columns,
    Object.fromEntries(columns.map((column) => [column.name, column.typical ?? null])),
  );
}

/** A row the server sent, as it is typed. */
export function draftOfRow(
  columns: readonly OptionColumn[],
  row: Readonly<Record<string, unknown>>,
): RowDraft {
  return Object.fromEntries(
    columns.flatMap((column) => {
      const value = row[column.name];
      if (value === null || value === undefined) return [];
      return [[column.name, typeof value === 'boolean' ? value : String(value)]];
    }),
  );
}

/** The usual value of an option as it is typed, or null where it has none. */
export function typicalDraft(option: AnalysisOption): string | null {
  return typeof option.typical === 'number' || typeof option.typical === 'string'
    ? String(option.typical)
    : null;
}

/**
 * The options as they stand with what was filled in: one that a choice of another needs
 * (`required_with`) is required while that choice is made.
 */
export function asFilled(
  options: readonly AnalysisOption[],
  drafts: OptionDrafts,
): readonly AnalysisOption[] {
  return options.map((option) => {
    const needs = option.required_with;
    if (needs === null || needs === undefined || option.required) return option;
    const other = options.find((entry) => entry.name === needs.option);
    const choice = drafts[needs.option] ?? other?.default;
    return needs.values.includes(String(choice)) ? { ...option, required: true } : option;
  });
}

/** The required options nothing was given for that have a usual value, with it filled in. */
export function withTypical(
  options: readonly AnalysisOption[],
  drafts: OptionDrafts,
): { drafts: Record<string, OptionDraft | undefined>; filled: number } {
  const next = { ...drafts };
  let filled = 0;
  for (const option of options) {
    const usual = typicalDraft(option);
    if (!option.required || usual === null || drafts[option.name] !== undefined) continue;
    next[option.name] = usual;
    filled += 1;
  }
  return { drafts: next, filled };
}

function readRows(option: AnalysisOption, rows: readonly RowDraft[]): ReadOption {
  const values: Record<string, unknown>[] = [];
  for (const [index, row] of rows.entries()) {
    const value: Record<string, unknown> = {};
    for (const column of option.columns) {
      const cell = row[column.name];
      if (column.kind === 'flag') {
        value[column.name] = cell === true;
        continue;
      }
      const text = typeof cell === 'string' ? cell.trim() : '';
      const at = { row: index, column: column.name };
      if (text === '') {
        if (column.required && !isBlank(row)) {
          return { error: `Row ${index + 1}: ${column.label} has to be given.`, cell: at };
        }
        continue;
      }
      if (column.choices.length > 0 && !column.choices.includes(text)) {
        const choices = column.choices.map((choice) => column.choice_labels[choice] ?? choice);
        return {
          error: `Row ${index + 1}: ${column.label} is one of ${choices.join('; ')}.`,
          cell: at,
        };
      }
      if (column.kind === 'number') {
        const number = Number(text);
        if (!Number.isFinite(number)) {
          return { error: `Row ${index + 1}: ${column.label} must be a number.`, cell: at };
        }
        value[column.name] = number;
      } else {
        value[column.name] = text;
      }
    }
    if (Object.keys(value).length > 0) values.push(value);
  }
  return values.length === 0 ? {} : { value: values };
}

/** The value of one draft, read by the kind of its option alone. */
export function readOption(option: AnalysisOption, draft: OptionDraft | undefined): ReadOption {
  const read = readDraft(option, draft);
  if (
    read.value === undefined &&
    read.error === undefined &&
    option.required &&
    (option.default === null || option.default === undefined)
  ) {
    return { error: `${option.label} has to be given.` };
  }
  return read;
}

function readDraft(option: AnalysisOption, draft: OptionDraft | undefined): ReadOption {
  if (draft === undefined) return {};
  if (typeof draft === 'boolean') return { value: draft };
  if (typeof draft !== 'string') {
    if (option.kind === 'rows') return readRows(option, draft as readonly RowDraft[]);
    return draft.length === 0 ? {} : { value: [...draft] };
  }
  const text = draft.trim();
  if (text === '') return {};
  if (option.kind === 'number' || option.kind === 'integer') {
    const value = Number(text);
    const problem = numberProblem(option, value);
    return problem === null ? { value } : { error: problem };
  }
  if (option.kind === 'numbers') {
    const values: number[] = [];
    for (const [index, part] of splitNumbers(text).entries()) {
      const value = Number(part);
      const problem = numberProblem(option, value);
      if (problem !== null) return { error: `Value ${index + 1} ("${part}"): ${problem}` };
      values.push(value);
    }
    return { value: values };
  }
  return { value: text };
}

export interface ReadOptions {
  values: Record<string, unknown>;
  errors: Record<string, string>;
  /** The cell at fault of an option of rows, by the option's name. */
  cells: Record<string, CellProblem>;
}

export function readOptions(options: readonly AnalysisOption[], drafts: OptionDrafts): ReadOptions {
  const values: Record<string, unknown> = {};
  const errors: Record<string, string> = {};
  const cells: Record<string, CellProblem> = {};
  for (const option of options) {
    const read = readOption(option, drafts[option.name]);
    if (read.cell !== undefined) cells[option.name] = read.cell;
    if (read.error !== undefined) errors[option.name] = read.error;
    else if (read.value !== undefined) values[option.name] = read.value;
  }
  return { values, errors, cells };
}

/** Of the engines, those that do not have a choice of an option they share. */
export function enginesWithout(
  engines: readonly AnalysisEngine[],
  option: AnalysisOption,
  choice: string,
): string[] {
  return engines
    .filter((entry) => !(entry.choices?.[option.name] ?? [choice]).includes(choice))
    .map((entry) => entry.engine);
}

/** The options whose choice, picked or as it came, one of the engines does not have. */
export function choiceProblems(
  options: readonly AnalysisOption[],
  drafts: OptionDrafts,
  engines: readonly AnalysisEngine[],
  engineName: (engine: string) => string,
): Record<string, string> {
  return Object.fromEntries(
    options.flatMap((option) => {
      const choice = drafts[option.name] ?? option.default;
      if (option.kind !== 'choice' || typeof choice !== 'string') return [];
      const without = enginesWithout(engines, option, choice);
      return without.length === 0
        ? []
        : [[option.name, `Not in ${without.map(engineName).join(' or ')}. Choose another.`]];
    }),
  );
}

/** Rows pasted from a spreadsheet: a line each, the cells in the order of the columns. */
export function pastedRows(text: string, columns: readonly OptionColumn[]): RowDraft[] {
  return text
    .split(/\r?\n/)
    .filter((line) => line.trim() !== '')
    .map((line) => {
      const cells = line.includes('\t') ? line.split('\t') : line.split(/[,;]/);
      return Object.fromEntries(
        columns.map((column, index) => {
          const typed = (cells[index] ?? '').trim();
          // A choice can be pasted as the form shows it.
          const cell =
            column.choices.find(
              (choice) => column.choice_labels[choice]?.toLowerCase() === typed.toLowerCase(),
            ) ?? typed;
          return [column.name, column.kind === 'flag' ? /^(1|true|yes|on)$/i.test(cell) : cell];
        }),
      );
    });
}

/** `machine-impedance` as it is read: machine impedance. The group `dynamics` is of models. */
export function needLabel(need: string): string {
  return need === 'dynamics' ? 'dynamic models' : need.replaceAll('-', ' ');
}

/** Whether the case is ready for an analysis and an engine here can run it. */
export function canRun(analysis: AnalysisReadiness): boolean {
  return analysis.ready && analysis.engines.some((entry) => entry.available);
}

/**
 * Whether an engine runs an analysis in the open session alone: it can be chosen
 * (`withSessionEngine`), and the reason the server gave is why it cannot be run
 * beside another engine.
 */
export function onlyInSession(entry: AnalysisEngine): boolean {
  return entry.available && entry.reason !== null;
}

/** Whether an analysis can run now, in a few words. */
export function readinessText(analysis: AnalysisReadiness): string {
  if (!analysis.engines.some((entry) => entry.available)) return 'Not available';
  if (analysis.ready) return 'Ready';
  const values = analysis.missing.reduce((sum, entry) => sum + entry.values, 0);
  if (values > 0) return `Needs ${values} ${values === 1 ? 'value' : 'values'}`;
  const needs = analysis.missing.map((entry) => needLabel(entry.need));
  return needs.length === 0 ? 'Not ready' : `Needs ${needs.join(', ')}`;
}

/** The command that installs an engine, out of the sentence that says it is missing. */
export function installCommandIn(reason: string): string | null {
  return /pip install (?:"[^"]+"|'[^']+'|[^\s).,;]+)/.exec(reason)?.[0] ?? null;
}

/**
 * What each engine of an analysis needs that the case does not have and the other engines do
 * without, in the server's words. One that is needed only with an option is not among them.
 */
export function unmetNeeds(analysis: AnalysisReadiness): Map<string, string> {
  const needs = new Map<string, string>();
  for (const need of analysis.conditional) {
    if (need.when !== '') continue;
    for (const engine of need.engines) if (!needs.has(engine)) needs.set(engine, need.detail);
  }
  return needs;
}

/** The engines chosen on another case, without those that wait for something in this one. */
export function withoutWaiting(
  chosen: readonly string[] | undefined,
  waiting: ReadonlyMap<string, string>,
): readonly string[] | undefined {
  const able = chosen?.filter((engine) => !waiting.has(engine));
  return able?.length === 0 && chosen?.length !== 0 ? undefined : able;
}

/**
 * The engines an analysis starts on: the ones chosen last, the open session's, or one
 * that has been started, and one that is slow to start (`slow`) only where no other has
 * the analysis. One that waits for something the case lacks (`waiting`) is taken only where
 * they all do.
 */
export function startingEngines(
  engines: readonly AnalysisEngine[],
  remembered: readonly string[] | undefined,
  sessionEngine: string | null,
  started: readonly string[] = [],
  slow: readonly string[] = [],
  waiting: ReadonlyMap<string, string> = new Map(),
): string[] {
  const available = engines.filter((entry) => entry.available).map((entry) => entry.engine);
  const kept = (remembered ?? []).filter((engine) => available.includes(engine));
  if (remembered !== undefined && (kept.length > 0 || remembered.length === 0)) return kept;
  const able = available.filter((engine) => !waiting.has(engine));
  const from = able.length > 0 ? able : available;
  if (sessionEngine !== null && from.includes(sessionEngine)) return [sessionEngine];
  const next =
    from.find((engine) => started.includes(engine)) ??
    from.find((engine) => !slow.includes(engine)) ??
    from[0];
  return next === undefined ? [] : [next];
}

/** The analyses under their groups, in the server's order, that hold every word typed. */
export function groupedAnalyses(
  analyses: readonly AnalysisReadiness[],
  search: string,
  engineName: (engine: string) => string,
): { group: string; analyses: AnalysisReadiness[] }[] {
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  const groups = new Map<string, AnalysisReadiness[]>();
  for (const analysis of analyses) {
    const text = [
      analysis.label,
      analysis.group,
      analysis.description,
      analysis.routine,
      ...analysis.engines.map((entry) => engineName(entry.engine)),
    ]
      .join(' ')
      .toLowerCase();
    if (!words.every((word) => text.includes(word))) continue;
    const list = groups.get(analysis.group);
    if (list === undefined) groups.set(analysis.group, [analysis]);
    else list.push(analysis);
  }
  return [...groups].map(([group, list]) => ({ group, analyses: list }));
}

/** How well a label answers what was typed: 0 is the label itself, and more is worse. */
function distance(label: string, typed: string): number {
  if (label === typed) return 0;
  if (label.startsWith(typed)) return 1;
  if (label.split(/[^\p{L}\p{N}]+/u).includes(typed)) return 2;
  if (label.includes(typed)) return 3;
  return typed.split(' ').every((word) => label.includes(word)) ? 4 : 5;
}

/**
 * The analysis a search is most likely for, among those it found: the one of that name before
 * one whose name begins with it, and one that only mentions it last. The first of equals, and
 * none for an empty search.
 */
export function bestMatch(
  found: readonly AnalysisReadiness[],
  search: string,
): AnalysisReadiness | undefined {
  const typed = search.toLowerCase().trim().split(/\s+/).join(' ');
  if (typed === '') return undefined;
  let best: { analysis: AnalysisReadiness; away: number } | undefined;
  for (const analysis of found) {
    const away = distance(analysis.label.toLowerCase(), typed);
    if (best === undefined || away < best.away) best = { analysis, away };
  }
  return best?.analysis;
}
