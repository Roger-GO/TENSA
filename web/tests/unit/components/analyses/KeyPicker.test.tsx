/** The search an option takes an element of the case by. */
import { useState } from 'react';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import type { TopologyEntry, TopologySummary } from '@/api/types';
import { KeyPicker } from '@/components/analyses/KeyPicker';
import { elementsByKey } from '@/lib/elementKeys';
import { RING } from '../../helpers/analyses';

const load = (name: string, inService: boolean): TopologyEntry => ({
  idx: name,
  name,
  kind: 'PQ',
  key: `load:${name}`,
  params: {},
  in_service: inService,
});

const CASE: TopologySummary = {
  ...RING,
  loads: [load('Barn', false), load('Mill', true), load('Pump', false), load('Shop', true)],
};

let picked: string[];

function open(multiple: boolean, topology = CASE) {
  picked = [];
  function Held() {
    const [value, setValue] = useState<string[]>([]);
    return (
      <KeyPicker
        id="load"
        label="Load"
        elements={elementsByKey(topology)}
        kinds={['load']}
        value={value}
        multiple={multiple}
        onChange={(next) => {
          picked = next;
          setValue(next);
        }}
      />
    );
  }
  render(<Held />);
  return userEvent.setup();
}

describe('KeyPicker', () => {
  it('lists what is in service first, and marks the rest', async () => {
    const user = open(false);
    await user.click(screen.getByRole('combobox'));
    expect(screen.getAllByRole('option').map((row) => row.textContent)).toEqual([
      'load:MillPQ',
      'load:ShopPQ',
      'load:BarnPQout of service',
      'load:PumpPQout of service',
    ]);
    // It can still be picked, and says so once it is.
    await user.click(screen.getByRole('option', { name: /Barn/ }));
    expect(picked).toEqual(['load:Barn']);
    expect(within(screen.getByRole('list')).getByText(/out of service/)).toBeInTheDocument();
  });

  it('adds together only what is in service, while some of it is', async () => {
    const user = open(true);
    await user.type(screen.getByRole('combobox'), 'load');
    await user.click(
      screen.getByRole('button', { name: 'Add all 2 that match and are in service' }),
    );
    expect(picked).toEqual(['load:Mill', 'load:Shop']);
    await user.type(screen.getByRole('combobox'), 'load');
    await user.click(screen.getByRole('button', { name: 'Add all 2 that match' }));
    expect(picked).toHaveLength(4);
  });
});
