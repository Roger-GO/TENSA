/**
 * elementKinds: the one list of what can be added, which the Add element
 * form's Kind picker and the Components palette both show, how it is grouped,
 * and what a search of the palette keeps.
 */
import { describe, it, expect } from 'vitest';

import {
  allElementKinds,
  ELEMENT_KINDS,
  groupElementKinds,
  searchElementKinds,
} from '@/components/elements/elementKinds';
import { TOPOLOGY_SCHEMA } from '../../helpers/topologySchema';

const values = (kinds: readonly { value: string }[]) => kinds.map((k) => k.value);

describe('ELEMENT_KINDS', () => {
  it('lists each kind once, in the order the picker and the palette show them', () => {
    expect(values(ELEMENT_KINDS)).toEqual([
      'Bus',
      'Line',
      'Transformer2W',
      'PV',
      'Slack',
      'GENROU',
      'GENSAL',
      'GENCLS',
      'IEEEX1',
      'ESDC2A',
      'EXST1',
      'SEXS',
      'TGOV1',
      'HYGOV',
      'IEEEG1',
      'ESD1',
      'PQ',
      'ZIP',
      'Shunt',
    ]);
  });

  it('adds a transformer as an ANDES Line at its nominal ratio, marked as a transformer', () => {
    const transformer = ELEMENT_KINDS.find((k) => k.value === 'Transformer2W');
    expect(transformer).toMatchObject({ submitModel: 'Line', defaultParams: { tap: 1, trans: 1 } });
    // Every other kind is added as the model it is named after.
    for (const kind of ELEMENT_KINDS) {
      if (kind.value !== 'Transformer2W') expect(kind.submitModel).toBe(kind.value);
    }
  });

  it('describes every kind in a sentence or two the palette can show under its name', () => {
    for (const kind of ELEMENT_KINDS) {
      expect(kind.description, kind.value).toMatch(/^[A-Z].*\.$/);
      // Short enough to read at a glance in a sidebar at its narrowest.
      expect(kind.description.length, kind.value).toBeLessThanOrEqual(90);
    }
  });

  it('says what a kind needs first when it cannot stand alone', () => {
    const description = (value: string) =>
      ELEMENT_KINDS.find((k) => k.value === value)?.description ?? '';
    for (const value of ['GENROU', 'GENCLS', 'ESD1']) {
      expect(description(value)).toContain('Needs a generator on its bus.');
    }
    expect(description('ZIP')).toContain('Needs that load.');
    for (const value of ['IEEEX1', 'ESDC2A', 'EXST1', 'SEXS']) {
      expect(description(value)).toContain('Regulates the voltage of a machine.');
    }
    for (const value of ['TGOV1', 'IEEEG1']) {
      expect(description(value)).toContain('Regulates the speed of a machine.');
    }
  });
});

describe('groupElementKinds', () => {
  it('groups the whole list as the Kind picker does, each group where it first appears', () => {
    expect(
      groupElementKinds(ELEMENT_KINDS).map(({ group, kinds }) => [group, values(kinds)]),
    ).toEqual([
      ['Network', ['Bus', 'Line']],
      ['Transformers', ['Transformer2W']],
      ['Generators', ['PV', 'Slack', 'GENROU', 'GENSAL', 'GENCLS']],
      ['Exciters', ['IEEEX1', 'ESDC2A', 'EXST1', 'SEXS']],
      ['Governors', ['TGOV1', 'HYGOV', 'IEEEG1']],
      ['Storage', ['ESD1']],
      ['Loads', ['PQ', 'ZIP']],
      ['Shunts', ['Shunt']],
    ]);
  });

  it('leaves out a group none of the kinds is in, and gives nothing for no kinds', () => {
    const some = ELEMENT_KINDS.filter((k) => k.value === 'ZIP' || k.value === 'Bus');
    expect(groupElementKinds(some).map(({ group, kinds }) => [group, values(kinds)])).toEqual([
      ['Network', ['Bus']],
      ['Loads', ['ZIP']],
    ]);
    expect(groupElementKinds([])).toEqual([]);
  });
});

