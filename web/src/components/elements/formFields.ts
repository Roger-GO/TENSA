/**
 * The fields a form of an element has, and the words it has for them.
 *
 * An element of the network (a bus, a line, a load) is asked for in TENSA's own
 * words and units, which the server gives with the topology schema (`fields`):
 * active power in MW, a line in ohm/km. Every other model is asked for by its
 * parameters (`models`). Both are lists of the same shape, so one form draws
 * them; `inOwnWords` tells which of the two a list is.
 *
 * A branch can be given in more than one way (`given_as`). The one that is
 * chosen is held beside the values, under `GIVEN_AS`, and `askedOf` leaves out
 * the fields of the others.
 *
 * Pure: nothing read but the arguments.
 */
import type { ParamValue, TopologyParamMeta, TopologySchema } from '@/api/types';

export { heldAs, saidAs } from '@/lib/fieldWords';

/** The value of a form that says how the impedance is given; not a field of the element. */
export const GIVEN_AS = 'given_as';

const NONE: readonly TopologyParamMeta[] = [];

/** The kind of `fields` that a kind of the picker is asked for as. */
function fieldKindOf(kind: string): string {
  return kind === 'Transformer2W' ? 'Transformer' : kind;
}

/** The fields of a form of `kind`, a value of the Kind picker that is sent as `model`. */
export function fieldsOf(
  schema: TopologySchema | null | undefined,
  kind: string,
  model: string,
): readonly TopologyParamMeta[] {
  const own = schema?.fields?.[fieldKindOf(kind)];
  if (own !== undefined) return own;
  const metas = schema?.models[model] ?? NONE;
  // A machine's inertia is asked for once, as H; the form says beside it what M that is.
  return asksInertia(metas) ? metas.filter((m) => m.name !== 'M') : metas;
}

/** Whether a machine has both the inertia constant H and the starting time M = 2H. */
export function asksInertia(metas: readonly TopologyParamMeta[]): boolean {
  return ['H', 'M'].every((name) => metas.some((m) => m.name === name && m.kind === 'number'));
}

/** The ways of giving the impedance of a `kind`, the first of which a form opens with. */
export function waysOf(
  schema: TopologySchema | null | undefined,
  kind: string,
): readonly { name: string; label: string }[] {
  return schema?.given_as?.[fieldKindOf(kind)] ?? [];
}

/** Whether `metas` are fields in TENSA's words, not the parameters of a model. */
export function inOwnWords(metas: readonly TopologyParamMeta[]): boolean {
  return metas.some((m) => m.param !== undefined);
}

/** The way a form with `metas` opens with, or `null` where there is only one. */
export function firstWay(metas: readonly TopologyParamMeta[]): string | null {
  for (const m of metas) if (m.given_as?.[0] !== undefined) return m.given_as[0];
  return null;
}

/** The fields that are asked for with the way of giving the impedance that `values` holds. */
export function askedOf(
  metas: readonly TopologyParamMeta[],
  values: Readonly<Record<string, ParamValue>>,
): readonly TopologyParamMeta[] {
  const way = values[GIVEN_AS] ?? firstWay(metas);
  return way === null
    ? metas
    : metas.filter((m) => !m.given_as?.length || m.given_as.includes(String(way)));
}

/** The usual value of a field, as a form opens with it; `null` where there is none. */
export function usualValue(meta: TopologyParamMeta): ParamValue | null {
  const usual = meta.default ?? null;
  return usual !== null && meta.kind === 'bool' ? Number(usual) !== 0 : usual;
}

/** A value as the case holds it, short enough to read: six digits, and yes or no. */
export function shownValue(value: ParamValue): string {
  if (typeof value === 'boolean') return value ? 'yes' : 'no';
  return typeof value === 'number' && Number.isFinite(value)
    ? String(Number(value.toPrecision(6)))
    : String(value);
}

/** Whether a field is shown from the start, and not under More or with the costs. */
export function isMain(meta: TopologyParamMeta, ownWords: boolean): boolean {
  if (meta.group === 'operation') return false;
  return ownWords ? meta.more !== true : meta.required;
}

function inOwnUnit(
  meta: TopologyParamMeta,
  value: ParamValue,
  baseMva: number | null,
): ParamValue | null {
  if (meta.kind === 'bool') return Number(value) !== 0;
  const number = Number(value);
  if (meta.kind !== 'number' || value === '' || !Number.isFinite(number)) return value;
  if (/^MW$|^MVAr$/.test(meta.unit ?? '')) {
    return baseMva === null ? null : Number((number * baseMva).toPrecision(15));
  }
  if (meta.name.endsWith('_deg')) return Number(((number * 180) / Math.PI).toPrecision(15));
  return value;
}

/**
 * `held` by the names of `metas`: a draft that was kept by a browser before the
 * forms had words of their own holds `p0` per unit where the form asks for
 * `p_mw`, and the `M` of a machine where it asks for `H`. A value under the name of
 * today comes before one under the old name.
 */
export function heldInOwnWords(
  metas: readonly TopologyParamMeta[],
  held: Readonly<Record<string, ParamValue>>,
  baseMva: number | null,
): Readonly<Record<string, ParamValue>> {
  if (!inOwnWords(metas)) {
    const names = new Set(metas.map((m) => m.name));
    const starting = Number(held.M || NaN);
    return names.has('H') && !names.has('M') && !('H' in held) && Number.isFinite(starting)
      ? { ...held, H: starting / 2 }
      : held;
  }
  const own = new Set(metas.map((m) => m.name));
  const old = metas.filter(
    (m) => m.param && !own.has(m.param) && m.param in held && !(m.name in held),
  );
  if (old.length === 0) return held;
  const out: Record<string, ParamValue> = { ...held };
  for (const m of old) {
    const value = inOwnUnit(m, held[m.param!]!, baseMva);
    if (value !== null) out[m.name] = value;
    if (value !== null && m.given_as?.includes('pu')) out[GIVEN_AS] ??= 'pu';
  }
  return out;
}
