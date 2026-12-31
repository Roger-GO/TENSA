/**
 * Analyses as `GET /sessions/{id}/analyses` lists them, answers as the engines give
 * them, and a small case with keys. The rows are those of the server's table
 * (`engines/routines.py`), cut to what a test needs.
 */
import type {
  AnalysisEngine,
  AnalysisOption,
  AnalysisReadiness,
  OptionColumn,
  StudyAnswer,
  StudyColumn,
} from '@/api/analysisTypes';
import type { TopologyEntry, TopologySummary } from '@/api/types';
import { modelGroup } from './modelGroup';

export function option(
  name: string,
  label: string,
  kind: AnalysisOption['kind'],
  more: Partial<AnalysisOption> = {},
): AnalysisOption {
  return {
    name,
    label,
    kind,
    unit: '',
    default: null,
    required: false,
    minimum: null,
    maximum: null,
    choices: [],
    help: '',
    columns: [],
    elements: [],
    step_minutes: null,
    typical: null,
    choice_labels: {},
    case_choices: [],
    from_case: '',
    required_with: null,
    rows_of: [],
    ...more,
  };
}

export function column(
  name: string,
  label: string,
  kind: StudyColumn['kind'] = 'number',
  unit = '',
): StudyColumn {
  return { name, label, kind, unit };
}

/** A column of the rows an option takes. */
export function cell(
  name: string,
  label: string,
  kind: OptionColumn['kind'] = 'number',
  more: Partial<OptionColumn> = {},
): OptionColumn {
  return {
    name,
    label,
    kind,
    unit: '',
    required: true,
    choices: [],
    elements: [],
    choice_labels: {},
    typical: null,
    help: '',
    ...more,
  };
}

export function engineOf(engine: string, more: Partial<AnalysisEngine> = {}): AnalysisEngine {
  return { engine, available: true, reason: null, options: [], choices: {}, ...more };
}

const VERAGRID_MISSING = 'VeraGrid is not installed (pip install "tensa[veragrid]").';

export function analysis(
  routine: string,
  label: string,
  group: string,
  engines: AnalysisEngine[],
  more: Partial<AnalysisReadiness> = {},
): AnalysisReadiness {
  return {
    routine,
    label,
    group,
    description: `${label} of the case.`,
    study: true,
    ready: true,
    missing: [],
    conditional: [],
    assumed: [],
    comparable: true,
    options: [],
    takes: [],
    result: '',
    engines,
    summary: [],
    tables: [],
    curves: [],
    ...more,
  };
}

export const PFLOW = analysis(
  'pflow',
  'Power flow',
  'Power flow',
  [
    engineOf('andes'),
    engineOf('pandapower', {
      options: [
        option('algorithm', 'Algorithm', 'choice', {
          default: 'nr',
          choices: ['nr', 'iwamoto_nr'],
        }),
      ],
    }),
    engineOf('veragrid', { available: false, reason: VERAGRID_MISSING }),
  ],
  {
    study: false,
    options: [
      option('tolerance', 'Tolerance', 'number', { unit: 'pu', default: 1e-6, minimum: 0 }),
      option('max_iterations', 'Most iterations', 'integer', { default: 25, minimum: 1 }),
      option('enforce_q_limits', 'Hold reactive limits', 'flag', { default: false }),
    ],
  },
);

export const TDS = analysis(
  'tds',
  'Time domain',
  'Dynamics',
  [engineOf('andes'), engineOf('sienna')],
  {
    study: false,
    takes: ['load_model', 'disturbances'],
    options: [
      option('tf', 'End time', 'number', { unit: 's', default: 10, minimum: 0 }),
      option('h', 'Step', 'number', { unit: 's', default: 1 / 120, minimum: 0 }),
    ],
  },
);

export const CONTINGENCY = analysis(
  'contingency',
  'Contingency analysis',
  'Security',
  [engineOf('sienna'), engineOf('pandapower')],
  {
    options: [
      option('outages', 'Elements to take out', 'keys', {
        help: 'Branches and generators. Left out, every branch in service.',
      }),
      option('method', 'Network model', 'choice', { default: 'dc', choices: ['dc', 'ac'] }),
      option('loading_limit_pct', 'Loading limit', 'number', {
        unit: '%',
        default: 100,
        minimum: 1,
      }),
    ],
    summary: [
      column('studied', 'Outages studied', 'number', '1'),
      column('with_violations', 'Outages past a limit', 'number', '1'),
      column('worst_key', 'Worst outage', 'key'),
      column('secure', 'Secure', 'flag'),
    ],
    tables: [
      {
        name: 'outages',
        label: 'Outages',
        by: ['key'],
        columns: [
          column('key', 'Taken out', 'key'),
          column('solved', 'Solved', 'flag'),
          column('max_loading_pct', 'Highest loading', 'number', '%'),
          column('max_loading_key', 'On', 'key'),
          column('v_min_pu', 'Lowest voltage', 'number', 'pu'),
        ],
      },
    ],
  },
);

