/** The load profile a form makes from a few numbers. */
import { describe, expect, it } from 'vitest';
import { profileProblem, profileValues, type ProfileAsk } from '@/components/analyses/profile';

const DAY: ProfileAsk = {
  shape: 'day',
  low: 0.6,
  high: 1,
  peakHour: 18,
  steps: 24,
  stepMinutes: 60,
};

describe('profileValues', () => {
  it('has its peak at the hour asked for and its lowest fifteen hours before', () => {
    const day = profileValues(DAY);
    expect(day).toHaveLength(24);
    expect(day[18]).toBe(1);
    expect(day[3]).toBe(0.6);
    expect(Math.max(...day)).toBe(1);
    expect(Math.min(...day)).toBe(0.6);
  });

  it('is the same day at any step length, and goes round again past midnight', () => {
    const hours = profileValues(DAY);
    const quarters = profileValues({ ...DAY, steps: 96, stepMinutes: 15 });
    expect(quarters.filter((_, index) => index % 4 === 0)).toEqual(hours);
    expect(profileValues({ ...DAY, steps: 48 }).slice(24)).toEqual(hours);
  });

  it('goes straight from the first value to the last of a ramp', () => {
    expect(profileValues({ ...DAY, shape: 'ramp', low: 1, high: 1.4, steps: 5 })).toEqual([
      1, 1.1, 1.2, 1.3, 1.4,
    ]);
    expect(profileValues({ ...DAY, shape: 'ramp', low: 1, high: 2, steps: 1 })).toEqual([1]);
  });
});

describe('profileProblem', () => {
  it.each([
    [{ low: NaN }, 'a number'],
    [{ low: -1 }, '0 or more'],
    [{ peakHour: 25 }, 'from 0 to 24'],
    [{ steps: 2.5 }, 'whole number'],
  ])('says what is wrong with %o', (change, message) => {
    expect(profileProblem({ ...DAY, ...change })).toContain(message);
  });

  it('is null for a profile that can be made', () => {
    expect(profileProblem(DAY)).toBeNull();
  });
});
