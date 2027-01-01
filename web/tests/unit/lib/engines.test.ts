/**
 * Tests for `lib/engines.ts`: the label an engine is shown by, and what a run of
 * each engine takes, read off the engines list.
 */
import { describe, expect, it } from 'vitest';
import {
  engineLabel,
  engineLoadModels,
  enginePflowMethods,
  engineRoutineOptions,
  engineStreams,
  engineTakesPflowField,
  engineTakesTdsField,
  engineVersionsLine,
  enginesWithOp,
} from '@/lib/engines';
import type { EngineCapabilities, EngineList } from '@/api/types';
import { engineEntry, engineList } from '../helpers/engines';

const makeEngine = (name: string, routines: string[]) => engineEntry(name, { routines });

describe('engineLabel', () => {
  it('names andes ANDES and sienna Sienna', () => {
    expect(engineLabel('andes')).toBe('ANDES');
    expect(engineLabel('sienna')).toBe('Sienna');
  });

  it('shows any other engine by its own name', () => {
    expect(engineLabel('psse')).toBe('psse');
  });
});

describe('enginePflowMethods', () => {
  const withMethods = (name: string, methods: string[]): EngineCapabilities => ({
    ...makeEngine(name, ['pflow']),
    routine_options: { pflow: { methods } },
  });

  it('answers the methods of the engine’s pflow routine options', () => {
    const engines: EngineList = {
      engines: [
        withMethods('andes', ['NR', 'dishonest', 'NK']),
        withMethods('sienna', ['ac', 'dc', 'ptdf-dc']),
      ],
    };
    expect(enginePflowMethods(engines, 'sienna')).toEqual(['ac', 'dc', 'ptdf-dc']);
    expect(enginePflowMethods(engines, 'andes')).toEqual(['NR', 'dishonest', 'NK']);
  });

  it('answers null when the list is not loaded, the engine is not named, or the entry has no methods', () => {
    const engines: EngineList = { engines: [withMethods('andes', ['NR'])] };
    expect(enginePflowMethods(undefined, 'andes')).toBeNull();
    expect(enginePflowMethods(null, 'andes')).toBeNull();
    expect(enginePflowMethods(engines, null)).toBeNull();
    expect(enginePflowMethods(engines, 'sienna')).toBeNull();
    expect(enginePflowMethods({ engines: [makeEngine('andes', ['pflow'])] }, 'andes')).toBeNull();
  });

  it('answers null for an entry whose methods are not an array of strings', () => {
    const bad = {
      ...makeEngine('andes', ['pflow']),
      routine_options: { pflow: { methods: 'NR' } },
    } as unknown as EngineCapabilities;
    expect(enginePflowMethods({ engines: [bad] }, 'andes')).toBeNull();
  });
});

describe('enginesWithOp', () => {
  it('names the engines here that have it, in the server’s order', () => {
    const engines = engineList(
      engineEntry('andes', { ops: ['bus_admittance_matrix'] }),
      engineEntry('sienna', { ops: ['network_matrix'] }),
      engineEntry('veragrid', { ops: ['network_matrix'] }),
      engineEntry('pandapower', { ops: ['network_matrix'], available: false }),
    );
    expect(enginesWithOp(engines, 'network_matrix')).toEqual(['sienna', 'veragrid']);
    expect(enginesWithOp(engines, 'run_uc')).toEqual([]);
  });

  it('names none while the engines are not known', () => {
    expect(enginesWithOp(null, 'network_matrix')).toEqual([]);
    expect(enginesWithOp(undefined, 'network_matrix')).toEqual([]);
  });
});

describe('engineTakesPflowField', () => {
  const list = engineList(
    engineEntry('one', { routine_options: { pflow: { fields: ['distributed_slack'] } } }),
    engineEntry('two', { routine_options: { pflow: { methods: ['ac'] } } }),
  );

  it('goes by the fields the engine lists, and by none where it lists none', () => {
    expect(engineTakesPflowField(list, 'one', 'distributed_slack')).toBe(true);
    expect(engineTakesPflowField(list, 'one', 'linesearch')).toBe(false);
    expect(engineTakesPflowField(list, 'two', 'linesearch')).toBe(false);
  });

  it('is true until the list is loaded', () => {
    expect(engineTakesPflowField(null, 'one', 'linesearch')).toBe(true);
    expect(engineTakesPflowField(list, null, 'linesearch')).toBe(true);
  });
});

describe('engineStreams', () => {
  it('is what the engine says of its time-domain runs, and true until it is known', () => {
    const list = engineList(
      engineEntry('one', { routine_options: { tds: { streaming: true } } }),
      engineEntry('two', { routine_options: { tds: { streaming: false } } }),
    );
    expect(engineStreams(list, 'one')).toBe(true);
    expect(engineStreams(list, 'two')).toBe(false);
    expect(engineStreams(null, 'two')).toBe(true);
  });
});

