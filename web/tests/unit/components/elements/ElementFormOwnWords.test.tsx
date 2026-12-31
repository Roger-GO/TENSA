/**
 * The form of an element of the network asks in TENSA's words and units: a label
 * first, the technical name small and second, in the order a person thinks of the
 * element, with what is filled in for them tucked away. A line is given by its
 * length and a transformer by its nameplate, or per unit, and the form says what
 * the data comes to. What is sent is what was typed, by the same names.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

import { ElementForm } from '@/components/elements/ElementForm';
import type { TopologySummary } from '@/api/types';
import { TOPOLOGY_SCHEMA } from '../../helpers/topologySchema';

const TOPOLOGY: TopologySummary = {
  state: 'pre-setup',
  base_mva: 100,
  freq_hz: 50,
  buses: [
    { idx: '1', name: 'Grid', kind: 'Bus', params: { Vn: 110 }, fields: { vn_kv: 110 } },
    { idx: '2', name: 'Mill', kind: 'Bus', params: { Vn: 10 }, fields: { vn_kv: 10 } },
    { idx: '3', name: 'Farm', kind: 'Bus', params: { Vn: 10 }, fields: { vn_kv: 10 } },
  ],
  lines: [],
  transformers: [],
  generators: [],
  loads: [],
  shunts: [],
};

vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return {
    ...actual,
    useTopologySchema: () => ({ data: TOPOLOGY_SCHEMA, isLoading: false, isError: false }),
    useCurrentTopology: () => TOPOLOGY,
    useTopologyRefetching: () => false,
  };
});

const onSubmit = vi.fn();

function open(model: string, kindHint = model, defaultParams = {}) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <ElementForm
        model={model}
        kindHint={kindHint}
        defaultParams={defaultParams}
        onSubmit={onSubmit}
        onCancel={vi.fn()}
        saving={false}
        serverError={null}
      />
    </QueryClientProvider>,
  );
}

const field = (name: string) => screen.getByTestId(`field-${name}`);
const box = (name: string) => field(name).querySelector('input')!;
const list = (name: string) => field(name).querySelector('select')!;
const send = () => screen.getByTestId('element-form-submit');
/** The fields that are seen when the form opens, in their order. */
const seen = () =>
  screen
    .getAllByTestId(/^field-(?!help|error|note|warning|equivalent)/)
    .filter((el) => el.closest('details:not([open])') === null)
    .map((el) => el.getAttribute('data-testid')!.replace('field-', ''));

beforeEach(() => onSubmit.mockReset());
afterEach(cleanup);

describe('the form of an element of the network', () => {
  it('asks a load for its name, its bus and its power in MW and MVAr, and nothing else', async () => {
    const user = userEvent.setup();
    open('PQ');
    expect(seen()).toEqual(['name', 'bus', 'p_mw', 'q_mvar']);
    // The label is the name of the field; what a script calls it is not read out with it.
    expect(within(field('p_mw')).getByText('Active power')).toBeInTheDocument();
    expect(box('p_mw')).toHaveAccessibleName(/^Active power/);
    expect(field('p_mw')).toHaveTextContent('MW');
    await user.type(box('name'), 'Mill load');
    await user.selectOptions(list('bus'), '2');
    await user.type(box('p_mw'), '3.2');
    await user.type(box('q_mvar'), '1.1');
    await user.click(send());
    expect(onSubmit).toHaveBeenCalledWith(
      expect.objectContaining({ name: 'Mill load', bus: '2', p_mw: 3.2, q_mvar: 1.1 }),
    );
    expect(onSubmit.mock.calls[0]![0]).not.toHaveProperty('p0');
  });

  it.each([
    ['Bus', ['name', 'vn_kv', 'v_min_pu', 'v_max_pu']],
    ['PV', ['name', 'bus', 'p_mw', 'v_set_pu', 'p_min_mw', 'p_max_mw']],
    ['Slack', ['name', 'bus', 'v_set_pu', 'angle_set_deg', 'p_min_mw', 'p_max_mw']],
    ['Shunt', ['name', 'bus', 'b_mvar', 'g_mw']],
  ])('asks for a %s in the order a person thinks of it', (model, first) => {
    open(model);
    expect(seen().slice(0, first.length)).toEqual(first);
    expect(seen()).not.toContain('idx');
  });

  it('fills in the ID and keeps it with what is seldom set', async () => {
    open('Bus');
    expect(box('idx')).toHaveValue('4');
    await userEvent.setup().click(screen.getByText(/^More/));
    expect(seen()).toContain('idx');
  });
});

describe('a line', () => {
  it('is given by its length and its ohms a kilometre, and says what that is per unit', async () => {
    const user = userEvent.setup();
    open('Line');
    await user.selectOptions(list('from_bus'), '2');
    await user.selectOptions(list('to_bus'), '3');
    await user.type(box('length_km'), '2');
    await user.type(box('r_ohm_per_km'), '0.2');
    await user.type(box('x_ohm_per_km'), '0.3');
    expect(screen.getByTestId('form-per-unit')).toHaveTextContent(
      'Comes to r 0.4, x 0.6 pu, on 100 MVA and 10 kV.',
    );
    await user.click(send());
    const sent = onSubmit.mock.calls[0]![0] as Record<string, unknown>;
    expect(sent).toMatchObject({ length_km: 2, r_ohm_per_km: 0.2, x_ohm_per_km: 0.3 });
    // How it was given is the form's own, and no field of the case.
    expect(sent).not.toHaveProperty('given_as');
    expect(sent).not.toHaveProperty('r_pu');
  });

  it('is given per unit as well, and then sends nothing of the other way', async () => {
    const user = userEvent.setup();
    open('Line');
    await user.type(box('length_km'), '2');
    await user.selectOptions(screen.getByRole('combobox', { name: /impedance/i }), 'pu');
    expect(screen.queryByTestId('field-length_km')).toBeNull();
    await user.selectOptions(list('from_bus'), '2');
    await user.selectOptions(list('to_bus'), '3');
    await user.type(box('r_pu'), '0.01');
    await user.type(box('x_pu'), '0.1');
    await user.click(send());
    const sent = onSubmit.mock.calls[0]![0] as Record<string, unknown>;
    expect(sent).toMatchObject({ r_pu: 0.01, x_pu: 0.1 });
    expect(sent).not.toHaveProperty('length_km');
  });
});

describe('a transformer', () => {
  it('is given by its nameplate, with its losses in kW', async () => {
    const user = userEvent.setup();
    open('Line', 'Transformer2W', { tap: 1, trans: 1 });
    expect(seen().slice(0, 7)).toEqual([
      'name',
      'from_bus',
      'to_bus',
      'rate_mva',
      'given_as',
      'vk_percent',
      'pk_kw',
    ]);
    await user.selectOptions(list('from_bus'), '1');
    await user.selectOptions(list('to_bus'), '2');
    await user.type(box('rate_mva'), '5');
    await user.type(box('vk_percent'), '6');
    await user.type(box('pk_kw'), '40');
    expect(screen.getByTestId('form-per-unit')).toHaveTextContent(
      'Comes to r 0.008, x 0.05946 pu on its 5 MVA',
    );
    await user.click(send());
    expect(onSubmit).toHaveBeenCalledWith(
      expect.objectContaining({ rate_mva: 5, vk_percent: 6, pk_kw: 40 }),
    );
  });
});
