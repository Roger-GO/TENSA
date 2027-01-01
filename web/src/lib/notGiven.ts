/**
 * Which values of an element the case does not give.
 *
 * The topology lists every parameter an engine holds, and an engine holds a value for each:
 * where the case is silent it is the engine's own (0.9 and 1.1 pu for the voltage limits of
 * a bus). The case document of TENSA keeps the two apart, a value that is not given is null
 * there, so what a table or the Inspector shows as the case's is held to it here. Pure: the
 * hook that reads the document is `useNotGiven` in `@/api/queries`.
 */
import type { CaseDocument, ParamValue, TopologyEntry, TopologySummary } from '@/api/types';

/** What a value the case lacks reads as, in every table and in the Inspector. */
export const NOT_GIVEN = 'not given';

/** The words behind it: what stands in for the value where one is needed. */
export function notGivenTitle(standsIn: ParamValue | null | undefined): string {
  return standsIn === null || standsIn === undefined || standsIn === ''
    ? 'The case does not give this value.'
    : `The case does not give this value. ${standsIn} is taken where one is needed.`;
}

/** Whether the case leaves out `param` of the element. */
export type NotGiven = (entry: TopologyEntry, param: string) => boolean;

/** Nothing is known to be left out: before the document is read, and when it cannot be. */
export const ALL_GIVEN: NotGiven = () => false;

type Fields = Readonly<Record<string, unknown>>;

/** The field of the document a parameter of an element of the network is kept in. */
const FIELD_OF: Readonly<Record<string, Readonly<Record<string, string>>>> = {
  buses: { Vn: 'vn_kv', vmin: 'v_min_pu', vmax: 'v_max_pu', area: 'area', zone: 'zone' },
  branches: {
    r: 'r_pu',
    x: 'x_pu',
    b: 'b_pu',
    tap: 'tap',
    phi: 'shift_deg',
    rate_a: 'rate_a_mva',
    rate_b: 'rate_b_mva',
    rate_c: 'rate_c_mva',
  },
  generators: {
    p0: 'p_mw',
    q0: 'q_mvar',
    v0: 'v_set_pu',
    qmin: 'q_min_mvar',
    qmax: 'q_max_mvar',
  },
  loads: { p0: 'p_mw', q0: 'q_mvar' },
  shunts: { g: 'g_mw', b: 'b_mvar' },
};

/** The same for what a generator costs and how it may move, kept in a part of its own. */
const OPERATION_FIELD_OF: Readonly<Record<string, string>> = {
  pmin: 'p_min_mw',
  pmax: 'p_max_mw',
  ramp_up: 'ramp_up_mw_per_min',
  cost_c0: 'cost',
  cost_c1: 'cost',
  cost_c2: 'cost',
  cost_startup: 'cost',
};

function lacks(record: Fields, field: string | undefined): boolean {
  // A field the record has not at all says nothing: a line has no tap in the document.
  return field !== undefined && record[field] === null;
}

/**
 * What the case leaves out, from its document and the topology that was on screen when the
 * document was read. A parameter that has changed since then is taken as given: it was
 * typed, and the next document will say so.
 */
export function notGivenIn(document: CaseDocument, topology: TopologySummary): NotGiven {
  const left = new Map<string, (param: string, entry: TopologyEntry) => boolean>();
  const add = (records: readonly unknown[] | null | undefined, kind: string) => {
    for (const record of (records ?? []) as readonly (Fields & { key: string })[]) {
      left.set(record.key, (param) => lacks(record, FIELD_OF[kind]?.[param]));
    }
  };
  add(document.buses, 'buses');
  add(document.lines, 'branches');
  add(document.transformers, 'branches');
  add(document.loads, 'loads');
  add(document.shunts, 'shunts');
  for (const record of document.generators ?? []) {
    const fields = record as unknown as Fields & { key: string };
    const op = (fields.op ?? null) as Fields | null;
    left.set(record.key, (param) => {
      const field = OPERATION_FIELD_OF[param];
      if (field !== undefined) return op === null || op[field] === null;
      return lacks(fields, FIELD_OF.generators?.[param]);
    });
  }
  for (const record of document.devices ?? []) {
    // One whose constants are kept by position has no names to look for.
    if (Array.isArray(record.values)) continue;
    left.set(
      record.key,
      // Only of what the model has: a motor among the loads has no set-point to leave out.
      (param, entry) =>
        param !== 'u' &&
        param in (entry.params ?? {}) &&
        !(param in (record.params ?? {})) &&
        !(param in (record.refs ?? {})),
    );
  }

  const then = new Map<string, TopologyEntry['params']>();
  for (const list of [
    topology.buses,
    topology.lines,
    topology.transformers,
    topology.generators,
    topology.loads,
    topology.shunts,
    topology.controllers,
    topology.others,
  ]) {
    for (const entry of list ?? []) {
      if (entry.key !== null && entry.key !== undefined) then.set(entry.key, entry.params);
    }
  }

  return (entry, param) => {
    const key = entry.key ?? null;
    if (key === null || !then.has(key)) return false;
    if (!Object.is(then.get(key)?.[param], entry.params?.[param])) return false;
    return left.get(key)?.(param, entry) === true;
  };
}
