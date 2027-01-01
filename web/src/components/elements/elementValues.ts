/**
 * What an element form holds and whether it can be sent, worked out without a
 * form: the values a form of a model opens with (`seedElementValues`) and the
 * check of a set of values against the model's schema (`checkElementValues`).
 *
 * `ElementForm` is drawn from these, and so is a draft on the diagram
 * (`components/sld/drafts.ts`), which has to say whether it is ready to be
 * added while no form of it is open.
 *
 * Pure: nothing read but the arguments.
 */
import type { ParamValue, TopologyParamMeta, TopologySummary } from '@/api/types';
import { namedAfterIdx } from './elementHelp';
import { askedOf, firstWay, GIVEN_AS, inOwnWords, usualValue } from './formFields';
import { isStaticGenerator } from '@/lib/modelGroups';
import { devicesOfModel, devicesReferredTo } from '@/lib/topology';

/**
 * Compute the next-available idx for a given model, used to prefill the
 * `idx` field on Add. Looks at the existing topology and returns either
 * a numeric next or a kind-prefixed next, depending on how the existing
 * idxs are shaped. `reserved` are idx values that count as taken though the
 * case does not have them: the ones of the drafts that were placed before.
 */
export function nextAvailableIdx(
  model: string,
  topology: TopologySummary | null,
  reserved: readonly string[] = [],
): string {
  if (!topology) return '1';
  const bucket = devicesOfModel(topology, model);
  const existing = [...bucket.map((e) => String(e.idx)), ...reserved];
  if (existing.length === 0) {
    return defaultPrefixFor(model) + '1';
  }
  // If every existing idx is purely numeric, return max + 1 as numeric.
  const allNumeric = existing.every((s) => /^\d+$/.test(s));
  if (allNumeric) {
    const max = Math.max(...existing.map((s) => Number.parseInt(s, 10)));
    return String(max + 1);
  }
  // Otherwise look for a shared alphabetic prefix; bump the numeric tail.
  const prefixes = new Set(existing.map((s) => s.replace(/\d+$/, '')));
  if (prefixes.size === 1) {
    const prefix = [...prefixes][0]!;
    let max = 0;
    for (const s of existing) {
      const m = /(\d+)$/.exec(s);
      if (m) max = Math.max(max, Number.parseInt(m[1]!, 10));
    }
    return `${prefix}${max + 1}`;
  }
  // Heterogeneous idxs — fall back to a kind-prefixed counter.
  return defaultPrefixFor(model) + (existing.length + 1);
}

function defaultPrefixFor(model: string): string {
  if (model === 'Bus') return '';
  if (model === 'Line') return 'L';
  if (model === 'Shunt') return 'SH';
  // Generators / loads use the model name as prefix.
  return `${model}_`;
}

/** The idx values the case already has for `model`: a new element cannot take one of them. */
export function existingIdxSetFor(topology: TopologySummary | null, model: string): Set<string> {
  if (!topology) return new Set();
  return new Set(devicesOfModel(topology, model).map((e) => String(e.idx)));
}

export function emptyValueFor(meta: TopologyParamMeta): ParamValue {
  if (meta.kind === 'bool') return false;
  if (meta.kind === 'number') return '';
  return '';
}

/**
 * What a field opens with: nothing, or for one in TENSA's words the value that is
 * taken when it is left alone (a set-point of 1 pu, in service).
 */
function openingValueOf(meta: TopologyParamMeta): ParamValue {
  return (meta.param === undefined ? null : usualValue(meta)) ?? emptyValueFor(meta);
}

/**
 * Whether the name goes with the idx until one is typed. In the form of an element of the
 * network it does not: the name is the first thing asked, and an empty one says that it is.
 */
export function namesItself(model: string, metas: readonly TopologyParamMeta[]): boolean {
  return namedAfterIdx(model) && !inOwnWords(metas);
}

/** The three kinds of a param that names a device, and the group each names one of. */
const GROUP_OF_KIND: Readonly<Record<string, string>> = {
  bus_idx: 'ACNode',
  gen_idx: 'StaticGen',
  syn_idx: 'SynGen',
};

/**
 * The ANDES group or model whose devices the field picks one of, or `null`
 * for a box to type in. A param that names a device of another group
 * (`avr`, `ree`, `node1`) is a text with a `refers_to`; the `dev` of a time
 * series, which can be of any model, stays a box.
 */
export function pickTarget(meta: TopologyParamMeta): string | null {
  const byKind = GROUP_OF_KIND[meta.kind];
  if (byKind !== undefined) return byKind;
  const target = meta.refers_to ?? null;
  return target === null || target.startsWith('<') ? null : target;
}

/** Whether the field is a list to pick from, not a box to type in. */
export function isPick(meta: TopologyParamMeta): boolean {
  return pickTarget(meta) !== null;
}

/** What an empty required field says under itself. */
export function missingText(meta: TopologyParamMeta): string {
  return isPick(meta) ? 'Required. Pick one from the list.' : 'Required. Enter a value.';
}

