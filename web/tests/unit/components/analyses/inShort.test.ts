/** A long account of what is in the way, as its first sentence and the rest. */
import { describe, expect, it } from 'vitest';
import { inShort } from '@/components/analyses/inShort';

const VALUES = [
  'REPCA1 Kpg = 0.5 (it takes 0)',
  'REPCA1 VCFlag = 1 by default (it takes 0)',
  'REECB1 VFLAG = 1 (it takes 0 with PFFLAG)',
  'REGCA1 Lvplsw = 1 (it takes 0)',
];
const unit = (name: string) => `${name} has values VeraGrid does not take: ${VALUES.join(', ')}`;

describe('inShort', () => {
  it('leaves a short account as it is', () => {
    const text = 'These buses have no voltage limits: bus:1. Give them here.';
    expect(inShort(text)).toEqual({ text, rest: [] });
  });

  it('gives the list of one unit value by value', () => {
    expect(inShort(`${unit('Wind (gen:5-1)')}.`)).toEqual({
      text: 'Wind (gen:5-1) has values VeraGrid does not take.',
      rest: VALUES,
    });
  });

  it('counts the units, whether a full stop or a semicolon is between them', () => {
    for (const between of ['. ', '; ']) {
      expect(inShort(`${unit('Wind')}${between}${unit('Sun')}`)).toEqual({
        text: 'Wind has values VeraGrid does not take, and 1 more.',
        rest: [unit('Wind'), unit('Sun')],
      });
    }
  });

  it('takes the first sentence of an account that lists nothing', () => {
    const first = 'The run stopped at 3.4 s because the step became smaller than the least one';
    const second = 'A smaller step, or a fault that clears sooner, is what most often helps here';
    const third = 'The rows up to that time are kept';
    expect(inShort(`${first}. ${second}. ${third}.`)).toEqual({
      text: `${first}.`,
      rest: [second, third],
    });
  });

  it('does not cut an account in the middle of a bracket', () => {
    const of = (unit: string) =>
      `it could not take the models of ${unit} (GENSAL, HYGOV: the host is missing; ` +
      'SEXS: a value of it is not a number that the reader of the file can take, so it left it)';
    expect(inShort(of('gen:1-1'))).toEqual({
      text: 'it could not take the models of gen:1-1.',
      rest: [of('gen:1-1')],
    });
    expect(inShort(`${of('gen:1-1')}; ${of('gen:2-1')}`)).toEqual({
      text: 'it could not take the models of gen:1-1, and 1 more.',
      rest: [of('gen:1-1'), of('gen:2-1')],
    });
  });

  it('keeps an account of one long sentence whole', () => {
    const text = `One sentence ${'that goes on '.repeat(20)}and ends`;
    expect(inShort(text)).toEqual({ text, rest: [] });
  });
});