describe('searchElementKinds', () => {
  it('keeps every kind for an empty query, or one of only spaces', () => {
    expect(searchElementKinds('')).toEqual(ELEMENT_KINDS);
    expect(searchElementKinds('   ')).toEqual(ELEMENT_KINDS);
  });

  it('finds a kind by its name or its model, whatever the case', () => {
    expect(values(searchElementKinds('genrou'))).toEqual(['GENROU']);
    expect(values(searchElementKinds('Slack'))).toEqual(['Slack']);
    expect(values(searchElementKinds('  TRANSFORMER '))).toEqual(['Transformer2W']);
    expect(values(searchElementKinds('zip'))).toEqual(['ZIP']);
  });

  it('finds the kinds of a group by the name of the group', () => {
    expect(values(searchElementKinds('generators'))).toEqual([
      'PV',
      'Slack',
      'GENROU',
      'GENSAL',
      'GENCLS',
    ]);
    expect(values(searchElementKinds('storage'))).toEqual(['ESD1']);
    expect(values(searchElementKinds('load'))).toEqual(['PQ', 'ZIP']);
  });

  it('finds a kind by another word it is known under', () => {
    expect(values(searchElementKinds('avr'))).toEqual(['IEEEX1', 'ESDC2A', 'EXST1', 'SEXS']);
    expect(values(searchElementKinds('battery'))).toEqual(['ESD1']);
    expect(values(searchElementKinds('bess'))).toEqual(['ESD1']);
    expect(values(searchElementKinds('swing'))).toEqual(['Slack']);
    expect(values(searchElementKinds('capacitor'))).toEqual(['Shunt']);
    expect(values(searchElementKinds('machine'))).toEqual(['GENROU', 'GENSAL', 'GENCLS']);
    expect(values(searchElementKinds('turbine'))).toEqual(['TGOV1', 'HYGOV', 'IEEEG1']);
    expect(values(searchElementKinds('branch'))).toEqual(['Line', 'Transformer2W']);
  });

  it('keeps only the kinds that hold every word typed', () => {
    expect(values(searchElementKinds('pv gen'))).toEqual(['PV']);
    expect(values(searchElementKinds('exciter static'))).toEqual(['EXST1']);
    expect(values(searchElementKinds('load dynamic'))).toEqual(['ZIP']);
    expect(searchElementKinds('exciter governor')).toEqual([]);
  });

  it('does not search the descriptions: most of them name a bus or a generator', () => {
    expect(values(searchElementKinds('bus'))).toEqual(['Bus']);
    expect(values(searchElementKinds('line'))).toEqual(['Line']);
    expect(values(searchElementKinds('slack'))).toEqual(['Slack']);
  });

  it('keeps nothing for a word no kind is known under', () => {
    expect(searchElementKinds('flux capacitor')).toEqual([]);
  });
});

describe('every model the server lists', () => {
  const all = allElementKinds(TOPOLOGY_SCHEMA);
  const sections = groupElementKinds(all, true);

  it('puts a common kind where the other models of its group are, as well as in its own', () => {
    // The battery is under Storage and, with the other resources of its sort, under
    // Distributed resources.
    const placesOf = (value: string) =>
      sections.filter((s) => values(s.kinds).includes(value)).map((s) => s.group);
    expect(placesOf('ESD1')).toEqual(['Storage', 'Distributed resources']);
    for (const kind of ELEMENT_KINDS) {
      const sort = TOPOLOGY_SCHEMA.kinds?.[kind.submitModel]?.group;
      for (const model of all.slice(ELEMENT_KINDS.length)) {
        if (TOPOLOGY_SCHEMA.kinds?.[model.value]?.group === sort) {
          expect(placesOf(kind.value), kind.value).toContain(model.group);
        }
      }
    }
    expect(values(searchElementKinds('distributed resources', all))).toContain('ESD1');
  });

  it('has an entry in a group that says what it is, and the common kinds come first', () => {
    expect(all.slice(0, ELEMENT_KINDS.length)).toEqual(ELEMENT_KINDS);
    const models = new Set(all.map((k) => k.submitModel));
    for (const model of Object.keys(TOPOLOGY_SCHEMA.models)) {
      expect(models, model).toContain(model);
    }
    // A group of ANDES that has no place in the list would end up here.
    expect(all.filter((k) => k.group === 'Other models')).toEqual([]);
    for (const kind of all) expect(kind.description, kind.value).not.toBe('');
  });

  it('is found by its name, and by what kind of thing it is', () => {
    for (const kind of all) {
      expect(values(searchElementKinds(kind.value, all)), kind.value).toContain(kind.value);
    }
    const stabilisers = searchElementKinds('pss', all);
    expect(values(stabilisers)).toEqual(expect.arrayContaining(['IEEEST', 'ST2CUT', 'PSS2A']));
    expect(new Set(stabilisers.map((k) => k.group)).size).toBe(1);
    expect(values(searchElementKinds('pitch', all))).toContain('WTPTA1');
  });

  it('is the common list alone while the schema is not in', () => {
    expect(allElementKinds(undefined)).toBe(ELEMENT_KINDS);
  });
});

describe('the order of what a search finds', () => {
  const kind = (label: string, info = '') => ({
    ...ELEMENT_KINDS[0]!,
    label,
    value: label,
    keywords: [],
    info,
  });

  it('puts the kind called what was typed first, then what starts with it', () => {
    const kinds = [kind('Toggle', 'Switches a line.'), kind('LineRating'), kind('Line')];
    expect(searchElementKinds('line', kinds).map((k) => k.label)).toEqual([
      'Line',
      'LineRating',
      'Toggle',
    ]);
  });
});
