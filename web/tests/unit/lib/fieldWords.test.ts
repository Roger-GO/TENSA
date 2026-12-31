/**
 * Sentences outside a form name a value as the form does, whichever of its two
 * names the step of Undo or the request had.
 */
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import type { TopologySchema } from '@/api/types';
import { describeStep } from '@/lib/editSteps';
import { rememberFieldWords, wordsFor } from '@/lib/fieldWords';
import { staleResultsText } from '@/lib/staleWording';
import { TOPOLOGY_SCHEMA } from '../helpers/topologySchema';

beforeEach(() => rememberFieldWords(TOPOLOGY_SCHEMA));
afterEach(() => rememberFieldWords({ models: {} } as unknown as TopologySchema));

describe('what a value is called in a sentence', () => {
  it('is what the form calls it, by the name of the case and by that of the engine', () => {
    expect(wordsFor('p_mw', 'PQ')).toBe('active power');
    expect(wordsFor('p0', 'PQ')).toBe('active power');
    expect(wordsFor('vk_percent', 'Line')).toBe('short-circuit voltage');
    // A parameter of another model has the name its data sheet has.
    expect(wordsFor('Td10', 'GENROU')).toBe('Td10');
  });

  it('is in the Undo menu and in the line over old results', () => {
    expect(describeStep({ op: 'edit', model: 'PQ', idx: 'D2', params: ['p0'], also: 0 })).toBe(
      'change active power of PQ D2',
    );
    const edit = { op: 'edit', model: 'PQ', idx: 'D2', params: { p0: 0.2 } } as const;
    expect(staleResultsText([], [{ id: 1, edit }])).toBe(
      'Results of the case before you changed active power of D2',
    );
  });

  it('is its name while the words are not here', () => {
    rememberFieldWords({ models: {} } as unknown as TopologySchema);
    expect(wordsFor('p0', 'PQ')).toBe('p0');
  });
});
