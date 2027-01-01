/** The search an option takes an element of the case by. */
import { useState } from 'react';
import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it } from 'vitest';
import type { TopologyEntry, TopologySummary } from '@/api/types';
import { KeyPicker } from '@/components/analyses/KeyPicker';
import { elementsByKey } from '@/lib/elementKeys';
import { useCaseStore } from '@/store/case';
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
        offersSelected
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

afterEach(() => useCaseStore.setState({ selectedElement: null }));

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

  it('offers the element that is selected, while it is of the kind asked for and not picked', async () => {
    const offer = () => screen.queryByRole('button', { name: /the selected one$/ });
    useCaseStore.setState({ selectedElement: { kind: 'bus', idx: '1' } });
    const user = open(false);
    expect(offer()).toBeNull();
    act(() => useCaseStore.setState({ selectedElement: { kind: 'load', idx: 'Shop' } }));
    // Its name is the idx the key already says, so the key alone is shown.
    await user.click(screen.getByRole('button', { name: 'Use load:Shop, the selected one' }));
    expect(picked).toEqual(['load:Shop']);
    expect(offer()).toBeNull();
  });
});
