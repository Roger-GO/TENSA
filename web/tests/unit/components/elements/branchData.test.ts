/**
 * What a line or a transformer comes to per unit, as its form shows it. The
 * cases are the ones the server is held to as well
 * (`server/tests/unit/test_element_fields.py`), so the two cannot differ.
 */
import { describe, expect, it } from 'vitest';
import {
  linePerUnit,
  perUnitText,
  transformerPerUnit,
  type PerUnit,
} from '@/components/elements/branchData';
import CASES from '../../../fixtures/branch-data.json';

const holds = (found: PerUnit | null, expected: PerUnit) => {
  expect(Object.keys(found ?? {}).sort()).toEqual(Object.keys(expected).sort());
  for (const [name, value] of Object.entries(expected) as [keyof PerUnit, number][]) {
    expect(Math.abs(found![name]! - value)).toBeLessThanOrEqual(1e-12 * Math.max(1, value));
  }
};

describe('the impedance of a branch from what its data sheet says', () => {
  it.each(CASES.lines)('is that of the server for a line of $vn_kv kV', (line) => {
    const on = { vnKv: line.vn_kv, baseMva: line.base_mva, freqHz: line.freq_hz };
    holds(linePerUnit(line.data, on), line.per_unit);
  });

  it.each(CASES.transformers)('is that of the server for a transformer of $rate_mva MVA', (t) => {
    const rPu = 'r_pu' in t ? { rPu: t.r_pu } : {};
    holds(transformerPerUnit(t.data, { rateMva: t.rate_mva, ...rPu }), t.per_unit);
  });

  it.each(CASES.refused_transformers)('is none for a nameplate that does not add up', (t) => {
    expect(transformerPerUnit(t.data, { rateMva: t.rate_mva })).toBeNull();
  });

  it('is none for a line with no length, or on a bus with no base voltage', () => {
    const data = { r_ohm_per_km: 0.2, x_ohm_per_km: 0.3 };
    const on = { vnKv: 10, baseMva: 100, freqHz: 50 };
    expect(linePerUnit(data, on)).toBeNull();
    expect(linePerUnit({ ...data, length_km: 0 }, on)).toBeNull();
    expect(linePerUnit({ ...data, length_km: 2 }, { ...on, vnKv: null })).toBeNull();
  });
});

describe('the sentence under the form', () => {
  const on = { vnKv: 10, baseMva: 100, freqHz: 50 };

  it('names the base a line is per unit on', () => {
    // 100 MVA on 10 kV is 1 ohm, so the per-unit numbers are the ohms.
    const data = { length_km: 2, r_ohm_per_km: 0.2, x_ohm_per_km: 0.3 };
    expect(perUnitText('Line', data, on)).toBe('Comes to r 0.4, x 0.6 pu, on 100 MVA and 10 kV.');
    expect(perUnitText('Line', { r_pu: 0.4, x_pu: 0.6 }, on)).toBeNull();
  });

  it('gives a transformer on its rating and on the system, with the voltage it is rated for', () => {
    const plate = { rate_mva: 20, vk_percent: 10 };
    expect(perUnitText('Transformer', plate, on)).toBe(
      'Comes to r 0, x 0.1 pu on its 20 MVA, which is r 0, x 0.5 pu on the 100 MVA of the system.',
    );
    // Rated 11 kV on a bus of 10 kV: its ohms are a larger share of the base of the bus.
    expect(perUnitText('Transformer', { ...plate, vn_from_kv: 11 }, on)).toContain(
      'x 0.605 pu on the 100 MVA of the system',
    );
    expect(perUnitText('Transformer', { rate_mva: 100, vk_percent: 10 }, on)).toBe(
      'Comes to r 0, x 0.1 pu on its 100 MVA.',
    );
  });
});
