/**
 * The Add element panel with every kind of the real schema: the groups a kind
 * is chosen from, the search over all of them, and what the form of a kind
 * says of the engines that run it and of the values nobody can suggest.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

import { AddElementPanel } from '@/components/elements/AddElementPanel';
import { ELEMENT_KINDS } from '@/components/elements/elementKinds';
import { useCaseStore } from '@/store/case';
import { useSessionStore } from '@/store/session';
import { parseSessionId } from '@/api/types';
import { OTHER_MODELS } from '../../helpers/otherModels';
import { TOPOLOGY_SCHEMA } from '../../helpers/topologySchema';

const postSpy = vi.fn();
vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client');
  return {
    ...actual,
    andesClient: {
      get: vi.fn(() => Promise.resolve({})),
      put: vi.fn(),
      post: (path: string, opts: { body?: unknown }) => {
        postSpy(path, opts.body);
        return Promise.resolve({ element: { idx: 'x', name: 'x', kind: 'PSS2A', params: {} } });
      },
    },
  };
});
vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return {
    ...actual,
    useTopologySchema: () => ({ data: TOPOLOGY_SCHEMA, isLoading: false, isError: false }),
    useCurrentTopology: () => OTHER_MODELS,
    useTopologyRefetching: () => false,
  };
});

function open(kind: string | null) {
  useCaseStore.setState({ addPanelOpen: true, addPanelKind: kind, addPanelDirty: false });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AddElementPanel />
    </QueryClientProvider>,
  );
}

const picker = () => screen.getByTestId<HTMLSelectElement>('add-element-kind');
const offered = () =>
  within(picker())
    .getAllByRole<HTMLOptionElement>('option')
    .map((o) => o.value)
    .filter((v) => v !== '');

beforeEach(() => {
  cleanup();
  postSpy.mockClear();
  useSessionStore.setState({ sessionId: parseSessionId('s1') });
});

describe('<AddElementPanel /> with every kind', () => {
  it('lists the common kinds, and all of them only by group', async () => {
    const user = userEvent.setup();
    open(null);
    expect(offered()).toEqual(ELEMENT_KINDS.map((k) => k.value));
    expect(screen.queryByTestId('add-element-group')).toBeNull();

    await user.click(screen.getByTestId('add-element-all-kinds'));
    // Asking for all does not fill the list with them: a group is chosen first.
    expect(offered()).toEqual(ELEMENT_KINDS.map((k) => k.value));
    await user.selectOptions(screen.getByTestId('add-element-group'), 'Exciters');
    expect(offered()).toContain('ESAC6A');
    expect(offered()).not.toContain('PSS2A');
    expect(offered()).not.toContain('Bus');
  });

  it('empties the kind with its group, unless the new group has it as well', async () => {
    const user = userEvent.setup();
    open('ESAC6A');
    await user.selectOptions(screen.getByTestId('add-element-group'), 'Distributed resources');
    expect(picker()).toHaveValue('');
    expect(offered()).toContain('ESD1');
    expect(offered()).not.toContain('ESAC6A');
    expect(screen.queryByTestId('element-form-ESAC6A')).toBeNull();
    // The battery is in both of the groups it is looked for in, once in each.
    await user.selectOptions(picker(), 'ESD1');
    await user.selectOptions(screen.getByTestId('add-element-group'), 'Storage');
    expect(picker()).toHaveValue('ESD1');
    expect(offered().filter((value) => value === 'ESD1')).toHaveLength(1);
    expect(await screen.findByTestId('element-form-ESD1')).toBeInTheDocument();
  });

  it('lists what a search finds under its box, and takes the one that is pressed', async () => {
    const user = userEvent.setup();
    open('GENROU');
    await user.click(screen.getByTestId('add-element-all-kinds'));
    await user.type(screen.getByTestId('add-element-kind-search'), 'pss2');
    expect(screen.getByTestId('add-element-kind-count')).toHaveTextContent(/of \d+ kinds/);
    // The Kind list still says what the form below is of, until one is taken.
    expect(picker().value).toBe('GENROU');
    await user.click(
      within(screen.getByRole('listbox', { name: 'Kinds found' })).getByText('PSS2A'),
    );
    expect(await screen.findByTestId('element-form-PSS2A')).toBeInTheDocument();
    expect(picker().value).toBe('PSS2A');
    expect(screen.queryByRole('listbox', { name: 'Kinds found' })).toBeNull();
    expect(screen.getByTestId('add-element-kind-search')).toHaveValue('');
  });

  it('takes the marked one on Enter, which is the one called what was typed', async () => {
    const user = userEvent.setup();
    open(null);
    await user.click(screen.getByTestId('add-element-all-kinds'));
    const search = screen.getByTestId('add-element-kind-search');
    await user.type(search, 'line');
    const marked = () =>
      within(screen.getByRole('listbox', { name: 'Kinds found' })).getByRole('option', {
        selected: true,
      });
    expect(marked()).toHaveTextContent(/^Line/);
    await user.keyboard('{ArrowDown}');
    expect(marked()).not.toHaveTextContent(/^LineNetwork/);
    await user.keyboard('{ArrowUp}{Enter}');
    expect(await screen.findByTestId('element-form-Line')).toBeInTheDocument();
    await user.type(search, 'no such kind');
    expect(screen.getByTestId('add-element-kind-count')).toHaveTextContent(/None of the \d+/);
    await user.keyboard('{Enter}');
    expect(picker().value).toBe('Line');
  });

  it('opens on the group of a kind the palette asked for', () => {
    open('ESAC6A');
    expect(screen.getByTestId('add-element-group')).toHaveValue('Exciters');
    expect(picker().value).toBe('ESAC6A');
  });

  it('says at the top of the form which engines run the kind', () => {
    open('ESAC6A');
    expect(screen.getByTestId('element-form-engines')).toHaveTextContent(
      'Runs in Sienna and VeraGrid. ANDES runs it as SEXS.',
    );
    cleanup();
    open('PSS2A');
    expect(screen.getByTestId('element-form-engines')).toHaveTextContent(
      'Runs in VeraGrid. ANDES leaves it out of its runs, and it stays in the case.',
    );
    cleanup();
    open('Bus');
    expect(screen.getByTestId('element-form-engines')).toHaveTextContent('Runs in every engine.');
  });

  it('asks for the constants with no usual value, and adds nothing without them', async () => {
    const user = userEvent.setup();
    open('GENSAL');
    expect(screen.getByTestId('element-form-no-usual-value')).toHaveTextContent(
      'The empty ones have no usual value: take them from the data of the device.',
    );
    const field = screen.getByTestId('field-Tdo1');
    expect(field.closest('details')).toBeNull();
    await user.click(screen.getByTestId('element-form-submit'));
    expect(field.querySelector('input')).toHaveAttribute('aria-invalid', 'true');
    expect(postSpy).not.toHaveBeenCalled();
  });

  it('attaches a stabiliser of any model to the exciters of the case', () => {
    open('PSS2A');
    const options = within(screen.getByTestId('field-avr')).getAllByRole('option');
    expect(options.map((o) => o.getAttribute('value'))).toEqual(['', 'E1']);
    cleanup();
    open('HYGOV2');
    const machines = within(screen.getByTestId('field-syn')).getAllByRole('option');
    expect(machines.map((o) => o.getAttribute('value')).filter((v) => v !== '')).toEqual([
      'Hydro 1',
      'C1',
    ]);
  });
});
