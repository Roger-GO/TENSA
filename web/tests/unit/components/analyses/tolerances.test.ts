import { describe, expect, it } from 'vitest';
import { readTolerances } from '@/components/analyses/tolerances';

describe('readTolerances', () => {
  it('sends only what was changed, in the shape of the request', () => {
    expect(readTolerances({})).toEqual({ values: {}, errors: {} });
    expect(readTolerances({ voltage: '0.01', frequency_hz: '0.1', angle: ' ' }).values).toEqual({
      quantities: { voltage: 0.01 },
      frequency_hz: 0.1,
    });
  });

  it('refuses what is not above zero', () => {
    expect(Object.keys(readTolerances({ voltage: '0', p: 'x' }).errors)).toEqual(['voltage', 'p']);
  });
});
