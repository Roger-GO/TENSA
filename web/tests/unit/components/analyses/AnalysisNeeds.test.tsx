/**
 * The form of what an analysis waits for, in the Analysis tab: the case lacks the costs and
 * limits of two generators, they are filled in as a user does, and what is asserted is what is
 * sent and what the panel shows after it.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { andesClient, ProblemDetailsError } from '@/api/client';
import type { AnalysisMissing, AnalysisReadiness } from '@/api/analysisTypes';
import { replayJournal } from '@/api/replayJournal';
import { AnalysisPanel } from '@/components/analyses/AnalysisPanel';
import { describeStep } from '@/lib/editSteps';
import { useAnalysesStore } from '@/store/analyses';
import { useCaseStore } from '@/store/case';
import { useEditJournalStore } from '@/store/editJournal';
import { liveEditRevisions } from '@/store/layoutHistory';
import { usePflowStore } from '@/store/pflow';
import { useStaleResultsStore } from '@/store/staleResults';
import { useSessionStore } from '@/store/session';
import { useSldStore } from '@/store/sld';
import { PFLOW, RING, analysis, engineOf } from '../../helpers/analyses';
import { need, place } from '../../helpers/analysisNeeds';

const get = vi.spyOn(andesClient, 'get');
const post = vi.spyOn(andesClient, 'post');

const COST = { label: 'Cost of a MWh', unit: '$/MWh', why: 'Generators are priced by it.' };
const MOST = { label: 'Upper active limit', unit: 'MW' };
const RATED = 'its rated power, at a power factor of 1';
const COSTS = need('cost', [
  place('gen:1-1', 'cost_c1', { ...COST, name: 'Generator 1 at North' }),
  place('gen:1-1', 'p_max_mw', {
    ...MOST,
    name: 'Generator 1 at North',
    suggestion: { value: 80, source: RATED },
  }),
  place('gen:2-1', 'cost_c1', { ...COST, name: 'Generator 1 at South' }),
  place('gen:2-1', 'p_max_mw', {
    ...MOST,
    name: 'Generator 1 at South',
    suggestion: { value: 62.5, source: RATED },
  }),
]);
const VOLTAGE = need(
  'voltage-limits',
  [place('bus:1', 'v_max_pu', { kind: 'bus', name: 'Bus North', label: 'Upper voltage limit' })],
  { when: 'with an AC network' },
);
const POWER_FACTOR = need(
  'convex-cost',
  [place('gen:1-1', 'cost_c2', { name: 'Generator 1 at North', label: 'Quadratic part' })],
  { engines: ['sienna'] },
);
const TAKEN = need('unrated', [
  place('branch:1-2-1', 'rate_a_mva', {
    kind: 'line',
    name: 'Line North to South',
    label: 'Rating',
  }),
]);

function opf(missing: AnalysisMissing[], more: Partial<AnalysisReadiness> = {}): AnalysisReadiness {
  return analysis(
    'opf',
    'Optimal power flow',
    'Dispatch',
    [engineOf('pandapower'), engineOf('sienna')],
    { ready: missing.length === 0, missing, ...more },
  );
}

/** The list counts the places and the analysis alone has them, as the server does. */
function listed(entry: AnalysisReadiness): AnalysisReadiness {
  const counted = (needs: AnalysisMissing[]) => needs.map((one) => ({ ...one, places: [] }));
  return {
    ...entry,
    missing: counted(entry.missing),
    conditional: counted(entry.conditional),
    assumed: counted(entry.assumed),
  };
}

let current: AnalysisReadiness;
let canFill: { can_fill: boolean; can_fill_reason: string | null };

const readiness = (entry: AnalysisReadiness) => ({ analyses: [PFLOW, listed(entry)], ...canFill });

function openPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<AnalysisPanel />, {
    wrapper: ({ children }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    ),
  });
}

const cost = (where: string) =>
  screen.findByRole('textbox', { name: `Cost of a MWh ($/MWh), Generator 1 at ${where}` });
const most = (where: string) =>
  screen.getByRole('textbox', { name: `Upper active limit (MW), Generator 1 at ${where}` });
const apply = () => screen.getByTestId('analysis-fill-apply');
const fills = () => post.mock.calls.filter(([path]) => path.endsWith('/analyses/fill'));

/** Answer a fill as the server does, with the analysis ready after it. */
function takeFill(after: AnalysisReadiness, reset = false) {
  post.mockImplementation(async (path: string, options) => {
    if (!path.endsWith('/analyses/fill')) return {} as never;
    current = after;
    const { values } = options?.body as { values: Record<string, Record<string, number>> };
    const filled = Object.entries(values).flatMap(([key, fields]) =>
      Object.entries(fields).map(([field, value]) => ({ key, field, value, before: null })),
    );
    return { filled, reset, readiness: readiness(after), job_id: null } as never;
  });
}

