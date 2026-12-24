/** What the server says of an analysis, read in the words of its form. */
import { describe, expect, it } from 'vitest';
import type { AnalysisReadiness } from '@/api/analysisTypes';
import { inFormWords } from '@/components/analyses/wording';
import { CONTINGENCY, engineOf, option, rowColumn } from '../../helpers/analyses';

const ANALYSIS: AnalysisReadiness = {
  ...CONTINGENCY,
  options: [
    option('outages', 'Elements to take out', 'keys'),
    option('network_model', 'Network model', 'choice', {
      choices: ['dc', 'copper_plate'],
      choice_labels: { dc: 'DC', copper_plate: 'Copper plate (no network)' },
    }),
    option('losses', 'Approximate the losses', 'flag'),
    option('relays', 'Relays', 'rows', {
      columns: [
        rowColumn('pickup_ka', 'Pickup current', 'number', { unit: 'kA' }),
        rowColumn('end', 'Branch end', 'text', {
          choices: ['from', 'to'],
          choice_labels: { from: 'From', to: 'To' },
        }),
      ],
    }),
  ],
  engines: [
    engineOf('pandapower', {
      options: [option('rated_power_factor', 'Rated power factor of the machines', 'number')],
    }),
  ],
};
const read = (text: string) => inFormWords(text, ANALYSIS);

describe('inFormWords', () => {
  it.each([
    [
      'gen:1-1 has no rating; rated_power_factor sets it for every machine',
      'gen:1-1 has no rating; "Rated power factor of the machines" sets it for every machine',
    ],
    [
      'pickup_ka in row 2 of relays must be a number',
      '"Pickup current" in row 2 of "Relays" must be a number',
    ],
    ['losses needs network_model dc', '"Approximate the losses" needs "Network model" "DC"'],
    [
      "network_model must be one of dc, copper_plate, got 'x'",
      '"Network model" must be one of "DC", "Copper plate (no network)", got \'x\'',
    ],
    ['relay 1: pickup_ka must be above zero', 'relay 1: "Pickup current" must be above zero'],
  ])('%s', (text, shown) => {
    expect(read(text)).toBe(shown);
  });

  it.each([
    'load:rated_power_factor has no bus',
    'The losses are 3 MW, and 2 outages of 14 overload a branch.',
    'the from end and the to end of branch:4-5-1',
    'C:/cases/network_model/x.raw could not be read',
    'other_name must be above 0',
  ])('leaves alone what is not the name of an option: %s', (text) => {
    expect(read(text)).toBe(text);
  });
});