describe('engineVersionsLine', () => {
  it('answers null for an absent or empty map', () => {
    expect(engineVersionsLine('andes', undefined)).toBeNull();
    expect(engineVersionsLine('andes', {})).toBeNull();
  });

  it("answers ANDES's one package", () => {
    expect(engineVersionsLine('andes', { andes: '1.9.3' })).toBe('1.9.3');
  });

  it('puts julia first, then the packages alphabetically, joined with a comma', () => {
    // The expected string is written out by hand: julia, then PowerFlows,
    // PowerNetworkMatrices, PowerSimulations, PowerSystems alphabetically.
    const versions = {
      PowerSystems: '5.12.5',
      julia: '1.11.3',
      PowerSimulationsDynamics: '0.18.1',
      PowerFlows: '0.16.4',
      PowerNetworkMatrices: '0.15.2',
    };
    expect(engineVersionsLine('sienna', versions)).toBe(
      'julia 1.11.3, PowerFlows 0.16.4, PowerNetworkMatrices 0.15.2, ' +
        'PowerSimulationsDynamics 0.18.1, PowerSystems 5.12.5',
    );
  });
});

describe('engineRoutineOptions', () => {
  function siennaWithRoutineOptions(): EngineList {
    const sienna = {
      ...makeEngine('sienna', ['matrices', 'pflow', 'eig', 'tds']),
      routine_options: {
        pflow: { methods: ['ac', 'dc', 'ptdf-dc'] },
        tds: {
          streaming: true,
          abort: true,
          disturbances: ['branch_trip', 'bus_fault', 'gen_trip'],
          options: { load_model: ['impedance', 'power', 'as-case'] },
        },
      },
    } as unknown as EngineCapabilities;
    return { engines: [makeEngine('andes', ['pflow', 'tds', 'eig', 'cpf', 'se']), sienna] };
  }

  it('returns the tds block of an engine that carries one', () => {
    expect(engineRoutineOptions(siennaWithRoutineOptions(), 'sienna', 'tds')).toEqual({
      streaming: true,
      abort: true,
      disturbances: ['branch_trip', 'bus_fault', 'gen_trip'],
      options: { load_model: ['impedance', 'power', 'as-case'] },
    });
  });

  it('returns null for a routine the block does not name, and for an engine with no block', () => {
    expect(engineRoutineOptions(siennaWithRoutineOptions(), 'sienna', 'eig')).toBeNull();
    expect(engineRoutineOptions(siennaWithRoutineOptions(), 'andes', 'tds')).toBeNull();
  });

  it('returns null when the list is not loaded or the engine is null', () => {
    expect(engineRoutineOptions(undefined, 'sienna', 'tds')).toBeNull();
    expect(engineRoutineOptions(null, 'sienna', 'tds')).toBeNull();
    expect(engineRoutineOptions(siennaWithRoutineOptions(), null, 'tds')).toBeNull();
  });
});

describe('engineTakesTdsField', () => {
  const list = {
    engines: [
      { ...makeEngine('andes', ['tds']), routine_options: { tds: { fields: ['vars'] } } },
      { ...makeEngine('sienna', ['tds']), routine_options: { tds: { streaming: true } } },
    ],
  } as unknown as EngineList;

  it('goes by the fields the engine lists, and by none where it lists none', () => {
    expect(engineTakesTdsField(list, 'andes', 'vars')).toBe(true);
    expect(engineTakesTdsField(list, 'andes', 'integrator')).toBe(false);
    expect(engineTakesTdsField(list, 'sienna', 'vars')).toBe(false);
  });

  it('is true until the list is loaded', () => {
    expect(engineTakesTdsField(null, 'andes', 'integrator')).toBe(true);
    expect(engineTakesTdsField(list, null, 'integrator')).toBe(true);
  });
});

describe('engineLoadModels', () => {
  const engines: EngineList = {
    engines: [
      makeEngine('andes', ['pflow', 'tds', 'eig']),
      {
        ...makeEngine('sienna', ['pflow', 'eig', 'tds']),
        routine_options: {
          tds: {
            streaming: true,
            abort: true,
            disturbances: ['branch_trip', 'bus_fault', 'gen_trip'],
            options: { load_model: ['impedance', 'power', 'as-case'] },
          },
        },
      } as unknown as EngineCapabilities,
    ],
  };

  it("returns the server's list, in its order, for an engine that takes one", () => {
    expect(engineLoadModels(engines, 'sienna')).toEqual(['impedance', 'power', 'as-case']);
  });

  it('returns null for ANDES and for an unloaded list', () => {
    expect(engineLoadModels(engines, 'andes')).toBeNull();
    expect(engineLoadModels(undefined, 'sienna')).toBeNull();
    expect(engineLoadModels(engines, null)).toBeNull();
  });
});
