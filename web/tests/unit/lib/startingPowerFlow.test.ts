/** An analysis starts from the power flow the page is set to, as far as its engine takes it. */
import { afterEach, describe, expect, it } from 'vitest';
import { startingPowerFlow } from '@/lib/startingPowerFlow';
import { DEFAULT_PFLOW_OPTIONS, type PflowOptions } from '@/lib/pflowOptions';
import { tdsArgsNow } from '@/lib/tdsRequest';
import { usePflowOptionsStore } from '@/store/pflowOptions';
import { tdsRequestFields } from '@/streaming/RunStream';
import { chooseEngines, engineEntry, forgetEngines } from '../helpers/engines';

const pflow = { methods: ['NR', 'dc'], fields: ['enforce_q_limits'] };
const TAKES = engineEntry('takes', {
  routine_options: { pflow, eig: { fields: ['pflow'] }, tds: { fields: ['pflow'] } },
});
const ALONE = engineEntry('alone', { routine_options: { pflow, eig: {}, tds: { fields: [] } } });

const set = (over: Partial<PflowOptions>) => {
  chooseEngines('tds', ['takes'], TAKES, ALONE);
  usePflowOptionsStore.getState().setOptions(over);
};

afterEach(() => {
  forgetEngines();
  usePflowOptionsStore.getState().setOptions(DEFAULT_PFLOW_OPTIONS);
});

describe('startingPowerFlow', () => {
  it('is nothing while nothing is set', () => {
    set({});
    expect(startingPowerFlow('eig', 'takes')).toEqual({});
  });

  it('has the settings the engine takes, and those alone', () => {
    set({ enforceQLimits: true, tolerance: 1e-8, flatStart: true, method: 'NR' });
    expect(startingPowerFlow('eig', 'takes')).toEqual({
      pflow: { enforce_q_limits: true, tolerance: 1e-8, method: 'NR' },
    });
  });

  it('is nothing for an engine that solves its power flow by itself', () => {
    set({ enforceQLimits: true });
    expect(startingPowerFlow('eig', 'alone')).toEqual({});
    expect(startingPowerFlow('tds', 'alone')).toEqual({});
  });

  it('leaves a DC solver out and keeps the rest', () => {
    set({ method: 'dc', tolerance: 1e-8 });
    expect(startingPowerFlow('eig', 'takes')).toEqual({ pflow: { tolerance: 1e-8 } });
  });

  it('goes with a time-domain run', () => {
    set({ enforceQLimits: true });
    expect(tdsRequestFields(tdsArgsNow())).toMatchObject({ pflow: { enforce_q_limits: true } });
  });
});
