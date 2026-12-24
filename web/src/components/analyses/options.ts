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
  StudyColumn,
} from '@/api/analysisTypes';

/** One row of a `rows` option as it is typed, by column name. */
export type RowDraft = Record<string, string | boolean>;

/** An option as the form keeps it; undefined while it is as it came. */
export type OptionDraft = string | boolean | readonly string[] | readonly RowDraft[];

export type OptionDrafts = Readonly<Record<string, OptionDraft | undefined>>;

export interface ReadOption {
  /** Undefined when there is nothing to send. */
  value?: unknown;
  error?: string;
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
      if (text === '') continue;
      if (column.kind === 'number') {
        const number = Number(text);
        if (!Number.isFinite(number)) {
          return { error: `Row ${index + 1}: ${column.label} must be a number.` };
        }
        value[column.name] = number;
      } else {
        value[column.name] = text;
      }
    }
    if (Object.keys(value).length === 0) continue;
    const absent = option.columns.find((column) => column.required && !(column.name in value));
    if (absent !== undefined) return { error: `Row ${index + 1} needs ${absent.label}.` };
    values.push(value);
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
    return { error: 'The case does not have this, so it has to be given.' };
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
}

export function readOptions(options: readonly AnalysisOption[], drafts: OptionDrafts): ReadOptions {
  const values: Record<string, unknown> = {};
  const errors: Record<string, string> = {};
  for (const option of options) {
    const read = readOption(option, drafts[option.name]);
    if (read.error !== undefined) errors[option.name] = read.error;
    else if (read.value !== undefined) values[option.name] = read.value;
  }
  return { values, errors };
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
export function pastedRows(text: string, columns: readonly StudyColumn[]): RowDraft[] {
  return text
    .split(/\r?\n/)
    .filter((line) => line.trim() !== '')
    .map((line) => {
      const cells = line.includes('\t') ? line.split('\t') : line.split(/[,;]/);
      return Object.fromEntries(
        columns.map((column, index) => {
          const cell = (cells[index] ?? '').trim();
          return [column.name, column.kind === 'flag' ? /^(1|true|yes|on)$/i.test(cell) : cell];
        }),
      );
    });
}

/** `machine-impedance` as it is read: machine impedance. */
export function needLabel(need: string): string {
  return need.replaceAll('-', ' ');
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
  const needs = analysis.missing.map((entry) => needLabel(entry.need));
  return needs.length === 0 ? 'Not ready' : `Needs ${needs.join(', ')}`;
}

/** The command that installs an engine, out of the sentence that says it is missing. */
export function installCommandIn(reason: string): string | null {
  return /pip install (?:"[^"]+"|'[^']+'|[^\s).,;]+)/.exec(reason)?.[0] ?? null;
}

/** The engines an analysis starts on: the ones chosen last, or the open session's. */
export function startingEngines(
  engines: readonly AnalysisEngine[],
  remembered: readonly string[] | undefined,
  sessionEngine: string | null,
): string[] {
  const available = engines.filter((entry) => entry.available).map((entry) => entry.engine);
  const kept = (remembered ?? []).filter((engine) => available.includes(engine));
  if (remembered !== undefined && (kept.length > 0 || remembered.length === 0)) return kept;
  if (sessionEngine !== null && available.includes(sessionEngine)) return [sessionEngine];
  return available.slice(0, 1);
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