/**
 * The values a form of `model` opens with: every field empty, the idx the
 * next free one of the case (past `reservedIdxs`, see `nextAvailableIdx`),
 * the name after the idx for a model that is named so (`namedAfterIdx`), and
 * `defaults` over those.
 */
export function seedElementValues(
  model: string,
  metas: readonly TopologyParamMeta[],
  topology: TopologySummary | null,
  defaults?: Readonly<Record<string, string | number | boolean>>,
  reservedIdxs?: readonly string[],
): Record<string, ParamValue> {
  const init: Record<string, ParamValue> = {};
  for (const m of metas) {
    init[m.name] =
      m.name === 'idx' ? nextAvailableIdx(model, topology, reservedIdxs) : openingValueOf(m);
  }
  const way = firstWay(metas);
  if (way !== null) init[GIVEN_AS] = way;
  if (namesItself(model, metas) && 'idx' in init && 'name' in init) init.name = init.idx;
  if (defaults) {
    for (const [k, v] of Object.entries(defaults)) init[k] = v;
  }
  return init;
}

/**
 * `seeded`, the values a form of `model` opens with, with the values that
 * were kept for it (`held`: the fields a draft was given) over them. A name
 * that was not kept goes with the idx that was, as it does while it is typed.
 */
export function withHeldValues(
  model: string,
  seeded: Readonly<Record<string, ParamValue>>,
  held: Readonly<Record<string, ParamValue>>,
): Record<string, ParamValue> {
  const out: Record<string, ParamValue> = { ...seeded };
  for (const [name, value] of Object.entries(held)) {
    if (name in seeded) out[name] = value;
  }
  // The name was after the idx it opened with, and is after the one that was kept.
  const follows = 'name' in seeded && seeded.name !== '' && seeded.name === seeded.idx;
  if (follows && namedAfterIdx(model) && 'idx' in held && !('name' in held)) out.name = out.idx!;
  return out;
}

/** Whether a form with the fields `metas` has a rated voltage `Vn` that goes with its `bus`. */
export function ratedForBus(metas: readonly TopologyParamMeta[]): boolean {
  return (
    metas.some((m) => m.name === 'bus' && m.kind === 'bus_idx') &&
    metas.some((m) => m.name === 'Vn' && m.kind === 'number')
  );
}

/** The rated voltage (kV) of the bus `bus` of the case, or `null` when it gives none. */
export function busRatedVoltage(topology: TopologySummary | null, bus: string): number | null {
  if (bus === '') return null;
  const entry = (topology?.buses ?? []).find((b) => String(b.idx) === bus);
  const rated = entry?.params?.Vn;
  if (rated === undefined || rated === '' || typeof rated === 'boolean') return null;
  const kv = Number(rated);
  return Number.isFinite(kv) && kv > 0 ? kv : null;
}

/**
 * `values` with the rated voltage taken from the bus the element is on: a
 * load, a shunt or a generator is rated for its bus, the case already says
 * what that is, and asking for it again sends the user to the Buses table
 * for a number the app holds. Only where the model has both fields, the bus
 * is one of the case with a rating, and no `Vn` was kept for the form
 * (`held`): a rating someone typed stays, whatever the bus.
 */
export function withBusRating(
  metas: readonly TopologyParamMeta[],
  values: Readonly<Record<string, ParamValue>>,
  held: Readonly<Record<string, ParamValue>>,
  topology: TopologySummary | null,
): Record<string, ParamValue> {
  const out: Record<string, ParamValue> = { ...values };
  if (!ratedForBus(metas) || 'Vn' in held) return out;
  const rated = busRatedVoltage(topology, String(values.bus ?? ''));
  if (rated !== null) out.Vn = rated;
  return out;
}

/** Whether a form with the fields `metas` is of a device that takes over a static generator. */
export function takesGenerator(metas: readonly TopologyParamMeta[]): boolean {
  return (
    metas.some((m) => m.name === 'bus' && m.kind === 'bus_idx') &&
    metas.some((m) => m.name === 'gen' && pickTarget(m) === 'StaticGen')
  );
}

/** Whether it has a rating `Sn` of its own besides, which starts from that generator's. */
export function ratedForGenerator(metas: readonly TopologyParamMeta[]): boolean {
  return takesGenerator(metas) && metas.some((m) => m.name === 'Sn' && m.kind === 'number');
}

/** The rating (MVA) the case gives the static generator `gen`, or `null` when it gives none. */
export function generatorRating(topology: TopologySummary | null, gen: string): number | null {
  if (gen === '') return null;
  const entry = (topology?.generators ?? []).find(
    (g) => isStaticGenerator(g) && String(g.idx) === gen,
  );
  const mva = Number(entry?.fields?.mbase_mva ?? NaN);
  return Number.isFinite(mva) && mva > 0 ? mva : null;
}

