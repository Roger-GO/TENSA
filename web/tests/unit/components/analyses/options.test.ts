import { describe, expect, it } from 'vitest';
import {
  bestMatch,
  groupedAnalyses,
  installCommandIn,
  pastedRows,
  readOption,
  readOptions,
  readinessText,
  shortNumber,
  startingEngines,
  unmetNeeds,
  withoutWaiting,
} from '@/components/analyses/options';
import {
  ANALYSES,
  CONTINGENCY,
  PFLOW,
  SERIES,
  THREE_PHASE,
  cell,
  UNBALANCED,
  engineOf,
  option,
} from '../../helpers/analyses';

const [loadScale, stepMin] = SERIES.options as [
  (typeof SERIES.options)[number],
  (typeof SERIES.options)[number],
];

describe('readOption', () => {
  it('sends nothing for an option left as it came, or emptied again', () => {
    expect(readOption(stepMin, undefined)).toEqual({});
    expect(readOption(stepMin, '  ')).toEqual({});
  });

  it('holds back a required option without a value', () => {
    expect(readOption(loadScale, undefined).error).toBeDefined();
    expect(readOption(loadScale, '').error).toBeDefined();
    // A required option the server has a value for is not missing.
    expect(readOption({ ...loadScale, default: [1] }, undefined)).toEqual({});
  });

  it('reads numbers within their limits', () => {
    expect(readOption(stepMin, '15')).toEqual({ value: 15 });
    expect(readOption(stepMin, '1e-3').error).toBe('Must be 0.01 or more.');
    expect(readOption(stepMin, 'soon').error).toBe('Enter a number.');
    const iterations = option('n', 'N', 'integer', { minimum: 1, maximum: 50 });
    expect(readOption(iterations, '2.5').error).toBe('Enter a whole number.');
    expect(readOption(iterations, '51').error).toBe('Must be 50 or less.');
  });

  it('reads a list of numbers however it is separated, and names the one that is wrong', () => {
    expect(readOption(loadScale, '1, 0.9\n0.8\t1.1; 1')).toEqual({ value: [1, 0.9, 0.8, 1.1, 1] });
    expect(readOption(loadScale, '1 x 2').error).toBe('Value 2 ("x"): Enter a number.');
    expect(readOption(loadScale, '1 -1').error).toBe('Value 2 ("-1"): Must be 0 or more.');
  });

  it('keeps false apart from not set', () => {
    expect(readOption(option('f', 'F', 'flag'), false)).toEqual({ value: false });
    expect(readOption(option('f', 'F', 'flag'), undefined)).toEqual({});
  });

  it('reads rows by the kind of each column, and an all-empty list as none', () => {
    const shares = THREE_PHASE.options[0]!;
    expect(readOption(shares, [{ key: 'load:3-1', a: '0.5', b: '0.3', c: '0.2' }, {}])).toEqual({
      value: [{ key: 'load:3-1', a: 0.5, b: 0.3, c: 0.2 }],
    });
    expect(readOption(shares, [{ key: 'load:3-1', a: 'half' }]).error).toBe(
      'Row 1: Phase a must be a number.',
    );
    expect(readOption(shares, [{}]).error).toBeDefined();
    expect(readOption(shares, [{ a: '1' }])).toEqual({
      error: 'Row 1: Load has to be given.',
      cell: { row: 0, column: 'key' },
    });
  });

  it('gathers the values and the errors of a form', () => {
    expect(readOptions(SERIES.options, { step_min: '30', generation_follows: false })).toEqual({
      values: { step_min: 30, generation_follows: false },
      errors: { load_scale: expect.any(String) as string },
      cells: {},
    });
  });
});

describe('the words of the form', () => {
  it('rounds a default that has no short decimal', () => {
    expect(shortNumber(1 / 120)).toBe('0.0083333');
    expect(shortNumber(1e-9)).toBe('1e-9');
  });

  it('finds the install command in a reason', () => {
    expect(installCommandIn('VeraGrid is not installed (pip install "tensa[veragrid]").')).toBe(
      'pip install "tensa[veragrid]"',
    );
    expect(installCommandIn('Run pip install tensa[sienna], then restart.')).toBe(
      'pip install tensa[sienna]',
    );
    expect(installCommandIn('No Julia was found.')).toBeNull();
  });

  it('says whether an analysis can run', () => {
    expect(readinessText(CONTINGENCY)).toBe('Ready');
    expect(readinessText(UNBALANCED)).toBe('Needs 1 value');
    const more = UNBALANCED.missing.map((entry) => ({ ...entry, values: 3 }));
    expect(readinessText({ ...UNBALANCED, missing: [...more, ...more] })).toBe('Needs 6 values');
    // What no value meets is named instead.
    const other = UNBALANCED.missing.map((entry) => ({ ...entry, values: 0 }));
    expect(readinessText({ ...UNBALANCED, missing: other })).toBe('Needs machine impedance');
    expect(readinessText({ ...PFLOW, engines: [engineOf('andes', { available: false })] })).toBe(
      'Not available',
    );
  });

  it('reads pasted rows with tabs or commas, a flag as a word or a digit', () => {
    const columns = [...THREE_PHASE.options[0]!.columns.slice(0, 2), cell('on', 'On', 'flag')];
    expect(pastedRows('load:3-1\t0.5\ttrue\r\n\nload:4-1, 0.4, 0\n', columns)).toEqual([
      { key: 'load:3-1', a: '0.5', on: true },
      { key: 'load:4-1', a: '0.4', on: false },
    ]);
  });
});

