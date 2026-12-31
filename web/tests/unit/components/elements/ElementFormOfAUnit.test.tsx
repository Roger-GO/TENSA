/**
 * The form of a device that takes over a static generator, whichever device it is: a
 * machine, a battery, a converter. The bus brings its generator, the generator its
 * rating, and a machine is asked for its inertia as H.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

import { ElementForm } from '@/components/elements/ElementForm';
import { pickTarget } from '@/components/elements/elementValues';
import { draftStatus } from '@/components/sld/drafts';
import type { TopologyEntry, TopologySummary } from '@/api/types';
import { TOPOLOGY_SCHEMA } from '../../helpers/topologySchema';

const unit = (idx: string, bus: string, mbase?: number): TopologyEntry => ({
  idx,
  name: idx,
  kind: 'PV',
  params: { bus, Sn: mbase ?? 100, Vn: 20 },
  // The case gives a rating or it does not; the 100 above is what ANDES puts for none.
  fields: mbase === undefined ? {} : { mbase_mva: mbase },
});
const TOPOLOGY: TopologySummary = {
  state: 'pre-setup',
  base_mva: 100,
  buses: ['1', '2', '3'].map((idx) => ({ idx, name: idx, kind: 'Bus', params: { Vn: 20 } })),
  lines: [],
  transformers: [],
  generators: [unit('PV_1', '1', 250), unit('PV_2', '2')],
  loads: [],
  shunts: [],
};

vi.mock('@/api/queries', async () => ({
  ...(await vi.importActual<typeof import('@/api/queries')>('@/api/queries')),
  useTopologySchema: () => ({ data: TOPOLOGY_SCHEMA, isLoading: false, isError: false }),
  useCurrentTopology: () => TOPOLOGY,
  useTopologyRefetching: () => false,
}));

const onSubmit = vi.fn();
function open(model: string, defaultParams?: Record<string, number>) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ElementForm
        model={model}
        defaultParams={defaultParams}
        onSubmit={onSubmit}
        onCancel={vi.fn()}
        saving={false}
        serverError={null}
      />
    </QueryClientProvider>,
  );
}
const control = (name: string) =>
  screen.getByTestId(`field-${name}`).querySelector<HTMLInputElement>('input, select')!;
const set = (name: string, value: string) => fireEvent.change(control(name), { target: { value } });

beforeEach(() => onSubmit.mockReset());
afterEach(cleanup);

/** Every kind of the server's list whose `gen` is a static generator. */
const TAKES_OVER = Object.entries(TOPOLOGY_SCHEMA.models)
  .filter(([, metas]) => metas.some((m) => m.name === 'gen' && pickTarget(m) === 'StaticGen'))
  .map(([model]) => model);

it('covers the machines, the batteries and both generations of converters', () => {
  expect(TAKES_OVER).toEqual(expect.arrayContaining(['GENROU', 'ESD1', 'REGCA1', 'REGF1']));
});

describe.each(TAKES_OVER)('%s', (model) => {
  it('takes the one generator of the bus that is picked, and its rating', () => {
    open(model);
    set('bus', '1');
    expect(control('gen').value).toBe('PV_1');
    expect(screen.getByTestId('field-note-gen')).toHaveTextContent('Set to PV_1');
    if (!TOPOLOGY_SCHEMA.models[model]!.some((m) => m.name === 'Sn')) return;
    expect(control('Sn').value).toBe('250');
    expect(screen.getByTestId('field-note-Sn')).toHaveTextContent(
      'Taken from generator PV_1, which is rated 250 MVA.',
    );
  });
});

describe('the rating of a device', () => {
  it('goes back to what the form opened with at a generator the case gives no rating', () => {
    open('ESD1', { Sn: 100 });
    expect(control('Sn').value).toBe('100');
    set('gen', 'PV_1');
    expect(control('Sn').value).toBe('250');
    set('gen', 'PV_2');
    expect(control('Sn').value).toBe('100');
    expect(screen.queryByTestId('field-note-Sn')).toBeNull();
  });

  it('stays what was typed, whatever generator is picked', () => {
    open('GENROU');
    set('Sn', '90');
    set('bus', '1');
    expect(control('Sn').value).toBe('90');
  });

  it('is the one a draft is added with, its form open or not', () => {
    const draft = { id: 'd1', kind: 'GENROU', x: 0, y: 0, values: { bus: '1', gen: 'PV_1', H: 4 } };
    const status = draftStatus(draft as never, TOPOLOGY_SCHEMA, TOPOLOGY)!;
    expect(status.params.Sn).toBe(250);
    expect(status.ready).toBe(true);
  });
});

describe('the inertia of a machine', () => {
  it.each(['GENROU', 'GENCLS'])('%s asks for H and says beside it what M that is', (model) => {
    open(model);
    expect(screen.queryByTestId('field-M')).toBeNull();
    set('H', '4');
    expect(screen.getByTestId('field-equivalent-H')).toHaveTextContent('M = 2H = 8 s');
    set('bus', '1');
    fireEvent.submit(screen.getByTestId(`element-form-${model}`));
    expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({ H: 4, Sn: 250 }));
    expect(onSubmit.mock.calls[0]![0]).not.toHaveProperty('M');
  });

  it('is read from the M a draft was kept with', () => {
    const draft = { id: 'd1', kind: 'GENCLS', x: 0, y: 0, values: { bus: '1', gen: 'PV_1', M: 7 } };
    expect(draftStatus(draft as never, TOPOLOGY_SCHEMA, TOPOLOGY)!.params).toMatchObject({
      H: 3.5,
    });
  });
});
