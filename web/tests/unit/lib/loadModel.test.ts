import { describe, expect, it } from 'vitest';
import { LOAD_MODEL_CHOICES, loadModelLabel } from '@/lib/loadModel';

describe('loadModelLabel', () => {
  it('names what a result says in the words of the choice', () => {
    expect(loadModelLabel('as-case')).toBe('As the case says');
    expect(loadModelLabel('impedance')).toBe('Constant impedance');
    expect(loadModelLabel('power')).toBe('Constant power');
  });

  it('offers what the case says once, as the choice that sends nothing', () => {
    expect(LOAD_MODEL_CHOICES.map(({ value }) => value)).toEqual([null, 'impedance', 'power']);
  });
});
