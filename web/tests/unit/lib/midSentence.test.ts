import { describe, expect, it } from 'vitest';
import { midSentence } from '@/lib/midSentence';

describe('midSentence', () => {
  it.each([
    ['Power flow', 'power flow'],
    ['Three-phase power flow', 'three-phase power flow'],
    ['Day-ahead unit commitment', 'day-ahead unit commitment'],
    ['To bus', 'to bus'],
    ['A branch trips at', 'a branch trips at'],
  ])('starts %s small', (label, inside) => {
    expect(midSentence(label)).toBe(inside);
  });

  it.each([
    'DC power flow',
    'AC optimal power flow',
    'N-1 contingencies',
    'IEC curve (standard inverse)',
    'THD, phase a',
    'P from',
    'P, phase a',
    'R is given at',
    'V2/V1',
    'VeraGrid grid',
    'ANDES workbook',
    'Newton power flow',
    'Ybus',
    'pandapower network',
    '',
  ])('leaves %s as it is', (label) => {
    expect(midSentence(label)).toBe(label);
  });
});
