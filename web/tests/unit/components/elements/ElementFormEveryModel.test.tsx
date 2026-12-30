/**
 * ElementForm on the models of the real schema: what stays behind More
 * parameters, what a field says of itself, the lists of the references that
 * name neither a bus, a generator nor a machine, and the base of a branch.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

import { ElementForm } from '@/components/elements/ElementForm';
import type { TopologySummary } from '@/api/types';
import { TOPOLOGY_SCHEMA } from '../../helpers/topologySchema';

let topology: TopologySummary;

vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return {
    ...actual,
    useTopologySchema: () => ({ data: TOPOLOGY_SCHEMA, isLoading: false, isError: false }),
    useCurrentTopology: () => topology,
    useTopologyRefetching: () => false,
  };
});

const onSubmit = vi.fn();

function open(model: string) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ElementForm
        model={model}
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
const more = () => screen.getByTestId<HTMLDetailsElement>('form-advanced-disclosure');

beforeEach(() => {
  cleanup();
  onSubmit.mockReset();
  topology = {
    state: 'pre-setup',
    base_mva: 100,
    buses: [
      { idx: '1', name: 'BUS1', kind: 'Bus', params: { Vn: 20 } },
      { idx: '2', name: 'BUS2', kind: 'Bus', params: { Vn: 230 } },
    ],
    lines: [],
    transformers: [],
    generators: [{ idx: 'G1', name: 'G1', kind: 'GENROU', params: { bus: '1' } }],
    loads: [],
    shunts: [],
    controllers: [
      { idx: 'E1', name: 'AVR north', kind: 'IEEET1', group: 'Exciter', params: { syn: 'G1' } },
      { idx: 'T1', name: 'T1', kind: 'TGOV1', group: 'TurbineGov', params: { syn: 'G1' } },
    ],
  };
});

describe('<ElementForm /> on any model', () => {
  it.each(Object.keys(TOPOLOGY_SCHEMA.models))('has a form for %s', (model) => {
    open(model);
    for (const meta of TOPOLOGY_SCHEMA.models[model] ?? []) {
      expect(field(meta.name)).toBeInTheDocument();
    }
  });

  it('keeps what can be left out behind More parameters, with what it is and its default', () => {
    open('Motor5');
    expect(more().open).toBe(false);
    expect(more()).not.toContainElement(field('bus'));
    expect(more()).toContainElement(field('Hm'));
    const hm = TOPOLOGY_SCHEMA.models.Motor5!.find((m) => m.name === 'Hm')!;
    expect(box('Hm')).toHaveAccessibleDescription(
      `Inertia constant of the motor and its load. Left empty: ${String(hm.default)}.`,
    );
  });

  it('offers the exciters of the case for the avr of a stabilizer, and nothing else', async () => {
    const user = userEvent.setup();
    open('IEEEST');
    const options = within(list('avr')).getAllByRole('option');
    expect(options.map((o) => o.textContent)).toEqual(['Pick one…', 'IEEET1-E1: AVR north']);
    await user.selectOptions(list('avr'), 'E1');
    await user.type(box('MODE'), '1');
    await user.click(screen.getByTestId('element-form-submit'));
    expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({ avr: 'E1' }));
  });

  it('says what to add first where the case has none', () => {
    open('RLs');
    expect(field('node1')).toHaveTextContent('Add a DC node first.');
    expect(list('node1')).toBeDisabled();
  });

  it('lets a reference that can be left out be emptied again', async () => {
    const user = userEvent.setup();
    open('PV');
    await user.click(screen.getByText(/^More parameters \(/));
    await user.selectOptions(list('busr'), '2');
    expect(list('busr')).toHaveValue('2');
    await user.selectOptions(list('busr'), '');
    expect(list('busr')).toHaveValue('');
  });

  it('says what the impedance of a transformer on its own rating is on the system base', async () => {
    const user = userEvent.setup();
    open('Line');
    await user.type(box('x'), '0.15');
    expect(document.body).not.toHaveTextContent('pu on 100 MVA');
    await user.click(screen.getByText(/^More parameters \(/));
    await user.type(box('Sn'), '900');
    expect(document.body).toHaveTextContent('= 0.0166667 pu on 100 MVA');
  });
});
