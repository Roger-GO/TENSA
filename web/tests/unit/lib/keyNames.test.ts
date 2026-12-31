import { describe, expect, it } from 'vitest';
import { elementsByKey } from '@/lib/elementKeys';
import { nameOfKey, namedKey, namesIn, withNames } from '@/lib/keyNames';
import { RING } from '../helpers/analyses';

const elements = elementsByKey(RING);

describe('the names beside the keys', () => {
  it('names an element the case has a name for, and leaves the key of one it has none for', () => {
    expect(namedKey('bus:1', elements)).toBe('North (bus:1)');
    // Bus 3 goes by its number, which is no name, and no case has bus 99.
    expect(nameOfKey('bus:3', elements)).toBe('');
    expect(namedKey('bus:3', elements)).toBe('bus:3');
    expect(namedKey('bus:99', elements)).toBe('bus:99');
  });

  it('puts them into a sentence, whatever stands round the key', () => {
    expect(withNames('The largest is 2 % at bus:1.', elements)).toBe(
      'The largest is 2 % at North (bus:1).',
    );
    expect(withNames('Active power at bus:1, bus:2: no value', elements)).toBe(
      'Active power at North (bus:1), South (bus:2): no value',
    );
    expect(withNames('bus:10 and bus:3', elements)).toBe('bus:10 and bus:3');
    expect(withNames('Method: Newton', elements)).toBe('Method: Newton');
  });

  it('gives the names of every key in a text, for a cell that holds several', () => {
    expect(namesIn('bus:1, bus:2', elements)).toBe('North, South');
    expect(namesIn('bus:2|bus:3', elements)).toBe('South');
    expect(namesIn('hour 4', elements)).toBe('');
  });
});
