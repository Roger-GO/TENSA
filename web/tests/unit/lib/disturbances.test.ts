/** `lib/disturbances`: one disturbance told in the same words wherever it is told. */
import { describe, expect, it } from 'vitest';
import type { DisturbanceSpec } from '@/api/types';
import {
  actsOn,
  blankFault,
  deviceWords,
  disturbanceBrief,
  disturbanceSummary,
  disturbanceTime,
  disturbanceTitle,
  disturbanceWhen,
  disturbedCase,
  sameDisturbance,
  signalUnit,
} from '@/lib/disturbances';
import { DISTURBED_SYSTEM } from '../helpers/disturbedSystem';

const about = disturbedCase(DISTURBED_SYSTEM);
const fault: DisturbanceSpec = {
  kind: 'bus_fault',
  bus: 'bus:7',
  t_on: 1,
  t_clear: 1.1,
  r_pu: 0,
  x_pu: 0.05,
};

describe('the words of a disturbance', () => {
  it.each<[DisturbanceSpec, string]>([
    [fault, 'Fault on bus 3 (idx 7)'],
    [{ kind: 'branch_trip', target: 'branch:1-7-1', t: 1 }, 'Trip of line North (idx L4)'],
    [{ kind: 'branch_close', target: 'branch:7-9-1', t: 1 }, 'Reconnection of transformer T1'],
    [{ kind: 'gen_trip', target: 'gen:1-1', t: 1 }, 'Trip of generator Hydro (idx 11)'],
    [{ kind: 'gen_trip', target: 'gen:2-1', t: 1 }, 'Trip of generator M2'],
    [
      { kind: 'load_step', target: 'load:7-1', t: 1, p_mw: 90, q_mvar: 30 },
      'Load Town (idx PQ_1) changed to 90 MW and 30 MVAr',
    ],
    [
      { kind: 'load_step', target: 'load:7-1', t: 1, p_mw: 0, q_mvar: 0 },
      'Load Town (idx PQ_1) disconnected',
    ],
    // A reference is held per unit of the case's base and told in MW.
    [
      { kind: 'setpoint', target: 'gen:1-1', t: 1, signal: 'p_ref', method: '+', value: 0.1 },
      'Power reference of generator Hydro (idx 11) up by 10 MW',
    ],
    [
      { kind: 'setpoint', target: 'gen:1-1', t: 1, signal: 'v_ref', value: 1.02 },
      'Voltage reference of generator Hydro (idx 11) set to 1.02 pu',
    ],
    [
      { kind: 'setpoint', target: 'gen:1-1', t: 1, signal: 'p_ref', method: '*', value: 1.5 },
      'Power reference of generator Hydro (idx 11) multiplied by 1.5',
    ],
    [
      { kind: 'set', target: 'gen:1-1/exciter', t: 1, param: 'KA', method: '*', value: 2 },
      'KA of ESAC6A E1 multiplied by 2',
    ],
    [{ kind: 'set', target: 'shunt:7-1', t: 1, param: 'u', value: 0 }, 'Trip of shunt S1'],
    [{ kind: 'set', target: 'shunt:7-1', t: 1, param: 'u', value: 1 }, 'Reconnection of shunt S1'],
    // An element the case does not have goes by its key.
    [{ kind: 'branch_trip', target: 'branch:8-9-1', t: 1 }, 'Trip of branch:8-9-1'],
  ])('%j', (spec, words) => {
    expect(disturbanceTitle(spec, about)).toBe(words);
  });

  it('says when, and both on one line', () => {
    expect(disturbanceTime(fault)).toBe(1);
    expect(disturbanceWhen(fault)).toBe('Applied at 1 s, cleared at 1.1 s');
    const trip: DisturbanceSpec = { kind: 'branch_trip', target: 'branch:1-7-2', t: 2.55 };
    expect(disturbanceTime(trip)).toBe(2.55);
    expect(disturbanceWhen(trip)).toBe('At 2.55 s');
    expect(disturbanceSummary(trip, about)).toBe('Trip of line L5 at 2.55 s');
  });

  it('is short enough to name a run by', () => {
    expect(disturbanceBrief(fault, about)).toBe('fault bus 7');
    expect(disturbanceBrief({ kind: 'gen_trip', target: 'gen:1-1', t: 1 }, about)).toBe(
      'trip generator 11',
    );
  });

  it('gives a reference in MW where the case has a base, and a factor no unit', () => {
    expect(signalUnit('p_ref', '+', 100)).toEqual({ unit: 'MW', perUnit: 100 });
    expect(signalUnit('p_ref', '+', null)).toEqual({ unit: 'pu', perUnit: 1 });
    expect(signalUnit('v_ref', '+', 100)).toEqual({ unit: 'pu', perUnit: 1 });
    expect(signalUnit('p_ref', '*', 100)).toEqual({ unit: '', perUnit: 1 });
  });
});

describe('two disturbances', () => {
  it('are one where they say the same, however it is written', () => {
    const set: DisturbanceSpec = { kind: 'set', target: 'shunt:7-1', param: 'b', value: 1, t: 1 };
    expect(sameDisturbance(set, { ...set, method: '=' })).toBe(true);
    expect(sameDisturbance(set, { ...set, method: '+' })).toBe(false);
    expect(sameDisturbance(fault, { ...fault, t_clear: 1.2 })).toBe(false);
  });
});

describe('the device a disturbance acts on', () => {
  it('is found by its key, whatever type its idx has', () => {
    expect(actsOn(fault, { model: 'Bus', idx: '7' }, about)).toBe(true);
    expect(actsOn(fault, { model: 'Bus', idx: 1 }, about)).toBe(false);
    // The same idx in another model is another device.
    expect(actsOn(fault, { model: 'PV', idx: 7 }, about)).toBe(false);
    expect(actsOn(blankFault(), { model: 'Bus', idx: 7 }, about)).toBe(false);
  });

  it('has the same words when it is named by its model and idx', () => {
    expect(deviceWords({ model: 'Line', idx: 'L4' }, about)).toBe('line North (idx L4)');
    expect(deviceWords({ model: 'Line', idx: 'L9' }, about)).toBe('Line L9');
  });
});
