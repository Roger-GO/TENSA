import { describe, expect, it } from 'vitest';
import type { AlterSpec, CaseEvent, FaultSpec, ToggleSpec, TopologySummary } from '@/api/types';
import { neutralDisturbances } from '@/components/analyses/studyDisturbances';
import { RING } from '../../helpers/analyses';

const fault = { kind: 'fault', bus_idx: '2', tf: 1, tc: 1.1, xf: 0.01, rf: 0 } as FaultSpec;
const toggle = (model: string, dev_idx: string, t: number) =>
  ({ kind: 'toggle', model, dev_idx, t }) as ToggleSpec;
const alter = (method: string) =>
  ({
    kind: 'alter',
    model: 'PQ',
    dev_idx: 'PQ_1',
    src: 'Ppf',
    t: 2,
    method,
    amount: 0.5,
  }) as AlterSpec;
const withEvents = (events: Partial<CaseEvent>[]): TopologySummary =>
  ({ ...RING, events }) as TopologySummary;
const trip = { source: 'case', kind: 'toggle', t: 2, model: 'Line', dev_idx: 'Line_2' } as const;

describe('neutralDisturbances', () => {
  it('leaves the case to speak for itself with nothing scheduled', () => {
    expect(neutralDisturbances(RING, [], true).disturbances).toBeNull();
    expect(neutralDisturbances(withEvents([trip]), [], true).disturbances).toBeNull();
    // Its events left out is an empty list, which is all that acts.
    expect(neutralDisturbances(withEvents([trip]), [], false).disturbances).toEqual([]);
  });

  it('names a fault, a branch and a generator by key', () => {
    const { disturbances, problems } = neutralDisturbances(
      RING,
      [fault, toggle('Line', 'Line_3', 2), toggle('GENROU', 'GENROU_1', 3)],
      true,
    );
    expect(problems).toEqual([]);
    expect(disturbances).toEqual([
      { kind: 'bus_fault', bus: 'bus:2', t_on: 1, t_clear: 1.1, r_pu: 0, x_pu: 0.01 },
      { kind: 'branch_trip', target: 'branch:1-3-1', t: 2 },
      { kind: 'gen_trip', target: 'gen:1-1', t: 3 },
    ]);
  });

  it('closes a branch that was tripped before, whatever order they were added in', () => {
    expect(
      neutralDisturbances(RING, [toggle('Line', 'Line_1', 5), toggle('Line', 'Line_1', 2)], true)
        .disturbances,
    ).toEqual([
      { kind: 'branch_trip', target: 'branch:1-2-1', t: 2 },
      { kind: 'branch_close', target: 'branch:1-2-1', t: 5 },
    ]);
  });

  it('keeps the events of the case beside the ones scheduled', () => {
    const { disturbances } = neutralDisturbances(withEvents([trip]), [fault], true);
    expect(disturbances?.map((entry) => entry.kind)).toEqual(['bus_fault', 'branch_trip']);
    expect(neutralDisturbances(withEvents([trip]), [fault], false).disturbances).toHaveLength(1);
  });

  it('sets a value, and says what these engines cannot be sent', () => {
    expect(neutralDisturbances(RING, [alter('=')], true).disturbances).toEqual([
      { kind: 'set', target: 'load:3-1', param: 'Ppf', value: 0.5, t: 2, method: '=' },
    ]);
    expect(neutralDisturbances(RING, [alter('+')], true).disturbances).toMatchObject([
      { value: 0.5, method: '+' },
    ]);
    expect(neutralDisturbances(RING, [toggle('PQ', 'PQ_1', 1)], true).problems[0]).toContain(
      'PQ PQ_1',
    );
    expect(neutralDisturbances(RING, [{ ...fault, bus_idx: '9' }], true).problems[0]).toContain(
      'no bus 9',
    );
  });
});
