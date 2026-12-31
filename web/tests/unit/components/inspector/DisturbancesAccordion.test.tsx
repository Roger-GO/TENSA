/**
 * <DisturbancesAccordion />: what acts on the selected element, whichever key a disturbance
 * names it by, and the dialog that starts on the element.
 */
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';

import type { TopologySummary } from '@/api/types';
import { useCaseStore, type SelectedElement } from '@/store/case';
import { DISTURBED_SYSTEM } from '../../helpers/disturbedSystem';
import { OTHER_MODELS } from '../../helpers/otherModels';
import { blankFault } from '@/lib/disturbances';
import { useDisturbanceStore } from '@/store/disturbance';
import { DisturbancesAccordion } from '@/components/inspector/DisturbancesAccordion';

function withQueryClient(ui: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{ui}</QueryClientProvider>;
}

beforeEach(() => {
  useCaseStore.setState({
    selection: null,
    topology: null,
    layoutSidecar: null,
    selectedElement: null,
  });
  useDisturbanceStore.getState().clearDisturbances();
});

afterEach(() => {
  cleanup();
  useCaseStore.setState({
    selection: null,
    topology: null,
    layoutSidecar: null,
    selectedElement: null,
  });
  useDisturbanceStore.getState().clearDisturbances();
});

describe('<DisturbancesAccordion />', () => {
  it('shows a "no selection" empty state when nothing is selected', () => {
    render(withQueryClient(<DisturbancesAccordion />));
    expect(screen.getByTestId('disturbances-accordion')).toBeInTheDocument();
    expect(screen.getByTestId('empty-state')).toBeInTheDocument();
  });

  it('shows the per-element empty state copy when a bus is selected with no faults', () => {
    useCaseStore.setState({
      topology: DISTURBED_SYSTEM,
      selectedElement: { kind: 'bus', idx: '7' },
    });
    render(withQueryClient(<DisturbancesAccordion />));
    expect(screen.getByText(/nothing is scheduled on this element/i)).toBeInTheDocument();
  });

  it('renders both faults targeting the selected bus', () => {
    useCaseStore.setState({
      topology: DISTURBED_SYSTEM,
      selectedElement: { kind: 'bus', idx: '7' },
    });
    const add = useDisturbanceStore.getState().addDisturbance;
    add(blankFault('bus:7'));
    add(blankFault('bus:7'));
    add(blankFault('bus:1'));
    render(withQueryClient(<DisturbancesAccordion />));
    const list = screen.getByTestId('disturbances-accordion-list');
    expect(list.querySelectorAll('li').length).toBe(2);
  });

  it('clicking delete drops the disturbance from the store', async () => {
    const user = userEvent.setup();
    useCaseStore.setState({
      topology: DISTURBED_SYSTEM,
      selectedElement: { kind: 'bus', idx: '7' },
    });
    const add = useDisturbanceStore.getState().addDisturbance;
    const fault = add(blankFault('bus:7'));
    render(withQueryClient(<DisturbancesAccordion />));
    await user.click(screen.getByTestId(`disturbances-accordion-delete-${fault.id}`));
    expect(useDisturbanceStore.getState().disturbances.length).toBe(0);
  });

  it('clicking + Add opens the AddEventDialog', async () => {
    const user = userEvent.setup();
    useCaseStore.setState({
      topology: DISTURBED_SYSTEM,
      selectedElement: { kind: 'bus', idx: '7' },
    });
    render(withQueryClient(<DisturbancesAccordion />));
    expect(screen.queryByTestId('add-event-dialog')).toBeNull();
    await user.click(screen.getByTestId('disturbances-accordion-add'));
    expect(screen.getByTestId('add-event-dialog')).toBeInTheDocument();
  });

  /** How many of the scheduled disturbances are listed for an element. */
  const count = (selectedElement: SelectedElement, topology: TopologySummary) => {
    useCaseStore.setState({ topology, selectedElement });
    render(withQueryClient(<DisturbancesAccordion />));
    const list = screen.queryByTestId('disturbances-accordion-list');
    const rows = list?.querySelectorAll('li').length ?? 0;
    cleanup();
    return rows;
  };

  it('lists what acts on an element of any model, and not on another of the same idx', () => {
    // An exciter and a governor may both be `E1`, and a motor and a load both `M1`.
    const topology: TopologySummary = {
      ...OTHER_MODELS,
      loads: [
        { idx: 'M1', name: 'M', kind: 'CIM5BL', group: 'Motor', key: 'load:M1', params: {} },
        { idx: 'M1', name: 'P', kind: 'PQ', group: 'StaticLoad', key: 'load:P1', params: {} },
      ],
      controllers: [
        {
          idx: 'E1',
          name: 'A',
          kind: 'ESAC6A',
          group: 'Exciter',
          key: 'gen:A-1/exciter',
          params: {},
        },
        {
          idx: 'E1',
          name: 'G',
          kind: 'HYGOV2',
          group: 'TurbineGov',
          key: 'gen:A-1/gov',
          params: {},
        },
      ],
    };
    const { addDisturbance } = useDisturbanceStore.getState();
    for (const target of ['gen:A-1/exciter', 'gen:A-1/gov', 'load:M1']) {
      addDisturbance({ kind: 'set', target, param: 'u', value: 0, t: 1 });
    }
    const exciter = { kind: 'controller', subKind: 'exciter', modelClass: 'ESAC6A' } as const;
    expect(count({ ...exciter, idx: 'E1' }, topology)).toBe(1);
    expect(count({ ...exciter, idx: 'E2' }, topology)).toBe(0);
    // By its idx alone, as a click on the diagram selects it: the list it is in says what it is.
    expect(count({ kind: 'load', idx: 'M1' }, topology)).toBe(1);
    expect(count({ kind: 'shunt', idx: 'M1' }, topology)).toBe(0);
    expect(count({ kind: 'load', idx: 'M1', modelClass: 'PQ' }, topology)).toBe(0);
  });

  it('lists a trip of the unit and a change of its machine under each of the two', () => {
    const { addDisturbance } = useDisturbanceStore.getState();
    addDisturbance({ kind: 'gen_trip', target: 'gen:1-1', t: 1 });
    addDisturbance({ kind: 'set', target: 'gen:1-1/machine', param: 'M', value: 8, t: 2 });
    // Of the other unit, and of the exciter, which is an element of its own.
    addDisturbance({ kind: 'gen_trip', target: 'gen:2-1', t: 3 });
    addDisturbance({ kind: 'set', target: 'gen:1-1/exciter', param: 'KA', value: 8, t: 2 });
    const generator = { kind: 'generator', idx: '11', modelClass: 'PV' } as const;
    expect(count(generator, DISTURBED_SYSTEM)).toBe(2);
    expect(count({ ...generator, idx: 'M1', modelClass: 'GENSAL' }, DISTURBED_SYSTEM)).toBe(2);
    expect(count({ ...generator, idx: 'M2', modelClass: 'GENCLS' }, DISTURBED_SYSTEM)).toBe(1);
  });

  it.each<[SelectedElement, string, string]>([
    [{ kind: 'line', idx: 'L5' }, 'trip-element', 'branch:1-7-2'],
    [{ kind: 'transformer', idx: 'T1' }, 'trip-element', 'branch:7-9-1'],
    [{ kind: 'generator', idx: 'M1', modelClass: 'GENSAL' }, 'trip-element', 'gen:1-1'],
    [{ kind: 'load', idx: 'PQ_1' }, 'load-element', 'load:7-1'],
  ])('Add starts on the element: %j', async (selectedElement, field, key) => {
    useCaseStore.setState({ topology: DISTURBED_SYSTEM, selectedElement });
    render(withQueryClient(<DisturbancesAccordion />));
    await userEvent.click(screen.getByTestId('disturbances-accordion-add'));
    expect(screen.getByTestId(field)).toHaveValue(key);
  });
});