// The form is fetched when it is first needed. Reading its code is no part of what a test waits
// for, and takes longer than a test waits where the machine is busy.
beforeAll(async () => {
  await import('@/components/analyses/AnalysisNeeds');
});

beforeEach(() => {
  current = opf([COSTS], { conditional: [VOLTAGE, POWER_FACTOR], assumed: [TAKEN] });
  canFill = { can_fill: true, can_fill_reason: null };
  get.mockImplementation(async (path: string, options) => {
    if (!path.endsWith('/analyses')) throw new Error(`not served: ${path}`);
    return (
      options?.query?.['routine'] === undefined
        ? readiness(current)
        : { analyses: [current], ...canFill }
    ) as never;
  });
  useAnalysesStore.getState().clear();
  useAnalysesStore.setState({ routine: 'opf', engines: { opf: ['pandapower'] } });
  useSessionStore.setState({ sessionId: 'sess-1' as never });
  useCaseStore.setState({
    selection: { primaryPath: 'ring.xlsx' as never, addfiles: [] },
    topology: RING,
  });
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  useCaseStore.setState({ selection: null, topology: null });
  useSessionStore.setState({ sessionId: null });
});

describe('the form', () => {
  it('has one row for an element, whatever number of needs wait for a value of it', async () => {
    const limit = need('active-limits', COSTS.places.slice(1, 2));
    current = opf([{ ...COSTS, places: [COSTS.places[0]!, COSTS.places[2]!] }, limit]);
    openPanel();
    await cost('North');
    expect(screen.getAllByRole('table')).toHaveLength(1);
    const row = screen.getByRole('row', { name: /Generator 1 at North/ });
    expect(within(row).getAllByRole('textbox')).toHaveLength(2);
    // The other one has its limit already.
    expect(screen.getByRole('row', { name: /Generator 1 at South/ })).toHaveTextContent('given');
  });

  it('counts the values in the list, and fills them in together', async () => {
    const user = userEvent.setup();
    takeFill(opf([]));
    openPanel();
    expect(await screen.findByTestId('analysis-option-opf')).toHaveTextContent('Needs 4 values');
    expect(screen.getByTestId('analysis-run')).toBeDisabled();
    await user.type(await cost('North'), '20');
    await user.type(await cost('South'), '31.5');
    await user.type(most('North'), '75');
    await user.type(most('South'), '60');
    expect(apply()).toHaveTextContent('Fill in 4 values');
    await user.click(apply());

    await waitFor(() =>
      expect(screen.getByTestId('analysis-option-opf')).toHaveTextContent('Ready'),
    );
    expect(fills()).toHaveLength(1);
    expect(fills()[0]?.[0]).toBe('/sessions/sess-1/analyses/fill');
    expect(fills()[0]?.[1]?.body).toEqual({
      values: {
        'gen:1-1': { cost_c1: 20, p_max_mw: 75 },
        'gen:2-1': { cost_c1: 31.5, p_max_mw: 60 },
      },
    });
    expect(screen.getByTestId('analysis-run')).toBeEnabled();
    const told = screen.getByTestId('analysis-needs');
    expect(told).toHaveTextContent('Filled in 4 values. Optimal power flow has all it needs.');
    expect(told).toHaveFocus();
    await waitFor(() => expect(screen.queryByTestId('analysis-missing')).toBeNull());
    // In the case and not in its file, with the way to put them there.
    const kept = screen.getByTestId('analysis-filled-kept');
    expect(kept).toHaveTextContent('in the open case and not yet in ring.xlsx');
    expect(within(kept).getByRole('button')).toHaveTextContent('Save ring.xlsx');

    // Taken back, it is not said any more.
    current = opf([COSTS]);
    act(() => useEditJournalStore.getState().record({ op: 'undo' }));
    expect(await screen.findByTestId('analysis-missing')).toBeInTheDocument();
    expect(told).not.toHaveTextContent('Filled in');
    // The fields begin empty again: what was sent is not typed for the next fill.
    expect(await cost('North')).toHaveValue('');
  });

  it('gives a column one value, and takes the suggestions with their source', async () => {
    const user = userEvent.setup();
    openPanel();
    const north = await cost('North');
    expect(
      screen.getByRole('button', { name: 'Use one value for all: Cost of a MWh' }),
    ).toBeDisabled();
    await user.type(north, '20');
    await user.click(screen.getByRole('button', { name: 'Use 20 for all 2: Cost of a MWh' }));
    expect(await cost('South')).toHaveValue('20');

    await user.click(
      screen.getByRole('button', {
        name: `Use 80 MW for Upper active limit, Generator 1 at North: ${RATED}`,
      }),
    );
    expect(most('North')).toHaveValue('80');
    expect(most('South')).toHaveValue('');
    await user.click(screen.getByRole('button', { name: `Use: Upper active limit, ${RATED}` }));
    expect(most('South')).toHaveValue('62.5');
    // Nothing is in the case until it is asked for.
    expect(fills()).toHaveLength(0);
  });

  it('takes every suggestion with one press, and the next step has the keyboard', async () => {
    const user = userEvent.setup();
    openPanel();
    await user.type(await cost('North'), '20');
    await user.click(screen.getByRole('button', { name: 'Use the 2 suggested values' }));
    expect(most('North')).toHaveValue('80');
    expect(most('South')).toHaveValue('62.5');
    // What was typed stays, and nothing is in the case until it is asked for.
    expect(await cost('North')).toHaveValue('20');
    expect(fills()).toHaveLength(0);
    await waitFor(() => expect(apply()).toHaveFocus());
    expect(screen.queryByTestId('analysis-use-suggested')).toBeNull();
  });

  it('gives each value a row of its own where the panel has no room for the columns', async () => {
    const width = vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(300);
    const user = userEvent.setup();
    openPanel();
    const north = await cost('North');
    expect(screen.getByTestId('need-table-stacked')).toBeInTheDocument();
    // Two rows of the table for one generator, and the arrow goes to what is under the field.
    expect(within(north.closest('tr')!).getAllByRole('textbox')).toHaveLength(1);
    await user.click(north);
    await user.keyboard('{ArrowDown}');
    expect(most('North')).toHaveFocus();
    await user.keyboard('{Enter}');
    expect(await cost('South')).toHaveFocus();
    // The Tab key goes the way the rows are read.
    const order = screen
      .getAllByRole('textbox')
      .map((el) => el.getAttribute('aria-label'))
      .filter((label) => label?.includes('Generator 1'));
    expect(order).toEqual([
      'Cost of a MWh ($/MWh), Generator 1 at North',
      'Upper active limit (MW), Generator 1 at North',
      'Cost of a MWh ($/MWh), Generator 1 at South',
      'Upper active limit (MW), Generator 1 at South',
    ]);
    await user.type(north, '20');
    await user.click(screen.getByRole('button', { name: 'Use 20 for all 2: Cost of a MWh' }));
    expect(await cost('South')).toHaveValue('20');
    width.mockRestore();
  });

  it('stands under the engines, so that ticking one moves none of them', async () => {
    openPanel();
    await cost('North');
    const engines = screen.getByTestId('analysis-engines');
    const needs = screen.getByTestId('analysis-needs');
    expect(engines.compareDocumentPosition(needs)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it('takes a block of a spreadsheet, and says what had no field', async () => {
    const user = userEvent.setup();
    openPanel();
    await user.click(await cost('North'));
    await user.paste('20\t80\r\n31\t62\r\n44\t50\r\n');
    expect(await cost('North')).toHaveValue('20');
    expect(most('North')).toHaveValue('80');
    expect(await cost('South')).toHaveValue('31');
    expect(most('South')).toHaveValue('62');
    expect(screen.getByText(/^2 values of what was pasted had no field/)).toBeInTheDocument();
  });

  it('goes up and down a column with the keyboard, and fills in with it', async () => {
    const user = userEvent.setup();
    takeFill(opf([COSTS]));
    openPanel();
    await user.click(await cost('North'));
    await user.keyboard('20{Enter}');
    expect(await cost('South')).toHaveFocus();
    await user.keyboard('31{ArrowUp}');
    expect(await cost('North')).toHaveFocus();
    await user.keyboard('{Enter}{Enter}');
    expect(await cost('South')).toHaveFocus();
    apply().focus();
    await user.keyboard('{Enter}');
    await waitFor(() => expect(fills()).toHaveLength(1));
  });

  it('shows an element on the diagram', async () => {
    const user = userEvent.setup();
    openPanel();
    await user.click(await screen.findByRole('button', { name: 'Generator 1 at North' }));
    expect(useSldStore.getState().selectedNodeId).toBe('generator-1');
  });

  it('keeps what was typed while another analysis is looked at', async () => {
    const user = userEvent.setup();
    openPanel();
    await user.type(await cost('North'), '20');
    await user.click(screen.getByTestId('analysis-option-pflow'));
    expect(screen.queryByRole('textbox', { name: /Cost of a MWh/ })).toBeNull();
    await user.click(screen.getByTestId('analysis-option-opf'));
    expect(await cost('North')).toHaveValue('20');
  });
});

describe('a value that cannot go in', () => {
  it('is marked before anything is sent when it is no number', async () => {
    const user = userEvent.setup();
    openPanel();
    await user.type(await cost('South'), '3l');
    await user.click(apply());
    expect(fills()).toHaveLength(0);
    expect(await cost('South')).toHaveAccessibleDescription('Enter a number.');
    await waitFor(async () => expect(await cost('South')).toHaveFocus());
  });

  it('is marked with what the server says of it, until it is changed', async () => {
    const user = userEvent.setup();
    post.mockRejectedValue(
      new ProblemDetailsError(
        { title: 'Invalid', status: 422, detail: 'One value cannot be taken.' } as never,
        {
          problems: [
            { key: 'gen:1-1', field: 'p_max_mw', problem: 'It is below the lower limit, 5 MW.' },
          ],
        },
      ),
    );
    openPanel();
    await user.type(await cost('North'), '20');
    await user.type(most('North'), '3');
    await user.click(apply());
    await waitFor(() =>
      expect(most('North')).toHaveAccessibleDescription('It is below the lower limit, 5 MW.'),
    );
    expect(
      screen.getByText(/Nothing was filled in: one value cannot be taken/),
    ).toBeInTheDocument();
    expect(await cost('North')).toHaveValue('20');
    await user.type(most('North'), '0');
    expect(most('North')).not.toHaveAccessibleDescription();
    expect(useEditJournalStore.getState().entries).toEqual([]);
  });
});

describe('what only some wait for', () => {
  it('is shown for the engines chosen, and an option says when it matters', async () => {
    const user = userEvent.setup();
    openPanel();
    await cost('North');
    expect(screen.queryByTestId('analysis-need-convex-cost')).toBeNull();
    const ac = screen.getByTestId('analysis-need-when-voltage-limits');
    expect(ac).toHaveTextContent('Also needed with an AC network');
    expect(within(ac).queryByRole('textbox')).toBeNull();
    await user.click(within(ac).getByText(/Also needed/));
    expect(await within(ac).findByRole('textbox')).toHaveAccessibleName(/Upper voltage limit/);
    await user.click(screen.getByRole('checkbox', { name: /Sienna/ }));
    expect(screen.getByTestId('analysis-need-convex-cost')).toBeInTheDocument();
  });

  it('names the engine that waits when every other one is ready', async () => {
    current = opf([], { conditional: [POWER_FACTOR] });
    useAnalysesStore.getState().setEngines('opf', ['sienna']);
    openPanel();
    expect(await screen.findByRole('heading', { name: 'Sienna still needs' })).toBeInTheDocument();
    expect(screen.getByTestId('analysis-option-opf')).toHaveTextContent('Ready');
  });

  it('says what is assumed, and lets it be given', async () => {
    const user = userEvent.setup();
    current = opf([], { assumed: [TAKEN] });
    takeFill(opf([]));
    openPanel();
    const assumed = await screen.findByTestId('analysis-assumed');
    expect(assumed).toHaveTextContent('Assumed where the case says nothing (1)');
    expect(screen.queryByTestId('analysis-fill-apply')).toBeNull();
    await user.click(within(assumed).getByText(/Assumed/));
    await user.type(await within(assumed).findByRole('textbox'), '45');
    await user.click(apply());
    await waitFor(() =>
      expect(fills()[0]?.[1]?.body).toEqual({ values: { 'branch:1-2-1': { rate_a_mva: 45 } } }),
    );
  });

  it('has a choice as a button, and sends its value', async () => {
    const user = userEvent.setup();
    const reference = need(
      'reference',
      [1, 2].map((bus) =>
        place(`bus:${bus}`, 'type', {
          kind: 'bus',
          name: `Bus ${bus}`,
          choice: { value: 'ref', label: 'Make it the reference bus' },
        }),
      ),
      { enough: 'one', values: 1 },
    );
    current = opf([reference]);
    takeFill(opf([]));
    openPanel();
    expect(await screen.findByText('One of these is enough.')).toBeInTheDocument();
    const button = screen.getByRole('button', { name: 'Make it the reference bus: Bus 2' });
    await user.click(button);
    expect(button).toHaveAttribute('aria-pressed', 'true');
    await user.click(apply());
    await waitFor(() =>
      expect(fills()[0]?.[1]?.body).toEqual({ values: { 'bus:2': { type: 'ref' } } }),
    );
  });
});

describe('a long account of what is in the way', () => {
  it('is one sentence, with what it lists behind More', async () => {
    const own = ['Kpg = 0.5 (it takes 0)', 'VCFlag = 1 (it takes 0)', 'line = 4 (it takes none)'];
    const listed = own.map((item) => `REPCA1 ${item}`);
    const detail = `Harbour wind (gen:5-1) has values VeraGrid does not take: ${listed.join(', ')}, REPCA1 Fflag = 1 by default (it takes 0)`;
    current = opf([{ ...COSTS, detail, places: [] }]);
    openPanel();
    const said = await screen.findByTestId(`analysis-need-${COSTS.id}`);
    await waitFor(() =>
      expect(said.querySelector('p')).toHaveTextContent(
        /: Harbour wind \(gen:5-1\) has values VeraGrid does not take\.$/,
      ),
    );
    await userEvent.click(within(said).getByRole('button', { name: /^More about/ }));
    const items = screen
      .getAllByRole('listitem')
      .filter((item) => /^REPCA1/.test(item.textContent));
    expect(items.map((item) => item.textContent)).toEqual([
      ...listed,
      'REPCA1 Fflag = 1 by default (it takes 0)',
    ]);
  });
});

describe('an engine that waits for something the case lacks', () => {
  const lacks = { ...POWER_FACTOR, detail: 'The cost of Generator 1 is not convex.' };
  const leftOut = () => screen.queryByTestId('analysis-engine-waits-sienna');
  const box = (engine: string) => screen.findByTestId(`analysis-engine-${engine}`);

  it('is not ticked by itself, and one line says why', async () => {
    current = opf([], { conditional: [lacks] });
    // The choice was made on a case that had all of it.
    act(() => {
      useAnalysesStore.getState().setEngines('opf', ['pandapower', 'sienna']);
      useAnalysesStore.getState().clear();
    });
    openPanel();
    expect(await box('pandapower')).toBeChecked();
    expect(await box('sienna')).not.toBeChecked();
    expect(leftOut()).toHaveTextContent(`Sienna is not chosen: ${lacks.detail}`);
    // Ticked on this case it stays, and its form takes what it needs.
    await userEvent.click(await box('sienna'));
    expect(await box('sienna')).toBeChecked();
    expect(leftOut()).toBeNull();
    expect(await screen.findByText('Sienna still needs')).toBeInTheDocument();
  });
});

describe('the session', () => {
  it('that takes no values says why, with the sentences and no fields', async () => {
    canFill = { can_fill: false, can_fill_reason: 'The file is open for reading only.' };
    openPanel();
    expect(await screen.findByTestId('analysis-cannot-fill')).toHaveTextContent(
      'The file is open for reading only.',
    );
    expect(screen.getByTestId('analysis-missing')).toHaveTextContent('The case has no cost.');
    expect(screen.queryByRole('textbox', { name: /Cost/ })).toBeNull();
    expect(screen.queryByTestId('analysis-fill-apply')).toBeNull();
  });

  it('keeps a fill as one edit: undone once, replayed whole, and old results are said to be old', async () => {
    const user = userEvent.setup();
    const clearPflow = vi.fn();
    usePflowStore.setState({ clearPflow });
    takeFill(opf([COSTS]), true);
    openPanel();
    await user.type(await cost('North'), '20');
    await user.click(apply());
    await screen.findByText(/still needs 4 values\.$/);
    // The results stay, marked as being of the case before.
    expect(clearPflow).not.toHaveBeenCalled();
    expect(useStaleResultsStore.getState().stale.has('pflow')).toBe(true);
    const { entries } = useEditJournalStore.getState();
    expect(entries).toMatchObject([{ op: 'fill', values: { 'gen:1-1': { cost_c1: 20 } } }]);
    expect(liveEditRevisions(entries).undoable).toBe(entries[0]?.rev);

    post.mockClear();
    const outcome = await replayJournal('sess-2' as never, entries);
    expect(outcome.applied).toBe(1);
    expect(post.mock.calls).toMatchObject([
      ['/sessions/sess-2/analyses/fill', { body: { values: { 'gen:1-1': { cost_c1: 20 } } } }],
    ]);
  });

  it('names a fill in the Edit menu', () => {
    const step = {
      op: 'fill',
      model: 'Case',
      idx: 'gen:1-1',
      params: ['cost_c1'],
      also: 3,
    } as const;
    expect(describeStep(step as never)).toBe('fill in values of gen:1-1 and 3 more');
    expect(describeStep({ ...step, also: 0 } as never)).toBe('fill in values of gen:1-1');
  });
});
