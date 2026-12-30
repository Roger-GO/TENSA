/** The places of an analysis as tables, what is typed in them and what is pasted. */
import { describe, expect, it } from 'vitest';
import {
  isBlock,
  pasteInto,
  placesOnce,
  readFill,
  suggestionGroups,
  tablesOf,
  takeSuggestions,
  textForAll,
} from '@/components/analyses/needs';
import { need, place } from '../../helpers/analysisNeeds';

const NORTH = place('gen:1-1', 'cost_c1', { name: 'North' });
const SOUTH = place('gen:2-1', 'cost_c1', { name: 'South' });
const NORTH_MAX = place('gen:1-1', 'p_max_mw', {
  name: 'North',
  suggestion: { value: 80, source: 'its rated power' },
});
const SOUTH_MAX = place('gen:2-1', 'p_max_mw', {
  name: 'South',
  suggestion: { value: 62.5, source: 'its rated power' },
});
const BUS = place('bus:4', 'type', {
  kind: 'bus',
  choice: { value: 'ref', label: 'Make it the reference bus' },
});

describe('the tables', () => {
  it('have a table for each kind, a row for each element and a column for each field', () => {
    const [generators, buses] = tablesOf([NORTH, BUS, SOUTH, NORTH_MAX]);
    expect(generators?.kind).toBe('generator');
    expect(generators?.columns.map((one) => one.field)).toEqual(['cost_c1', 'p_max_mw']);
    expect(generators?.rows.map((row) => [row.key, [...row.places.keys()]])).toEqual([
      ['gen:1-1', ['cost_c1', 'p_max_mw']],
      ['gen:2-1', ['cost_c1']],
    ]);
    expect(buses?.rows.map((row) => row.key)).toEqual(['bus:4']);
  });

  it('take a value two needs wait for once', () => {
    expect(placesOnce([need('cost', [NORTH, SOUTH]), need('other', [NORTH])])).toEqual([
      NORTH,
      SOUTH,
    ]);
  });
});

describe('what is typed', () => {
  it('is sent by key and field, a choice as its value, and nothing for an empty field', () => {
    const read = readFill([NORTH, SOUTH, NORTH_MAX, BUS], {
      'gen:1-1|cost_c1': ' 20.5 ',
      'gen:2-1|cost_c1': '  ',
      'gen:1-1|p_max_mw': '0',
      'bus:4|type': 'ref',
    });
    expect(read.values).toEqual({
      'gen:1-1': { cost_c1: 20.5, p_max_mw: 0 },
      'bus:4': { type: 'ref' },
    });
    expect(read.count).toBe(3);
    expect(read.errors).toEqual({});
  });

  it('is refused where it is no number', () => {
    const read = readFill([NORTH, SOUTH], {
      'gen:1-1|cost_c1': '20 USD',
      'gen:2-1|cost_c1': '31',
    });
    expect(read.errors).toEqual({ 'gen:1-1|cost_c1': 'Enter a number.' });
    expect(read.values).toEqual({ 'gen:2-1': { cost_c1: 31 } });
  });

  it('goes in every row of its column with a value for all', () => {
    const [table] = tablesOf([NORTH, SOUTH, NORTH_MAX]);
    expect(textForAll(table!, 'cost_c1', '18')).toEqual({
      'gen:1-1|cost_c1': '18',
      'gen:2-1|cost_c1': '18',
    });
    // A choice is taken with its button, and no typed text is one.
    const [buses] = tablesOf([BUS]);
    expect(textForAll(buses!, 'type', '18')).toEqual({});
  });
});

describe('suggestions', () => {
  it('are told by column and source, and left out once a value is there', () => {
    const [table] = tablesOf([NORTH, NORTH_MAX, SOUTH_MAX]);
    const [group, ...more] = suggestionGroups(table!, {});
    expect(more).toEqual([]);
    expect(group?.source).toBe('its rated power');
    expect(takeSuggestions(group!.places)).toEqual({
      'gen:1-1|p_max_mw': '80',
      'gen:2-1|p_max_mw': '62.5',
    });
    const left = suggestionGroups(table!, { 'gen:1-1|p_max_mw': '70' });
    expect(left.map((one) => one.places)).toEqual([[SOUTH_MAX]]);
  });
});

describe('a paste', () => {
  const [table] = tablesOf([NORTH, SOUTH, NORTH_MAX]);

  it('fills down and across from the cell it is in, with the line ends of a spreadsheet', () => {
    expect(pasteInto(table!, 0, 0, '20\t80\r\n31\t\r\n')).toEqual({
      drafts: { 'gen:1-1|cost_c1': '20', 'gen:1-1|p_max_mw': '80', 'gen:2-1|cost_c1': '31' },
      left: 0,
    });
  });

  it('counts what had no field: past the table, and where the case has a value', () => {
    expect(pasteInto(table!, 1, 0, '31\t62.5\t9\n40')).toEqual({
      drafts: { 'gen:2-1|cost_c1': '31' },
      left: 3,
    });
  });

  it('leaves what is there where a cell is empty', () => {
    expect(pasteInto(table!, 0, 0, '\n31').drafts).toEqual({ 'gen:2-1|cost_c1': '31' });
  });

  it('is a block only with more than one cell', () => {
    expect(isBlock('20')).toBe(false);
    expect(isBlock('20\r\n')).toBe(false);
    expect(isBlock('20\r\n31')).toBe(true);
    expect(isBlock('20\t31')).toBe(true);
  });
});
