/**
 * The shapes of the analyses and export routes, taken from the generated types, so
 * that a change of the server's is a type error here. What the server's schema leaves
 * open (the columns of an answer, a comparison) is as sections 5, 6 and 8 of
 * `design/multiengine/analyses.md` define it.
 */
import type { components } from '@/api/generated';
import type { CompareResponse } from '@/api/queries/compare';

type Schemas = components['schemas'];

/**
 * An analysis by its name on the server. The list, the labels, the options and the columns
 * of the answers all come from the server, so nothing here names an analysis.
 */
export type AnalysisRoutine = string;

export type ColumnKind = 'key' | 'text' | 'number' | 'flag';

/** A column of a table, or a value of a summary. */
export interface StudyColumn {
  name: string;
  label: string;
  kind: ColumnKind;
  /** '' for none, '1' for a plain number. */
  unit: string;
  /** Whether a number above zero, or a flag that is false, is to be seen at a glance. */
  alarm?: boolean;
  /** What an empty value of the column says; '' where it says nothing. */
  none?: string;
}

/** A table of a study's answer; `by` names the columns that tell its rows apart. */
export interface StudyTable {
  name: string;
  label: string;
  by: string[];
  columns: StudyColumn[];
  /** What it means that the table has no rows, for one that lists what was found. */
  empty?: string | null;
}

/** Curves over one axis, a line for each key or name. */
export interface StudyCurves {
  name: string;
  label: string;
  x: string;
  x_unit: string;
  unit: string;
}

export type OptionKind =
  'number' | 'integer' | 'flag' | 'choice' | 'text' | 'key' | 'keys' | 'numbers' | 'rows';

/** A column of the rows an option takes. */
export type OptionColumn = Omit<Schemas['AnalysisCell'], 'kind'> & { kind: ColumnKind };

/** One thing an analysis can be asked; its field in the form is drawn from it. */
export type AnalysisOption = Omit<Schemas['AnalysisOption'], 'kind' | 'columns'> & {
  kind: OptionKind;
  /** The columns of a `rows` option. */
  columns: OptionColumn[];
};

export type AnalysisRowsRequest = Schemas['AnalysisRowsRequest'];
export type AnalysisRowsResponse = Schemas['AnalysisRowsResponse'];

export type AnalysisEngine = Omit<Schemas['AnalysisEngine'], 'options'> & {
  options: AnalysisOption[];
};

/** Something the case lacks for an analysis, and how to add it. */
export type AnalysisMissing = Omit<Schemas['AnalysisMissing'], 'places'> & { places: FillPlace[] };

/** One value of one element that an analysis waits for, and where it goes. */
export type FillPlace = Omit<Schemas['FillPlace'], 'choice'> & {
  choice: Schemas['FillChoice'] | null;
};
export type FillValue = boolean | number | string;
export type FillRequest = Schemas['FillRequest'];
/** What a fill did, with the list of the analyses as it is after it. */
export type FillResponse = Omit<Schemas['FillResponse'], 'readiness'> & {
  readiness: AnalysesResponse;
};

/** An analysis as the server lists it; the answer of a `study` is in `document.tables.study`. */
export type AnalysisReadiness = Omit<
  Schemas['AnalysisListEntry'],
  'options' | 'engines' | 'summary' | 'tables' | 'curves' | 'missing' | 'conditional' | 'assumed'
> & {
  missing: AnalysisMissing[];
  conditional: AnalysisMissing[];
  assumed: AnalysisMissing[];
  options: AnalysisOption[];
  engines: AnalysisEngine[];
  summary: StudyColumn[];
  tables: StudyTable[];
  curves: StudyCurves[];
};

export interface AnalysesResponse {
  analyses: AnalysisReadiness[];
  /** Whether values can be put into the open case, and why not. */
  can_fill: boolean;
  can_fill_reason: string | null;
}

export type Disturbance = Schemas['Disturbance'];

/** Every field is sent. Null `disturbances`: what acts in the open case; a list: all that acts. */
export type RunAnalysisRequest = Required<Schemas['AnalysisRunRequest']>;

export type StudyValue = string | number | boolean | null;

/** What a study answers; its row in `AnalysisReadiness` says what each column is. */
export interface StudyAnswer {
  routine: AnalysisRoutine;
  method: string;
  converged: boolean;
  status: string;
  summary: Record<string, StudyValue>;
  tables: Record<string, Record<string, StudyValue>[]>;
  curves: Record<string, { x: (number | null)[]; lines: Record<string, (number | null)[]> }>;
  notes: string[];
}

/** Two answers of one study: `other` minus `reference`, value by value. */
export interface StudyComparison {
  routine: AnalysisRoutine;
  /** `quantity` is `<table>.<column>`, `summary.<name>` or `curves.<name>`. */
  quantities: {
    quantity: string;
    label: string;
    unit: string;
    largest: number;
    at: string;
    rms: number;
    compared: number;
    /** The largest value either engine has of the quantity. */
    scale: number;
  }[];
  only: { reference: string[]; other: string[] };
  disagreements: { quantity: string; at: string; reference: StudyValue; other: StudyValue }[];
  /** How much of the study both answered, when that is not all of it. */
  covered?: Schemas['CoveredOut'] | null;
  /** Why two answers that are both right differ: what to read before the numbers. */
  notes?: string[];
}

/** A results document with the tables of every analysis. */
export type AnalysisDocument = Omit<Schemas['ResultsDocument'], 'tables'> & {
  tables: Omit<Schemas['ResultsTables'], 'study'> & { study?: StudyAnswer | null };
};

export interface AnalysisProblem {
  status?: number;
  category?: string;
  detail: string;
  recovery?: unknown;
  /**
   * The dynamic models of the case the engine cannot simulate, when that is the problem. `why`
   * is the sentence on a unit whose models the engine has, but not without another beside them.
   */
  unsupported?: { model: string; bus: string; id: string; why?: string }[];
}

export type AnalysisOutcome = Omit<Schemas['AnalysisOutcome'], 'document' | 'problem'> & {
  document: AnalysisDocument | null;
  problem: AnalysisProblem | null;
};

/** `engine`'s results document compared with the first engine's. */
export type DocumentComparison = CompareResponse & {
  engine: string;
  study?: null;
  /** What the two engines model otherwise than each other, or without, in sentences. */
  model_notes?: string[];
};

/** `engine`'s answer to a study compared with the first engine's. */
export interface StudyEngineComparison {
  engine: string;
  study: StudyComparison;
}

export type AnalysisComparison = DocumentComparison | StudyEngineComparison;

export function isDocumentComparison(
  comparison: AnalysisComparison,
): comparison is DocumentComparison {
  return comparison.study === undefined || comparison.study === null;
}

export interface RunAnalysisResponse {
  routine: AnalysisRoutine;
  outcomes: AnalysisOutcome[];
  /** The engines that ran and found no solution, with what each says; in no comparison. */
  unsolved?: { engine: string; status: string }[];
  comparisons: AnalysisComparison[];
}

/** The answers a run that is still going has already. */
export interface AnalysisSoFar extends RunAnalysisResponse {
  /** The engines that have not answered yet. */
  waiting: string[];
}

export type ExportFormat = Schemas['ExportFormatOut'];
export type ExportFormatsResponse = Schemas['ExportFormatsResponse'];
export type ExportCaseRequest = Required<Schemas['ExportCaseRequest']>;
export type ExportCaseResponse = Schemas['ExportCaseResponse'];
