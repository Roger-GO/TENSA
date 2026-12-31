/** The sentence over the differences: a solver's tolerance is agreement, more is not. */
import { describe, expect, it } from 'vitest';
import type { StudyComparison } from '@/api/analysisTypes';
import { agree, sentence } from '@/components/analyses/differenceText';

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

  it('calls numbers that agree in nine digits the same', () => {
    expect(sentence(study([-8e-8, 100], [0, 1]), 'VeraGrid', 'ANDES')).toBe(
      'VeraGrid gives the same values as ANDES.',
    );
  });

  it('begins with the steps both answered when that is not all of them', () => {
    const covered = {
      unit: 'h',
      until: 5,
      asked: 23,
      reference_until: 23,
      comparison_until: 5,
      steps: 6,
      of_steps: 24,
    };
    const part = { ...study([0, 1]), covered };
    expect(sentence(part, 'VeraGrid', 'pandapower')).toBe(
      'At the 6 of 24 steps that both answered, up to 5 h: VeraGrid gives the same values as pandapower.',
    );
    expect(agree(part)).toBe(false);
    // A step in the middle has no answer, and the last one has.
    const gap = { ...part, covered: { ...covered, until: 23, comparison_until: 23, steps: 23 } };
    expect(sentence(gap, 'VeraGrid', 'pandapower')).toMatch(
      /^At the 23 of 24 steps that both answered: /,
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