export const CPF = analysis(
  'cpf',
  'Continuation power flow',
  'Voltage stability',
  [engineOf('andes'), engineOf('veragrid')],
  {
    summary: [column('max_loading', 'Highest loading factor', 'number', '1')],
    curves: [
      {
        name: 'voltage',
        label: 'Voltage against loading',
        x: 'Loading factor',
        x_unit: '1',
        unit: 'pu',
      },
    ],
  },
);

export const THREE_PHASE = analysis(
  'pflow_3ph',
  'Three-phase power flow',
  'Power flow',
  [engineOf('pandapower')],
  {
    options: [
      option('load_shares', 'Load by phase', 'rows', {
        required: true,
        help: 'The part of a load on each phase. A load not listed is balanced.',
        columns: [
          cell('key', 'Load', 'key', { elements: ['load'] }),
          cell('a', 'Phase a'),
          cell('b', 'Phase b'),
          cell('c', 'Phase c'),
        ],
      }),
    ],
  },
);

export const PROTECTION = analysis(
  'protection',
  'Overcurrent protection',
  'Protection',
  [engineOf('pandapower')],
  {
    options: [
      option('relays', 'Relays', 'rows', {
        required: true,
        columns: [
          cell('key', 'Branch', 'key', { elements: ['line', 'transformer'] }),
          cell('end', 'Branch end', 'text', { choices: ['from', 'to'] }),
        ],
      }),
    ],
  },
);

export const SERIES = analysis(
  'pflow_series',
  'Power flow over time',
  'Power flow',
  [engineOf('pandapower')],
  {
    options: [
      option('load_scale', 'Load at each step', 'numbers', { required: true, minimum: 0 }),
      option('step_min', 'Step length', 'number', { unit: 'min', default: 60, minimum: 0.01 }),
      option('generation_follows', 'Generators follow the load', 'flag', { default: true }),
    ],
  },
);

export const UNBALANCED = analysis(
  'unbalanced_fault',
  'Unbalanced short circuit',
  'Faults',
  [engineOf('pandapower'), engineOf('veragrid', { available: false, reason: VERAGRID_MISSING })],
  {
    ready: false,
    missing: [
      {
        need: 'machine-impedance',
        id: 'machine-reactance',
        detail: 'Open the case with a dynamic file, or give each generator its reactance.',
        enough: 'one',
        values: 1,
        engines: [],
        when: '',
        settled_by: '',
        count: 2,
        places: [],
      },
    ],
  },
);

export const ANALYSES = [
  PFLOW,
  THREE_PHASE,
  SERIES,
  TDS,
  UNBALANCED,
  CPF,
  CONTINGENCY,
  PROTECTION,
] as const satisfies readonly AnalysisReadiness[];

function entry(
  kind: string,
  idx: string,
  key: string | null,
  params: Record<string, unknown> = {},
  name = idx,
): TopologyEntry {
  return { idx, name, kind, group: modelGroup(kind), key, params } as unknown as TopologyEntry;
}

/** Two generators on a ring of three buses, as ANDES names it. */
export const RING: TopologySummary = {
  state: 'pre-setup',
  buses: [
    entry('Bus', '1', 'bus:1', {}, 'North'),
    entry('Bus', '2', 'bus:2', {}, 'South'),
    entry('Bus', '3', 'bus:3'),
  ],
  lines: [
    entry('Line', 'Line_1', 'branch:1-2-1', { bus1: '1', bus2: '2', u: 1 }),
    entry('Line', 'Line_2', 'branch:2-3-1', { bus1: '2', bus2: '3', u: 1 }),
  ],
  transformers: [entry('Line', 'Line_3', 'branch:1-3-1', { bus1: '1', bus2: '3', u: 1 })],
  generators: [
    entry('Slack', '1', 'gen:1-1', { bus: '1', u: 1 }),
    entry('GENROU', 'GENROU_1', 'gen:1-1/machine', { bus: '1', gen: '1', u: 1 }),
    entry('GENROU', 'GENROU_2', 'gen:2-1/machine', { bus: '2', gen: '2', u: 1 }),
  ],
  loads: [entry('PQ', 'PQ_1', 'load:3-1', { bus: '3', u: 1 })],
  shunts: [],
  controllers: [entry('EXDC2', 'EXDC2_1', 'gen:1-1/exciter', { syn: 'GENROU_1' })],
  events: [],
} as unknown as TopologySummary;

export function answerOf(routine: string, more: Partial<StudyAnswer> = {}): StudyAnswer {
  return {
    routine,
    method: '',
    converged: true,
    status: '',
    summary: {},
    tables: {},
    curves: {},
    notes: [],
    ...more,
  };
}
