/**
 * The impedance of a branch per unit from ohms and kilometres, or from a
 * nameplate, as the form shows it before anything is sent. The server works out
 * what the case gets (`engines/language/branch_data.py`), and one file of cases
 * holds the two to each other (`tests/fixtures/branch-data.json`).
 *
 * Each answers `null` where the values do not say enough, or do not fit together.
 */
export interface PerUnit {
  r_pu?: number;
  x_pu?: number;
  b_pu?: number;
}

type Data = Readonly<Record<string, number | undefined>>;

/** A line of `vn_kv` from its length and its data a kilometre, or from its ohms as a whole. */
export function linePerUnit(
  data: Data,
  on: { vnKv: number | null; baseMva: number | null; freqHz: number | null },
): PerUnit | null {
  if (!on.vnKv || !on.baseMva || !on.freqHz) return null;
  const byLength = 'r_ohm_per_km' in data || 'x_ohm_per_km' in data || 'length_km' in data;
  const length = byLength ? data.length_km : 1;
  if (length === undefined || !(length > 0)) return null;
  const [r, x, c] = byLength
    ? [data.r_ohm_per_km, data.x_ohm_per_km, data.c_uf_per_km]
    : [data.r_ohm, data.x_ohm, data.c_uf];
  const ohm = on.vnKv ** 2 / on.baseMva;
  const found: PerUnit = {};
  if (r !== undefined) found.r_pu = (r * length) / ohm;
  if (x !== undefined) found.x_pu = (x * length) / ohm;
  if (c !== undefined) found.b_pu = 2 * Math.PI * on.freqHz * c * 1e-6 * length * ohm;
  return Object.keys(found).length === 0 ? null : found;
}

/** A transformer from its nameplate, per unit of its own rating. */
export function transformerPerUnit(
  data: Data,
  on: { rateMva: number | null; rPu?: number },
): PerUnit | null {
  const { vk_percent: percent, pk_kw: losses } = data;
  if (percent === undefined || !(percent > 0)) return null;
  if (losses !== undefined && (!on.rateMva || !(on.rateMva > 0) || losses < 0)) return null;
  const r = losses !== undefined ? losses / 1000 / on.rateMva! : (on.rPu ?? 0);
  const whole = percent / 100;
  return Math.abs(r) >= whole ? null : { r_pu: r, x_pu: Math.sqrt(whole ** 2 - r ** 2) };
}

const shown = (value: number): string => String(Number(value.toPrecision(4)));

function listed(perUnit: PerUnit, times = 1): string {
  const parts: string[] = [];
  if (perUnit.r_pu !== undefined) parts.push(`r ${shown(perUnit.r_pu * times)}`);
  if (perUnit.x_pu !== undefined) parts.push(`x ${shown(perUnit.x_pu * times)}`);
  if (perUnit.b_pu !== undefined) parts.push(`b ${shown(perUnit.b_pu / times)}`);
  return parts.join(', ');
}

/** What the form of a line or a transformer holds comes to per unit, in words; `null` for nothing. */
export function perUnitText(
  kind: 'Line' | 'Transformer',
  values: Data,
  on: { vnKv: number | null; baseMva: number | null; freqHz: number | null },
): string | null {
  const base = on.baseMva === null ? null : `${shown(on.baseMva)} MVA`;
  if (kind === 'Line') {
    const { r_pu, x_pu, b_pu, ...data } = values;
    if (r_pu !== undefined || x_pu !== undefined || b_pu !== undefined) return null;
    const found = linePerUnit(data, on);
    return found && `Comes to ${listed(found)} pu, on ${base} and ${shown(on.vnKv!)} kV.`;
  }
  const rating = values.rate_mva ?? null;
  const { r_pu, x_pu, b_pu } = values;
  const given = x_pu !== undefined;
  const found = given
    ? { ...(r_pu === undefined ? {} : { r_pu }), x_pu, ...(b_pu ? { b_pu } : {}) }
    : transformerPerUnit(values, { rateMva: rating, ...(r_pu === undefined ? {} : { rPu: r_pu }) });
  if (found === null || !rating || !(rating > 0)) return null;
  const own = `${shown(rating)} MVA`;
  // On the base of the system an impedance goes with the two powers, and with the
  // square of the rated voltage over the one of the bus.
  const volts = values.vn_from_kv && on.vnKv ? (values.vn_from_kv / on.vnKv) ** 2 : 1;
  const times = on.baseMva === null ? 1 : (on.baseMva / rating) * volts;
  const system =
    Math.abs(times - 1) < 1e-9 ? '' : `${listed(found, times)} pu on the ${base} of the system`;
  if (given) return system === '' ? null : `Comes to ${system}.`;
  return `Comes to ${listed(found)} pu on its ${own}${system === '' ? '' : `, which is ${system}`}.`;
}
