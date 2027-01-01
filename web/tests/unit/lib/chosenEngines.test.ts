/**
 * The engines an analysis is set to, and where a run of it goes: to the routine of the one
 * engine that has it, or to the form of the list for several, or for one without it.
 */
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import {
  chosenEnginesNow,
  engineField,
  engineForOpNow,
  enginesWithRoutine,
  runEngineNow,
  runsAsStudy,
} from '@/lib/chosenEngines';
import { useAnalysesStore } from '@/store/analyses';
import { useSessionStore } from '@/store/session';
import { PFLOW, engineOf } from '../helpers/analyses';
import { chooseEngines, engineEntry, engineList, forgetEngines } from '../helpers/engines';

const ONE = engineEntry('one', { routines: ['pflow', 'cpf'], ops: ['run_cpf', 'run_cpf_qv'] });
const TWO = engineEntry('two', { routines: ['pflow'], ops: ['network_matrix'] });
const GONE = engineEntry('gone', { routines: ['pflow'], available: false });
const ALL = engineList(GONE, ONE, TWO);

beforeEach(() => useSessionStore.setState({ engines: ALL }));
afterEach(forgetEngines);

describe('the engines of an analysis', () => {
  it('start on the first that is here and has it, and are the ones chosen last after that', () => {
    expect(enginesWithRoutine(ALL, 'pflow')).toEqual(['one', 'two']);
    expect(chosenEnginesNow('pflow')).toEqual(['one']);
    useAnalysesStore.setState({ engines: { pflow: ['two', 'one'] } });
    expect(chosenEnginesNow('pflow')).toEqual(['two', 'one']);
    expect(chosenEnginesNow('cpf')).toEqual(['one']);
  });

  it('are read off the analysis where the server has listed it, which knows more', () => {
    useAnalysesStore.setState({
      listed: [{ ...PFLOW, engines: [engineOf('three'), engineOf('one')] }],
    });
    expect(chosenEnginesNow('pflow')).toEqual(['three']);
  });

  it('are none before anything is known of the engines', () => {
    useSessionStore.setState({ engines: null });
    expect(chosenEnginesNow('pflow')).toEqual([]);
    expect(engineField(runEngineNow('pflow'))).toEqual({});
  });
});

describe('where a run goes', () => {
  it('goes to the routine of the one engine that has it', () => {
    chooseEngines('pflow', ['two'], ONE, TWO);
    expect(runEngineNow('pflow')).toBe('two');
    expect(engineField(runEngineNow('pflow'))).toEqual({ engine: 'two' });
    expect(runsAsStudy('pflow', ['two'], ALL)).toBe(false);
  });

  it('goes to the form of the list for several engines, and for one without the routine', () => {
    chooseEngines('pflow', ['one', 'two'], ONE, TWO);
    expect(runEngineNow('pflow')).toBeNull();
    expect(runsAsStudy('pflow', ['one', 'two'], ALL)).toBe(true);
    expect(runsAsStudy('cpf', ['two'], ALL)).toBe(true);
    expect(runsAsStudy('pflow', [], ALL)).toBe(false);
  });
});

describe('the engine of one op', () => {
  it('is a chosen one that has it, else any that has it, else none', () => {
    chooseEngines('cpf', ['two', 'one'], ONE, TWO);
    expect(engineForOpNow('cpf', 'run_cpf_qv')).toBe('one');
    const both = engineEntry('both', { routines: ['pflow'], ops: ['network_matrix'] });
    chooseEngines('pflow', ['both'], TWO, both);
    expect(engineForOpNow('pflow', 'network_matrix')).toBe('both');
    chooseEngines('pflow', ['one'], ONE, TWO);
    expect(engineForOpNow('pflow', 'network_matrix')).toBe('two');
    expect(engineForOpNow('pflow', 'run_uc')).toBeNull();
  });
});