describe('startingEngines', () => {
  it('starts on the open session, else on the first one there is', () => {
    expect(startingEngines(PFLOW.engines, undefined, 'andes')).toEqual(['andes']);
    expect(startingEngines(CONTINGENCY.engines, undefined, 'andes')).toEqual(['sienna']);
  });

  it('takes one that has been started, and a slow one only where there is no other', () => {
    const both = ['sienna', 'pandapower', 'veragrid'].map((engine) => engineOf(engine));
    expect(startingEngines(both, undefined, 'andes', [], ['sienna'])).toEqual(['pandapower']);
    expect(startingEngines(both, undefined, 'andes', ['veragrid'], ['sienna'])).toEqual([
      'veragrid',
    ]);
    expect(startingEngines(both, undefined, 'andes', ['sienna'], ['sienna'])).toEqual(['sienna']);
    expect(startingEngines(both, undefined, 'sienna', [], ['sienna'])).toEqual(['sienna']);
    expect(startingEngines(both.slice(0, 1), undefined, 'andes', [], ['sienna'])).toEqual([
      'sienna',
    ]);
    expect(startingEngines([], undefined, 'andes')).toEqual([]);
  });

  it('leaves out one that waits for something the case lacks, unless they all do', () => {
    const both = ['andes', 'veragrid'].map((engine) => engineOf(engine));
    const lacks = new Map([['andes', 'It needs a cost.']]);
    expect(startingEngines(both, undefined, 'andes', ['andes'], [], lacks)).toEqual(['veragrid']);
    const all = new Map([...lacks, ['veragrid', 'It needs a limit.']]);
    expect(startingEngines(both, undefined, 'andes', [], [], all)).toEqual(['andes']);
    // One that was ticked on this case stays: its form is what takes what it needs.
    expect(startingEngines(both, ['andes'], 'andes', [], [], lacks)).toEqual(['andes']);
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
      engines: ['andes'],
    };
    const other = { ...need, id: 'm', when: 'with an AC network', engines: ['veragrid'] };
    const analysis = { ...PFLOW, conditional: [need, other] as never };
    expect([...unmetNeeds(analysis)]).toEqual([['andes', 'It needs a cost.']]);
  });

  it('keeps the last choice, without what is no longer installed, and an empty one', () => {
    expect(startingEngines(PFLOW.engines, ['pandapower', 'veragrid'], 'andes')).toEqual([
      'pandapower',
    ]);
    expect(startingEngines(PFLOW.engines, ['veragrid'], 'andes')).toEqual(['andes']);
    expect(startingEngines(PFLOW.engines, [], 'andes')).toEqual([]);
  });
});

describe('bestMatch', () => {
  const named = (...labels: string[]) =>
    labels.map((label) => ({ ...PFLOW, label, routine: label as never }));
  const best = (search: string, ...labels: string[]) => bestMatch(named(...labels), search)?.label;

  it('takes the name itself before one that begins with it, wherever they stand', () => {
    expect(
      best('power flow', 'Optimal power flow', 'Power flow over time', 'Three-phase', 'Power flow'),
    ).toBe('Power flow');
    expect(best('  Power  FLOW ', 'Optimal power flow', 'Power flow')).toBe('Power flow');
  });

  it('takes a name that begins with what is typed before one that has it inside', () => {
    expect(best('fault', 'Unbalanced fault', 'Fault level')).toBe('Fault level');
    // A word of the name before a part of a word.
    expect(best('eig', 'Reweighing', 'Modes, eig')).toBe('Modes, eig');
    expect(best('flow optimal', 'Something else', 'Optimal power flow')).toBe('Optimal power flow');
  });

  it('is the first found where only the description has it, and none for no search', () => {
    expect(best('losses', 'One', 'Two')).toBe('One');
    expect(best(' ', 'One')).toBeUndefined();
    expect(best('one')).toBeUndefined();
  });
});

describe('groupedAnalyses', () => {
  const find = (search: string) =>
    groupedAnalyses(ANALYSES, search, (engine) => engine).map(({ group, analyses }) => [
      group,
      analyses.map((entry) => entry.routine),
    ]);

  it('keeps the groups in the order of the server', () => {
    expect(find('').map(([group]) => group)).toEqual([
      'Power flow',
      'Dynamics',
      'Faults',
      'Voltage stability',
      'Security',
      'Protection',
    ]);
  });

  it('finds an analysis by its words, its group or an engine of it', () => {
    expect(find('three phase')).toEqual([['Power flow', ['pflow_3ph']]]);
    expect(find('security')).toEqual([['Security', ['contingency']]]);
    expect(find('sienna').flat(2)).toEqual(['Dynamics', 'tds', 'Security', 'contingency']);
    expect(find('nothing like it')).toEqual([]);
  });
});
