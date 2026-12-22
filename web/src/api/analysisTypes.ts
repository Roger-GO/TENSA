/**
 * The shapes of the analyses and export routes, as section 5, 6 and 8 of
 * `design/multiengine/analyses.md` define them.
 */
import type { components } from '@/api/generated';
import type { CompareResponse } from '@/api/queries/compare';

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
}

/** A table of a study's answer; `by` names the columns that tell its rows apart. */
export interface StudyTable {
  name: string;
  label: string;
  by: string[];
  columns: StudyColumn[];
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

/** One thing an analysis can be asked; its field in the form is drawn from it. */
export interface AnalysisOption {
  name: string;
  label: string;
  kind: OptionKind;
  unit: string;
  default: unknown;
  /** True for data the case cannot give: the analysis does not run without it. */
  required: boolean;
  minimum: number | null;
  maximum: number | null;
  choices: string[];
  help: string;
  /** The columns of a `rows` option. */
  columns: StudyColumn[];
}

export interface AnalysisEngine {
  engine: string;
  available: boolean;
  /** Why the engine cannot run here, with the command that installs it. */
  reason: string | null;
  /** What this engine alone can be asked, for example its solution method. */
  options: AnalysisOption[];
}

/** Something the case lacks for an analysis, and how to add it. */
export interface AnalysisMissing {
  need: string;
  detail: string;
}

export interface AnalysisReadiness {
  routine: AnalysisRoutine;
  label: string;
  /** The heading the analysis is listed under. */
  group: string;
  description: string;
  /** Whether its answer is a `StudyAnswer`, in `document.tables.study`. */
  study: boolean;
  ready: boolean;
  missing: AnalysisMissing[];
  /** Whether the results of two engines are compared. */
  comparable: boolean;
  options: AnalysisOption[];
  engines: AnalysisEngine[];
  summary: StudyColumn[];
  tables: StudyTable[];
  curves: StudyCurves[];
}

export interface AnalysesResponse {
  analyses: AnalysisReadiness[];
}

export interface RunAnalysisRequest {
  routine: AnalysisRoutine;
  engines: string[];
  options: Record<string, unknown>;
  /** By engine: the options only that engine takes. */
  engine_options: Record<string, Record<string, unknown>>;
  load_model: 'impedance' | 'power' | null;
  /** Null: what acts in the open case. A list, also an empty one: all that acts. */
  disturbances: Record<string, unknown>[] | null;
  tolerances: Record<string, unknown>;
}

export interface OpfTable {
  status: string;
  objective_usd_h: number | null;
  network_model: string;
  generators: { key: string; p_mw: number | null; q_mvar: number | null }[];
  buses: {
    key: string;
    v_pu: number | null;
    angle_rad: number | null;
    price_usd_mwh: number | null;
  }[];
  branches: { key: string; p_from_mw: number | null; loading_pct: number | null }[];
}

export interface ShortCircuitTable {
  fault_type: string;
  method: string;
  prefault: string;
  buses: { key: string; ik_ka: number | null; sk_mva: number | null }[];
}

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
  }[];
  only: { reference: string[]; other: string[] };
  disagreements: { quantity: string; at: string; reference: StudyValue; other: StudyValue }[];
}

type BaseDocument = components['schemas']['ResultsDocument'];

/** A results document with the tables of every analysis. */
export type AnalysisDocument = Omit<BaseDocument, 'tables'> & {
  tables: BaseDocument['tables'] & {
    opf?: OpfTable | null;
    short_circuit?: ShortCircuitTable | null;
    matrix?: unknown;
    study?: StudyAnswer | null;
  };
};

export interface AnalysisProblem {
  status?: number;
  category?: string;
  detail: string;
  recovery?: unknown;
}

export interface AnalysisOutcome {
  engine: string;
  ran: boolean;
  seconds: number;
  document: AnalysisDocument | null;
  problem: AnalysisProblem | null;
  notes: string[];
}

/** One outcome held against the first that ran; `engine` is the outcome's. */
/** `engine`'s results document compared with the first engine's. */
export type DocumentComparison = CompareResponse & { engine: string; study?: null };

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
  comparisons: AnalysisComparison[];
}

export interface ExportFormat {
  format: string;
  label: string;
  extensions: string[];
  read_by: string[];
  available: boolean;
  reason: string | null;
  keeps: string[];
  leaves_out: string[];
}

export interface ExportFormatsResponse {
  formats: ExportFormat[];
}

export interface ExportCaseRequest {
  format: string;
  filename: string;
  overwrite: boolean;
}

export interface ExportCaseResponse {
  files: string[];
  notes: string[];
}