/** `values` with the rating of the generator a device takes over, as `withBusRating` its voltage. */
export function withGeneratorRating(
  metas: readonly TopologyParamMeta[],
  values: Readonly<Record<string, ParamValue>>,
  held: Readonly<Record<string, ParamValue>>,
  topology: TopologySummary | null,
): Record<string, ParamValue> {
  const out: Record<string, ParamValue> = { ...values };
  if (!ratedForGenerator(metas) || 'Sn' in held) return out;
  const rating = generatorRating(topology, String(values.gen ?? ''));
  if (rating !== null) out.Sn = rating;
  return out;
}

/** The idx values the lists of a form offer, by the group or model they are of (`pickTarget`). */
export type PickTargets = (target: string) => ReadonlySet<string>;

export function pickTargets(topology: TopologySummary | null): PickTargets {
  const offered = new Map<string, ReadonlySet<string>>();
  return (target) => {
    let idxs = offered.get(target);
    if (idxs === undefined) {
      idxs = new Set(devicesReferredTo(topology, target).map((entry) => String(entry.idx)));
      offered.set(target, idxs);
    }
    return idxs;
  };
}

/** What a device of a group or a model is called in a sentence. */
const TARGET_NOUN: Readonly<Record<string, string>> = {
  ACNode: 'bus',
  Bus: 'bus',
  ACLine: 'line',
  StaticGen: 'generator',
  SynGen: 'machine',
  StaticLoad: 'load',
  Exciter: 'exciter',
  RenGen: 'converter (REGCA1 and its like)',
  RenExciter: 'electrical control (REECA1 and its like)',
  RenGovernor: 'drive train (WTDTA1)',
  RenAerodynamics: 'aerodynamics (WTARA1)',
  RenPitch: 'pitch control (WTPTA1)',
  DG: 'distributed resource (ESD1, PVD1)',
  PLL: 'phase-locked loop',
  Node: 'DC node',
  BusFreq: 'frequency measurement (BusFreq)',
  BusROCOF: 'ROCOF measurement (BusROCOF)',
  COI: 'center of inertia (COI)',
};

export function targetNoun(target: string): string {
  return TARGET_NOUN[target] ?? `${target} device`;
}

const TERMINALS: ReadonlySet<string> = new Set(['bus', 'bus1', 'bus2', 'from_bus', 'to_bus']);

/**
 * Whether a param is a bus the device is connected to. A device can name others:
 * the bus whose voltage a PV regulates (`busr`), the one a stabilizer measures.
 */
export function isTerminalBus(meta: TopologyParamMeta): boolean {
  return meta.kind === 'bus_idx' && TERMINALS.has(meta.name);
}

/** What a pick that the case no longer has says under its field. */
function goneText(target: string, value: string): string {
  const noun = targetNoun(target).replace(/ \(.*/, '');
  return `${noun.charAt(0).toUpperCase()}${noun.slice(1)} ${value} is not in the system. Pick one from the list.`;
}

export interface ValueCheck {
  /** What is wrong with a field, by its name; empty when the values can be sent. */
  errors: Record<string, string>;
  /** The values as the server takes them: numbers as numbers, empty optional fields left out. */
  params: Record<string, ParamValue>;
}

/**
 * Check `values` against the fields of a model. A required field that is
 * empty, an idx the case already has (`existingIdxs`) and a number that is
 * not one are refused. With `targets`, so is a pick the case does not have:
 * a form's own lists only offer what is there, but values that were kept
 * (a draft) can name a bus that has since gone.
 */
export function checkElementValues(
  metas: readonly TopologyParamMeta[],
  values: Readonly<Record<string, ParamValue>>,
  existingIdxs: ReadonlySet<string>,
  targets?: PickTargets,
): ValueCheck {
  const errors: Record<string, string> = {};
  const params: Record<string, ParamValue> = {};
  for (const m of askedOf(metas, values)) {
    const v = values[m.name];
    if (m.required) {
      if (m.kind === 'bool') {
        // Booleans always have a value; nothing to validate.
      } else if (v === '' || v === undefined) {
        errors[m.name] = missingText(m);
        continue;
      }
    }
    // Reject duplicate idx client-side so the user sees the conflict
    // before the server roundtrip rejects it (Issue 6).
    if (m.name === 'idx' && typeof v === 'string' && v !== '') {
      if (existingIdxs.has(v)) {
        errors[m.name] =
          m.param === undefined ? `idx "${v}" is already taken` : `The ID ${v} is already taken`;
        continue;
      }
    }
    // Skip empty optional fields entirely so the substrate falls
    // back to ANDES's own defaults instead of receiving "" / NaN.
    if (!m.required && (v === '' || v === undefined)) continue;
    const target = targets === undefined ? null : pickTarget(m);
    if (targets !== undefined && target !== null && !targets(target).has(String(v))) {
      errors[m.name] = goneText(target, String(v));
      continue;
    }
    if (m.kind === 'number') {
      const n = Number(v);
      if (!Number.isFinite(n)) {
        errors[m.name] = 'Enter a finite number';
        continue;
      }
      params[m.name] = n;
    } else if (m.kind === 'bool') {
      params[m.name] = Boolean(v);
    } else {
      params[m.name] = String(v);
    }
  }
  return { errors, params };
}
