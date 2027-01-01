/**
 * Run labels: what the legend, the plot and the history list call a run.
 */
import { describe, expect, it } from 'vitest';
import type { DisturbanceSpec } from '@/api/types';
import { blankFault, disturbedCase } from '@/lib/disturbances';
import { autoRunLabel, describeScenario as describeIn, runLabel, shortRunId } from '@/lib/runLabel';
import { DISTURBED_SYSTEM } from '../helpers/disturbedSystem';

const about = disturbedCase(DISTURBED_SYSTEM);
const describeScenario = (specs: readonly DisturbanceSpec[]) => describeIn(specs, about);

const fault = (bus: string, t_on: number): DisturbanceSpec => ({
  kind: 'bus_fault',
  bus,
  t_on,
  t_clear: t_on + 0.1,
  r_pu: 0,
  x_pu: 0.05,
});
const trip = (t: number): DisturbanceSpec => ({ kind: 'branch_trip', target: 'branch:1-7-1', t });

describe('describeScenario', () => {
  it('is undefined when nothing is scheduled', () => {
    expect(describeScenario([])).toBeUndefined();
  });

  it('says what the one disturbance does', () => {
    expect(describeScenario([trip(1)])).toBe('trip line L4');
    expect(describeScenario([blankFault()])).toBe('fault ?');
  });

  it('names the earliest disturbance and counts the rest', () => {
    const specs: DisturbanceSpec[] = [trip(4), fault('bus:7', 1), trip(2)];
    expect(describeScenario(specs)).toBe('fault bus 7 +2 more');
  });

  it('keeps the order of two disturbances at the same time', () => {
    expect(describeScenario([fault('bus:7', 1), fault('bus:1', 1)])).toBe('fault bus 7 +1 more');
  });

  it('leaves the list it is given as it was', () => {
    const specs: DisturbanceSpec[] = [trip(4), fault('bus:7', 1)];
    describeScenario(specs);
    expect(specs.map((s) => s.kind)).toEqual(['branch_trip', 'bus_fault']);
  });
});

describe('autoRunLabel', () => {
  it('numbers the run and says what it did', () => {
    expect(autoRunLabel({ runId: 'abcdef1234567890', ordinal: 3, scenario: 'fault bus 7' })).toBe(
      'TDS #3 - fault bus 7',
    );
  });

  it('is just the number for a run that scheduled nothing', () => {
    expect(autoRunLabel({ runId: 'abcdef1234567890', ordinal: 2 })).toBe('TDS #2');
  });

  it('falls back to the first characters of the id for a record with no number', () => {
    expect(autoRunLabel({ runId: 'abcdef1234567890' })).toBe('abcdef12');
    expect(autoRunLabel({ runId: 'r1' })).toBe('r1');
  });
});

describe('runLabel', () => {
  it('is the default label until the researcher names the run', () => {
    const run = { runId: 'r1', ordinal: 1, scenario: 'fault bus 7' };
    expect(runLabel(run)).toBe('TDS #1 - fault bus 7');
    expect(runLabel({ ...run, displayName: 'Baseline' })).toBe('Baseline');
  });
});

describe('shortRunId', () => {
  it('cuts a long id to 8 characters and leaves a short one alone', () => {
    expect(shortRunId('abcdef1234567890')).toBe('abcdef12');
    expect(shortRunId('abc')).toBe('abc');
    expect(shortRunId('abcdef1234567890', 12)).toBe('abcdef123456');
  });
});
