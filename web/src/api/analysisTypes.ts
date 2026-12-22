/**
 * The shapes of the analyses and export routes, as section 5, 6 and 8 of
 * `design/multiengine/analyses.md` define them.
 */
import type { components } from '@/api/generated';
import type { CompareResponse } from '@/api/queries/compare';

/** The analyses TENSA knows, in the order the server lists them. */
export type AnalysisRoutine =
  | 'pflow'
  | 'dcpf'
  | 'eig'
  | 'tds'
  | 'opf'
  | 'short_circuit'
  | 'matrices'
  | 'cpf'
  | 'se'
  | 'uc'
  | 'sim';

export interface AnalysisEngine {
  engine: string;
  available: boolean;
  /** Why the engine cannot run here, with the command that installs it. */
  reason: string | null;
}

/** Something the case lacks for an analysis, and how to add it. */
export interface AnalysisMissing {
  need: string;
  detail: string;
}

export interface AnalysisReadiness {
  routine: AnalysisRoutine;
  label: string;
  ready: boolean;
  missing: AnalysisMissing[];
  /** Whether the results of two engines are compared. */
  comparable: boolean;
  engines: AnalysisEngine[];
}

export interface AnalysesResponse {
  analyses: AnalysisReadiness[];
}

export interface RunAnalysisRequest {
  routine: AnalysisRoutine;
  engines: string[];
  options: Record<string, unknown>;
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

type BaseDocument = components['schemas']['ResultsDocument'];

/** A results document with the tables of every analysis. */
export type AnalysisDocument = Omit<BaseDocument, 'tables'> & {
  tables: BaseDocument['tables'] & {
    opf?: OpfTable | null;
    short_circuit?: ShortCircuitTable | null;
    matrix?: unknown;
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
export type AnalysisComparison = CompareResponse & { engine: string };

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
