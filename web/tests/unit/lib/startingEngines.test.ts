import { describe, expect, it } from 'vitest';
import { startingEngines, unmetNeeds, withoutWaiting } from '@/lib/startingEngines';
import { CONTINGENCY, engineOf, PFLOW } from '../helpers/analyses';

describe('startingEngines', () => {
  it('starts on the first one there is', () => {
    expect(startingEngines(PFLOW.engines, undefined)).toEqual(['andes']);
    expect(startingEngines(CONTINGENCY.engines, undefined)).toEqual(['sienna']);
  });

  it('takes one that has been started, and a slow one only where there is no other', () => {
    const both = ['sienna', 'pandapower', 'veragrid'].map((engine) => engineOf(engine));
    expect(startingEngines(both, undefined, [], ['sienna'])).toEqual(['pandapower']);
    expect(startingEngines(both, undefined, ['sienna'], ['sienna'])).toEqual(['sienna']);
    expect(startingEngines(both.slice(0, 1), undefined, [], ['sienna'])).toEqual(['sienna']);
    expect(startingEngines([], undefined)).toEqual([]);
  });

  it('leaves out one that waits for something the case lacks, unless they all do', () => {
    const both = ['andes', 'veragrid'].map((engine) => engineOf(engine));
    const lacks = new Map([['andes', 'It needs a cost.']]);
    expect(startingEngines(both, undefined, ['andes'], [], lacks)).toEqual(['veragrid']);
    const all = new Map([...lacks, ['veragrid', 'It needs a limit.']]);
    expect(startingEngines(both, undefined, [], [], all)).toEqual(['andes']);
    // One that was ticked on this case stays: its form is what takes what it needs.
    expect(startingEngines(both, ['andes'], [], [], lacks)).toEqual(['andes']);
  });

  it('takes a choice of another case without what waits for something in this one', () => {
    const lacks = new Map([['andes', 'It needs a cost.']]);
    expect(withoutWaiting(['andes', 'veragrid'], lacks)).toEqual(['veragrid']);
    expect(withoutWaiting(['andes'], lacks)).toBeUndefined();
    expect(withoutWaiting([], lacks)).toEqual([]);
    expect(withoutWaiting(undefined, lacks)).toBeUndefined();
  });

  it('reads what an engine needs by itself, and not what comes with an option', () => {
    const need = {
      id: 'n',
      need: 'costs',
      detail: 'It needs a cost.',
      when: '',
      settled_by: '',
      engines: ['andes'],
    };
    const other = { ...need, id: 'm', when: 'with an AC network', engines: ['veragrid'] };
    // It runs less of the case than the others, once the option says so.
    const settled = { ...other, engines: ['sienna'], detail: 'No model.', settled_by: 'leave_out' };
    const analysis = { ...PFLOW, conditional: [need, other, settled] as never };
    expect([...unmetNeeds(analysis)]).toEqual([
      ['andes', 'It needs a cost.'],
      ['sienna', 'No model.'],
    ]);
  });

  it('keeps the last choice, without what is no longer installed, and an empty one', () => {
    expect(startingEngines(PFLOW.engines, ['pandapower', 'veragrid'])).toEqual(['pandapower']);
    expect(startingEngines(PFLOW.engines, ['veragrid'])).toEqual(['andes']);
    expect(startingEngines(PFLOW.engines, [])).toEqual([]);
  });
});
