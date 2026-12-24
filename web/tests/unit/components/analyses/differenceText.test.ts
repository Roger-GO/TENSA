/** The sentence over the differences: a solver's tolerance is agreement, more is not. */
import { describe, expect, it } from 'vitest';
import type { StudyComparison } from '@/api/analysisTypes';
import { sentence } from '@/components/analyses/differenceText';

function study(...pairs: [largest: number, scale: number][]): StudyComparison {
  return {
    routine: 'cpf',
    quantities: pairs.map(([largest, scale], index) => ({
      quantity: `points.q${index}`,
      label: `Q${index}`,
      unit: 'pu',
      largest,
      at: '',
      rms: Math.abs(largest),
      compared: 1,
      scale,
    })),
    only: { reference: [], other: [] },
    disagreements: [],
  };
}

describe('sentence', () => {
  it('calls the rounding of two solvers agreement, and says how close it is', () => {
    expect(sentence(study([-2e-8, 2], [0, 1]), 'VeraGrid', 'ANDES')).toBe(
      'VeraGrid agrees with ANDES: no number is further apart than 0.000001 % of the largest of its quantity.',
    );
  });

  it('counts the quantities that differ by more, with the most any does', () => {
    expect(sentence(study([0.05, 1], [1e-6, 1], [-4, 200]), 'VeraGrid', 'ANDES')).toBe(
      'VeraGrid differs from ANDES in 2 of 3 quantities by more than 0.1 % of the largest value, at most by 5 %.',
    );
  });

  it('takes the noise of a value that is zero for nothing', () => {
    expect(sentence(study([1e-13, 1e-13], [0, 0]), 'VeraGrid', 'ANDES')).toBe(
      'VeraGrid gives the same values as ANDES.',
    );
  });
});
