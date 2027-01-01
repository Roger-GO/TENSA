/**
 * The Analysis tab against the two routes of the contract: the list is read, a form
 * is filled in as a user does, and what is asserted is the request that is sent.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { andesClient, ProblemDetailsError } from '@/api/client';
import type { AnalysisReadiness, RunAnalysisRequest } from '@/api/analysisTypes';
import type { CaseEvent, DisturbanceSpec, TopologySummary } from '@/api/types';
import { AnalysisPanel } from '@/components/analyses/AnalysisPanel';
import { useEditJournalStore } from '@/store/editJournal';
import { useAnalysesStore } from '@/store/analyses';
import { useCaseStore } from '@/store/case';
import { useDisturbanceStore } from '@/store/disturbance';
import { CHOICE_FIRST } from '@/lib/leaveOutUnsupported';
import { usePflowStore } from '@/store/pflow';
import { useRunSlotStore } from '@/store/runSlot';
import { useRunModeStore } from '@/store/runMode';
import { useSessionStore } from '@/store/session';
import {
  ANALYSES,
  CONTINGENCY,
  RING,
  THREE_PHASE,
  analysis,
  answerOf,
  engineOf,
  option,
} from '../../helpers/analyses';
import { need } from '../../helpers/analysisNeeds';
import { engineEntry, engineList } from '../../helpers/engines';

const get = vi.spyOn(andesClient, 'get');
const del = vi.spyOn(andesClient, 'delete');
const post = vi.spyOn(andesClient, 'post');

function serve(analyses: readonly AnalysisReadiness[] | Error) {
  get.mockImplementation(async (path: string, options) => {
    if (!path.endsWith('/analyses')) throw new Error(`not served: ${path}`);
    if (analyses instanceof Error) throw analyses;
    const routine = options?.query?.['routine'];
    return {
      analyses:
        routine === undefined ? analyses : analyses.filter((entry) => entry.routine === routine),
      can_fill: true,
      can_fill_reason: null,
    } as never;
  });
}

/** ANDES has the five of its own; the other two have what they are listed for as studies. */
const ENGINES = engineList(
  engineEntry('andes', { routines: ['pflow', 'tds', 'eig', 'cpf', 'se'] }),
  engineEntry('pandapower', { routines: [] }),
  engineEntry('sienna', { routines: [] }),
);

function openCase(topology: TopologySummary = RING) {
  useSessionStore.setState({ sessionId: 'sess-1' as never, engines: ENGINES });
  useCaseStore.setState({
    selection: { primaryPath: 'ring.xlsx' as never, addfiles: [] },
    topology,
  });
}

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<AnalysisPanel />, {
    wrapper: ({ children }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    ),
  });
}

/** Pick an analysis from the list, once the list is there. */
async function pick(routine: string) {
  await userEvent.click(
    await screen.findByTestId(`analysis-option-${routine}`, {}, { timeout: 5000 }),
  );
}
const runStatus = () => screen.getByTestId('analysis-run-status');
const runButton = () => screen.getByTestId('analysis-run');
const sentTo = (end: string) => post.mock.calls.filter(([path]) => path.endsWith(end));
const sent = () => sentTo('/analyses').at(-1)?.[1]?.body as RunAnalysisRequest;

beforeEach(() => {
  useAnalysesStore.setState({
    routine: 'pflow',
    engines: {},
    forms: {},
    activity: {},
    runs: {},
    answered: { sessionId: null, engines: [] },
  });
  useDisturbanceStore.getState().clearDisturbances();
  serve(ANALYSES);
  post.mockResolvedValue({ routine: '', outcomes: [], comparisons: [] } as never);
  openCase();
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  useCaseStore.setState({ selection: null, topology: null });
  useSessionStore.setState({ sessionId: null, engines: null });
});

describe('engines started ahead of a run', () => {
  const started = () =>
    sentTo('/analyses/engines').map(([, options]) => options?.body as { engines: string[] });

  it('starts the engine a run is set to, and another once it is chosen', async () => {
    renderPanel();
    await screen.findByTestId('analysis-option-pflow');
    await waitFor(() => expect(started()).toEqual([{ engines: ['andes'] }]), { timeout: 4000 });
    await userEvent.click(screen.getByRole('checkbox', { name: /pandapower/ }));
    await waitFor(() => expect(started()[1]?.engines).toContain('pandapower'), { timeout: 4000 });
  });

  it('does not start again what has answered in this session', async () => {
    useAnalysesStore.setState({ answered: { sessionId: 'sess-1', engines: ['andes'] } });
    renderPanel();
    await screen.findByTestId('analysis-option-pflow');
    await userEvent.click(screen.getByRole('checkbox', { name: /pandapower/ }));
    await waitFor(() => expect(started()).toEqual([{ engines: ['pandapower'] }]), {
      timeout: 4000,
    });
  });
});

describe('the list', () => {
  it('asks for a case when none is open, and asks the server nothing', () => {
    useCaseStore.setState({ selection: null, topology: null });
    renderPanel();
    expect(screen.getByText('No case open')).toBeInTheDocument();
    expect(get).not.toHaveBeenCalled();
  });

  it('groups the analyses and says which ones the case is ready for', async () => {
    renderPanel();
    await screen.findByTestId('analysis-option-contingency');
    expect(screen.getByText('4 of 8 ready to run, 3 need settings')).toBeInTheDocument();
    const faults = screen.getByRole('group', { name: 'Faults' });
    expect(within(faults).getByRole('option')).toHaveTextContent('Needs 1 value');
    expect(screen.getByRole('option', { selected: true })).toHaveTextContent('Power flow');
  });

  it('reads Ready only once the settings a run has to be given are filled in', async () => {
    const user = userEvent.setup();
    renderPanel();
    await pick('pflow_series');
    const row = screen.getByTestId('analysis-option-pflow_series');
    expect(row).toHaveTextContent('Needs 1 setting');
    expect(row).not.toHaveTextContent('Ready');
    expect(within(row).getByTitle('Still needs: Load at each step')).toBeInTheDocument();
    expect(
      screen.getByText('Still needs a value that fits: Load at each step.'),
    ).toBeInTheDocument();
    await user.type(screen.getByLabelText('Load at each step (required)'), '1 0.9');
    expect(row).toHaveTextContent('Ready');
    expect(screen.queryByText(/Still needs a value/)).toBeNull();
    expect(screen.getByText('5 of 8 ready to run, 2 need settings')).toBeInTheDocument();
  });

  it('says once of a system with no bus what comes first', async () => {
    const network = need('network', []);
    openCase({ ...RING, buses: [] });
    serve(ANALYSES.map((entry) => ({ ...entry, ready: false, missing: [network] })));
    renderPanel();
    await screen.findByTestId('analysis-option-contingency');
    expect(screen.getByText('Add a bus first: every analysis needs one.')).toBeInTheDocument();
    for (const row of screen.getAllByRole('option')) expect(row).not.toHaveTextContent('Needs');
  });

  it('is searched and picked from with the keyboard alone', async () => {
    const user = userEvent.setup();
    renderPanel();
    await screen.findByTestId('analysis-option-contingency');
    await user.type(screen.getByRole('searchbox', { name: 'Search analyses' }), 'power flow');
    await user.keyboard('{ArrowDown}');
    expect(screen.getByTestId('analysis-option-pflow')).toHaveFocus();
    await user.keyboard('{ArrowDown}{ArrowDown}');
    expect(screen.getByTestId('analysis-option-pflow_series')).toHaveFocus();
    await user.keyboard('{Enter}');
    expect(useAnalysesStore.getState().routine).toBe('pflow_series');
    expect(screen.getByRole('heading', { name: 'Power flow over time' })).toBeInTheDocument();
    await user.clear(screen.getByRole('searchbox'));
    await user.type(screen.getByRole('searchbox'), 'weather');
    expect(screen.getByText('No analysis matches.')).toBeInTheDocument();
  });

  it('brings the best match of a search into view, and Enter picks it', async () => {
    const shown: string[] = [];
    const scroll = vi.fn(function (this: HTMLElement) {
      shown.push(this.dataset.routine ?? '');
    });
    const before = HTMLElement.prototype.scrollIntoView;
    HTMLElement.prototype.scrollIntoView = scroll;
    const user = userEvent.setup();
    renderPanel();
    await screen.findByTestId('analysis-option-contingency');
    const box = screen.getByRole('searchbox', { name: 'Search analyses' });
    // Three analyses of the power flow group come before it.
    await user.type(box, 'contingency analysis');
    expect(shown.at(-1)).toBe('contingency');
    expect(screen.getByTestId('analysis-option-contingency')).toHaveAttribute('data-best', 'true');
    expect(box).toHaveAccessibleDescription('Enter picks Contingency analysis.');
    // The one that is picked is found as well, and gives way to the better match.
    await user.click(screen.getByTestId('analysis-option-contingency'));
    act(() => useAnalysesStore.getState().setRoutine('pflow_series'));
    await user.clear(box);
    await user.type(box, 'power flow');
    expect(shown.at(-1)).toBe('pflow');
    await user.clear(box);
    await user.type(box, 'over time{Enter}');
    expect(useAnalysesStore.getState().routine).toBe('pflow_series');
    HTMLElement.prototype.scrollIntoView = before;
  });

  it('sets up the picked analysis while the list is on its way', async () => {
    let answer: (value: unknown) => void = () => undefined;
    get.mockImplementation(() => new Promise((resolve) => (answer = resolve as never)));
    renderPanel();
    expect(screen.getByText('Checking what the case is ready for…')).toBeInTheDocument();
    expect(screen.getByTestId('analysis-setup-pflow')).toBeInTheDocument();
    expect(screen.queryByTestId('analysis-list')).toBeNull();
    await waitFor(() => expect(get).toHaveBeenCalled());
    answer({ analyses: ANALYSES });
    expect(await screen.findByTestId('analysis-option-contingency')).toBeInTheDocument();
  });

  it('asks again for a list that was refused because something else held the session', async () => {
    serve(
      new ProblemDetailsError({
        type: 'about:blank',
        title: 'Conflict',
        status: 409,
        detail: 'session is busy with an in-flight operation',
      }),
    );
    renderPanel();
    await waitFor(() => expect(get).toHaveBeenCalled());
    serve(ANALYSES);
    expect(await screen.findByTestId('analysis-option-contingency')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('offers what the engines have of their own when the list cannot be read, and tries again', async () => {
    serve(new Error('offline'));
    renderPanel();
    expect(await screen.findByRole('alert')).toHaveTextContent('could not be read');
    expect(screen.getByTestId('analysis-option-tds')).toBeInTheDocument();
    expect(screen.queryByTestId('analysis-option-contingency')).toBeNull();
    serve(ANALYSES);
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByTestId('analysis-option-contingency')).toBeInTheDocument();
  });
});

describe('the engines', () => {
  it('says why an engine cannot be chosen and copies its install command', async () => {
    const user = userEvent.setup();
    const write = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue();
    renderPanel();
    await pick('unbalanced_fault');
    const veragrid = screen.getByRole('checkbox', { name: 'VeraGrid' });
    expect(veragrid).toBeDisabled();
    expect(veragrid).toHaveAccessibleDescription('not available');
    expect(screen.getByText(/VeraGrid is not installed/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /install command of VeraGrid/ }));
    expect(write).toHaveBeenCalledWith('pip install "tensa[veragrid]"');
  });

  it('remembers the choice of each analysis', async () => {
    renderPanel();
    await pick('contingency');
    await userEvent.click(screen.getByTestId('analysis-engine-pandapower'));
    expect(useAnalysesStore.getState().engines).toEqual({ contingency: ['sienna', 'pandapower'] });
    await pick('pflow_series');
    await pick('contingency');
    expect(screen.getByTestId('analysis-engine-pandapower')).toBeChecked();
  });

  it('has the form of the analysis where the one engine chosen has the routine', async () => {
    renderPanel();
    await screen.findByTestId('analysis-option-contingency');
    expect(screen.getByTestId('analysis-own-setup')).toBeInTheDocument();
    // The one run control of the page is drawn in the setup.
    expect(useRunSlotStore.getState()).toMatchObject({ mode: 'pf' });
    expect(screen.queryByTestId('pflow-options-run')).toBeNull();
    await userEvent.click(screen.getByTestId('analysis-engine-pandapower'));
    expect(screen.queryByTestId('analysis-own-setup')).toBeNull();
    expect(useRunSlotStore.getState()).toMatchObject({ mode: null, element: null });
    expect(runButton()).toBeEnabled();
    // Alone, this one has it as a study, and the form is the one of the list.
    await userEvent.click(screen.getByTestId('analysis-engine-andes'));
    expect(screen.queryByTestId('analysis-own-setup')).toBeNull();
    await userEvent.click(runButton());
    expect(sent()).toMatchObject({ routine: 'pflow', engines: ['pandapower'] });
  });

  it('starts what is set up here for a command that says Run, once', async () => {
    renderPanel();
    await screen.findByTestId('analysis-option-contingency');
    await userEvent.click(screen.getByTestId('analysis-engine-pandapower'));
    act(() => useRunModeStore.getState().requestRun('pflow'));
    await waitFor(() => expect(sentTo('/analyses')).toHaveLength(1));
    expect(sent()).toMatchObject({ routine: 'pflow', engines: ['andes', 'pandapower'] });
    expect(useRunModeStore.getState().runRequest).toBeNull();
  });

  it('has the options of one engine, and tolerances, only while they count', async () => {
    renderPanel();
    await screen.findByTestId('analysis-option-contingency');
    await userEvent.click(screen.getByTestId('analysis-engine-pandapower'));
    const own = screen.getByRole('group', { name: 'pandapower only' });
    await userEvent.selectOptions(within(own).getByLabelText('Algorithm'), 'iwamoto_nr');
    await userEvent.type(screen.getByLabelText('Bus voltage (pu)'), '0.01');
    await userEvent.click(runButton());
    expect(sent()).toMatchObject({
      engines: ['andes', 'pandapower'],
      engine_options: { pandapower: { algorithm: 'iwamoto_nr' } },
      tolerances: { quantities: { voltage: 0.01 } },
    });
    await waitFor(() => expect(runButton()).toBeEnabled());
    await userEvent.click(screen.getByTestId('analysis-engine-andes'));
    expect(screen.queryByTestId('analysis-tolerances')).toBeNull();
    await userEvent.click(runButton());
    expect(sent()).toMatchObject({ engines: ['pandapower'], tolerances: {} });
  });

  it('offers the choices every chosen engine has, and holds a run with another', async () => {
    const kinds = option('kind', 'Matrix', 'choice', {
      default: 'ptdf',
      choices: ['ptdf', 'otdf', 'adjacency'],
    });
    serve([
      {
        ...CONTINGENCY,
        options: [kinds],
        engines: [
          engineOf('pandapower', { choices: { kind: ['ptdf', 'otdf'] } }),
          engineOf('veragrid', { choices: { kind: ['ptdf', 'adjacency'] } }),
        ],
      },
    ]);
    renderPanel();
    await pick('contingency');
    const select = screen.getByRole('combobox', { name: 'Matrix' });
    expect(within(select).getByRole('option', { name: 'otdf' })).toBeEnabled();
    expect(
      within(select).getByRole('option', { name: 'adjacency (not in pandapower)' }),
    ).toBeDisabled();
    await userEvent.selectOptions(select, 'otdf');
    await userEvent.click(screen.getByRole('checkbox', { name: 'VeraGrid' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Not in VeraGrid. Choose another.');
    await userEvent.click(runButton());
    expect(post).not.toHaveBeenCalled();
    await userEvent.selectOptions(select, 'ptdf');
    await userEvent.click(runButton());
    expect(sent()).toMatchObject({
      options: { kind: 'ptdf' },
      engines: ['pandapower', 'veragrid'],
    });
  });

  it('has no tolerances for a study', async () => {
    renderPanel();
    await pick('contingency');
    await userEvent.click(screen.getByTestId('analysis-engine-pandapower'));
    expect(screen.queryByTestId('analysis-tolerances')).toBeNull();
  });

  it('says why the first run on a chosen engine is slow, with the command that makes it quick', async () => {
    useSessionStore.setState({
      engines: engineList(
        engineEntry('andes'),
        engineEntry('sienna', {
          slow_start: true,
          slow_reason: 'It takes minutes. Run: tensa warm-cache --engine sienna',
        }),
      ),
    });
    renderPanel();
    await pick('contingency');
    const box = screen.getByTestId('analysis-engine-sienna');
    if (!(box as HTMLInputElement).checked) await userEvent.click(box);
    expect(screen.getByTestId('analysis-engine-reason-sienna')).toHaveTextContent(
      'It takes minutes.',
    );
    expect(
      screen.getByRole('button', { name: 'Copy the setup command of Sienna' }),
    ).toBeInTheDocument();
    // Under every engine of the list, so that no box moves away from the pointer that ticks it.
    const note = screen.getByTestId('analysis-engine-reason-sienna');
    for (const engine of within(screen.getByTestId('analysis-engines')).getAllByRole('checkbox'))
      expect(engine.compareDocumentPosition(note) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    await userEvent.click(box);
    expect(screen.queryByTestId('analysis-engine-reason-sienna')).toBeNull();
  });

  it('holds the run with no engine chosen', async () => {
    renderPanel();
    await pick('contingency');
    await userEvent.click(screen.getByTestId('analysis-engine-sienna'));
    expect(runButton()).toBeDisabled();
    expect(runButton()).toHaveAccessibleDescription('Choose an engine to run it on.');
  });

  it('holds the run while another is under way', async () => {
    renderPanel();
    await pick('contingency');
    act(() => usePflowStore.setState({ isRunning: true }));
    expect(runButton()).toBeDisabled();
    act(() => usePflowStore.setState({ isRunning: false }));
    expect(runButton()).toBeEnabled();
  });
});

describe('an engine that lacks models of the case', () => {
  const leaveOut = option('leave_out_unsupported', 'Leave out models full lacks', 'flag', {
    default: false,
  });
  const lacks = need('models-lacking', [], {
    detail: 'full has no model for ESST3A (4 devices).',
    engines: ['full'],
    when: 'unless those models are left out',
    settled_by: 'leave_out_unsupported',
  });
  const entry = analysis(
    'contingency',
    'Contingency analysis',
    'Power flow',
    [engineOf('plain'), engineOf('full', { options: [leaveOut] })],
    { conditional: [lacks] },
  );
  const said = () => screen.queryByTestId('analysis-settled-needs-full');

  it('is not chosen by itself, and runs once its models are left out', async () => {
    serve([entry]);
    renderPanel();
    await pick('contingency');
    expect(screen.getByTestId('analysis-engine-plain')).toBeChecked();
    expect(screen.getByTestId('analysis-engine-waits-full')).toHaveTextContent(lacks.detail);
    expect(said()).toBeNull();
    expect(runButton()).toBeEnabled();

    await userEvent.click(screen.getByTestId('analysis-engine-plain'));
    await userEvent.click(screen.getByTestId('analysis-engine-full'));
    // Once, with what can be done about it, and the switch that does it.
    expect(screen.getAllByText(/has no model for ESST3A/)).toHaveLength(1);
    expect(said()).toHaveTextContent(`${lacks.detail} Leave them out or choose another engine.`);
    expect(screen.getAllByLabelText('Leave out models full lacks')).toHaveLength(1);
    expect(runButton()).toBeDisabled();
    expect(runButton()).toHaveAccessibleDescription(CHOICE_FIRST);

    await userEvent.click(within(said()!).getByLabelText('Leave out models full lacks'));
    expect(said()).toHaveTextContent('The run goes without them.');
    await userEvent.click(runButton());
    expect(sent().engine_options).toEqual({ full: { leave_out_unsupported: true } });
  });

  it('is offered to be left out where the server knows of nothing it lacks', async () => {
    serve([{ ...entry, conditional: [] }]);
    useAnalysesStore.setState({ engines: { contingency: ['full'] } });
    renderPanel();
    await pick('contingency');
    expect(said()).toBeNull();
    expect(screen.getByLabelText('Leave out models full lacks')).not.toBeChecked();
    expect(runButton()).toBeEnabled();
  });
});

describe('the options', () => {
  it('sends only what was changed, with elements picked by name and by key', async () => {
    const user = userEvent.setup();
    renderPanel();
    await pick('contingency');
    const outages = screen.getByRole('combobox', { name: 'Elements to take out' });
    await user.type(outages, 'transformers');
    await user.keyboard('{Enter}');
    await user.type(outages, 'gen:1-1, branch:1-2-1');
    await user.keyboard('{Enter}');
    const picked = screen.getByRole('list', { name: 'Picked for Elements to take out' });
    expect(picked).toHaveTextContent('branch:1-3-1');
    await user.click(within(picked).getByRole('button', { name: 'Remove gen:1-1' }));
    await user.type(screen.getByLabelText('Loading limit (%)'), '80');
    await user.click(runButton());
    expect(sent()).toEqual({
      routine: 'contingency',
      engines: ['sienna'],
      options: { outages: ['branch:1-3-1', 'branch:1-2-1'], loading_limit_pct: 80 },
      engine_options: {},
      load_model: null,
      disturbances: null,
      tolerances: {},
    });
  });

  it('says so when a key is not of this case', async () => {
    const user = userEvent.setup();
    renderPanel();
    await pick('contingency');
    await user.type(
      screen.getByRole('combobox', { name: 'Elements to take out' }),
      'bus:99{Enter}',
    );
    expect(screen.getByRole('alert')).toHaveTextContent('no element bus:99');
  });

  it('holds a run back until what the case cannot give is there', async () => {
    const user = userEvent.setup();
    renderPanel();
    await pick('pflow_series');
    const scale = screen.getByLabelText('Load at each step (required)');
    expect(screen.queryByRole('alert')).toBeNull();
    await user.click(runButton());
    expect(post).not.toHaveBeenCalled();
    expect(screen.getByRole('alert')).toHaveTextContent('has to be given');
    await waitFor(() => expect(scale).toHaveFocus());
    await user.type(scale, '1 0.9 0.8');
    expect(screen.getByText('3 values')).toBeInTheDocument();
    await user.click(screen.getByRole('checkbox', { name: 'Generators follow the load' }));
    await user.click(runButton());
    expect(sent().options).toEqual({ load_scale: [1, 0.9, 0.8], generation_follows: false });
  });

  it('names the fields that stop a run, puts the cursor in the first, and shows no other result', async () => {
    serve([
      {
        ...CONTINGENCY,
        options: [
          option('from_area', 'From area', 'integer', { required: true }),
          option('to_area', 'To area', 'integer', { required: true }),
        ],
      },
    ]);
    const user = userEvent.setup();
    renderPanel();
    await pick('contingency');
    await user.click(runButton());
    expect(
      screen.getByText('Not started. Still needs a value that fits: From area; To area.'),
    ).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole('textbox', { name: /From area/ })).toHaveFocus());
    expect(useAnalysesStore.getState().shown).toBe('contingency');
    await user.keyboard('1');
    expect(
      screen.getByText('Not started. Still needs a value that fits: To area.'),
    ).toBeInTheDocument();
  });

  it('opens the tolerances where one of them stops the run', async () => {
    const user = userEvent.setup();
    renderPanel();
    await pick('contingency');
    useAnalysesStore.getState().setEngines('pflow', ['andes', 'pandapower']);
    await pick('pflow');
    act(() => useAnalysesStore.getState().setForm('pflow', { tolerances: { damping_ratio: 'x' } }));
    await user.click(runButton());
    expect(screen.getByText(/that fits: the tolerance damping ratio\.$/)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByLabelText('Damping ratio')).toHaveFocus());
    expect(screen.getByTestId('analysis-tolerances')).toHaveAttribute('open');
  });

  it('takes rows one by one and pasted from a spreadsheet', async () => {
    const user = userEvent.setup();
    renderPanel();
    await pick('pflow_3ph');
    const shares = screen.getByRole('group', { name: /^Load by phase/ });
    await user.click(runButton());
    const add = within(shares).getByRole('button', { name: 'Add a row' });
    await waitFor(() => expect(add).toHaveFocus());
    await user.click(add);
    // Only the loads of the case are offered for a load.
    await user.click(screen.getByRole('combobox', { name: /^Load/ }));
    expect(screen.queryAllByRole('option', { name: /^(bus|branch|gen):/ })).toHaveLength(0);
    await user.type(screen.getByRole('combobox', { name: /^Load/ }), 'PQ{Enter}');
    await user.type(screen.getByLabelText(/^Phase a/), '0.6');
    await user.click(runButton());
    expect(sentTo('/analyses')).toHaveLength(0);
    expect(screen.getByRole('alert')).toHaveTextContent('Row 1: Phase b has to be given.');
    await waitFor(() => expect(screen.getByLabelText(/^Phase b/)).toHaveFocus());
    await user.type(screen.getByLabelText(/^Phase b/), '0.3');
    await user.type(screen.getByLabelText(/^Phase c/), '0.1');
    await user.click(screen.getByText('Paste rows'));
    await user.click(screen.getByLabelText(/One row a line/));
    await user.paste('load:3-1\t0.2\t0.4\t0.4');
    await user.click(screen.getByRole('button', { name: 'Add these rows' }));
    await user.click(runButton());
    expect(sent().options).toEqual({
      load_shares: [
        { key: 'load:3-1', a: 0.6, b: 0.3, c: 0.1 },
        { key: 'load:3-1', a: 0.2, b: 0.4, c: 0.4 },
      ],
    });
  });

  it('takes rows from the case, and shows what was worked out', async () => {
    openCase({ ...RING, loads: RING.loads.map((load) => ({ ...load, name: 'Mill' })) });
    const shares = THREE_PHASE.options[0]!;
    const offered = { ...shares, from_case: 'Every load, split evenly.', rows_of: ['load'] };
    serve([{ ...THREE_PHASE, options: [offered] }]);
    const row = { key: 'load:3-1', a: 0.334, b: 0.333, c: 0.333 };
    post.mockImplementation(async (path: string) =>
      path.endsWith('/rows')
        ? ({ rows: [row], notes: ['Split evenly.'] } as never)
        : ({ routine: '', outcomes: [], comparisons: [] } as never),
    );
    const user = userEvent.setup();
    renderPanel();
    await pick('pflow_3ph');
    await user.click(await screen.findByRole('button', { name: 'Add all 1' }));
    expect(sentTo('/rows').at(-1)?.[1]?.body).toEqual({
      routine: 'pflow_3ph',
      option: 'load_shares',
      keys: null,
    });
    expect(await screen.findByText('Split evenly.')).toBeInTheDocument();
    await user.click(runButton());
    expect(sent().options).toEqual({ load_shares: [row] });
    // It is there now, so there is nothing to add, until it is taken out again.
    const fromCase = screen.getByRole('group', { name: /^Rows from the case/ });
    expect(within(fromCase).queryByRole('button', { name: /^Add/ })).toBeNull();
    // A row says the name of its element, and the key after it.
    expect(screen.getByRole('group', { name: /^Row 1 of/ })).toHaveTextContent(
      /^1\. Mill \(load:3-1\)/,
    );
    expect(screen.getByText('All of these are in the table.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /^Remove row 1/ }));
    expect(screen.getByRole('button', { name: 'Add all 1' })).toBeInTheDocument();
  });

  it('counts the rows of the case by what is in service', async () => {
    const mill = RING.loads[0]!;
    openCase({ ...RING, loads: [mill, { ...mill, key: 'load:3-2', in_service: false }] });
    const shares = THREE_PHASE.options[0]!;
    serve([
      { ...THREE_PHASE, options: [{ ...shares, from_case: 'Every load.', rows_of: ['load'] }] },
    ]);
    post.mockResolvedValue({
      rows: [{ key: 'load:3-1', a: 0.334, b: 0.333, c: 0.333 }],
      notes: [],
    } as never);
    renderPanel();
    await pick('pflow_3ph');
    await userEvent.click(await screen.findByRole('button', { name: 'Add all 1' }));
    expect(await screen.findByText('All of these are in the table.')).toBeInTheDocument();
  });

  it('adds no row from the case a second time where a row goes by a name', async () => {
    const named = {
      ...THREE_PHASE.options[0]!,
      from_case: 'A light and a heavy conductor.',
      rows_of: [],
      columns: [
        {
          ...THREE_PHASE.options[0]!.columns[1]!,
          name: 'name',
          label: 'Name',
          kind: 'text' as const,
        },
      ],
    };
    serve([{ ...THREE_PHASE, options: [named] }]);
    let made = [{ name: 'light' }];
    post.mockImplementation(async () => ({ rows: made, notes: [] }) as never);
    const user = userEvent.setup();
    renderPanel();
    await pick('pflow_3ph');
    const fromCase = await screen.findByRole('group', { name: /^Rows from the case/ });
    await user.click(within(fromCase).getByRole('button', { name: 'Add these rows' }));
    expect(await screen.findByText('All of these are in the table.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /^Remove row 1/ }));
    await user.click(screen.getByRole('button', { name: 'Add a row' }));
    await user.type(screen.getByRole('textbox', { name: /^Name/ }), 'heavy');
    made = [{ name: 'light' }, { name: 'heavy' }];
    await user.click(within(fromCase).getByRole('button', { name: 'Add these rows' }));
    expect(await screen.findByRole('group', { name: /^Row 2 of/ })).toHaveTextContent('light');
    expect(screen.queryByRole('group', { name: /^Row 3 of/ })).toBeNull();
  });

  it('asks for a field that a choice needs only while that choice is made', async () => {
    const own = [
      option('method', 'Method', 'choice', { choices: ['max', 'min'], default: 'max' }),
      option('end_temperature', 'Conductors at the end', 'number', {
        typical: 80,
        required_with: { option: 'method', values: ['min'] },
      }),
      option('factor', 'Power factor', 'number', { typical: 0.85, required: true }),
    ];
    const engines = CONTINGENCY.engines.map((entry, index) =>
      index === 0 ? { ...entry, options: own } : entry,
    );
    serve([{ ...CONTINGENCY, engines }]);
    useAnalysesStore.setState({ routine: 'contingency' });
    const user = userEvent.setup();
    renderPanel();
    await screen.findByTestId('analysis-option-contingency');
    const field = () => screen.getByRole('textbox', { name: /Conductors at the end/ });
    expect(field()).not.toHaveAttribute('aria-required', 'true');
    expect(screen.queryByTestId('analysis-fill-usual')).toBeNull();
    await user.selectOptions(screen.getByLabelText(/^Method/), 'min');
    expect(field()).toHaveAttribute('aria-required', 'true');
    // One button for the whole form, the fields of one engine included.
    await user.click(screen.getByTestId('analysis-fill-usual'));
    expect(field()).toHaveValue('80');
    expect(screen.getByRole('textbox', { name: /Power factor/ })).toHaveValue('0.85');
  });

  it('offers the usual values and the areas of the case, and fills none by itself', async () => {
    const usual = { required: true, typical: 3 };
    serve([
      {
        ...CONTINGENCY,
        options: [
          option('line_r0_r1', 'Lines, R0/R1', 'number', usual),
          option('line_x0_x1', 'Lines, X0/X1', 'number', usual),
          option('from_area', 'From area', 'integer', {
            required: true,
            case_choices: [{ value: 2, label: 'Area 2: 5 buses, 100 MW of load' }],
          }),
        ],
      },
    ]);
    const user = userEvent.setup();
    renderPanel();
    await pick('contingency');
    expect(screen.getByLabelText(/^Lines, R0/)).toHaveValue('');
    await user.click(screen.getByRole('button', { name: 'Fill 2 empty fields with usual values' }));
    expect(screen.getByLabelText(/^Lines, X0/)).toHaveValue('3');
    await user.selectOptions(
      screen.getByLabelText(/^From area/),
      'Area 2: 5 buses, 100 MW of load',
    );
    await user.click(runButton());
    expect(sent().options).toEqual({ line_r0_r1: 3, line_x0_x1: 3, from_area: 2 });
  });

  it('offers the elements an option has to hold, until they are in it', async () => {
    const keep = option('keep', 'Buses to keep', 'keys', {
      required: true,
      elements: ['bus'],
      case_choices: [{ value: 'bus:1', label: 'bus:1 (reference bus)' }],
    });
    serve([{ ...CONTINGENCY, options: [keep] }]);
    const user = userEvent.setup();
    renderPanel();
    await pick('contingency');
    await user.click(screen.getByRole('button', { name: 'Add bus:1 (reference bus)' }));
    expect(screen.queryByRole('button', { name: 'Add bus:1 (reference bus)' })).toBeNull();
    await user.click(runButton());
    expect(sent().options).toEqual({ keep: ['bus:1'] });
  });

  it('offers the choices of a column and the kinds of element it names', async () => {
    const user = userEvent.setup();
    renderPanel();
    await pick('protection');
    await user.click(screen.getByRole('button', { name: 'Add a row' }));
    await user.selectOptions(screen.getByLabelText(/^Branch end/), 'to');
    await user.click(screen.getByRole('combobox', { name: /^Branch(?! end)/ }));
    const offered = screen.getAllByRole('option').map((entry) => entry.textContent);
    expect(offered.some((text) => text?.startsWith('branch:'))).toBe(true);
    expect(offered.some((text) => /^(bus|load|gen):/.test(text ?? ''))).toBe(false);
  });

  it('keeps what was typed while another analysis is looked at', async () => {
    renderPanel();
    await pick('contingency');
    await userEvent.type(screen.getByLabelText('Loading limit (%)'), '80');
    await pick('pflow_series');
    await pick('contingency');
    expect(screen.getByLabelText('Loading limit (%)')).toHaveValue('80');
  });
});

describe('a time-domain run on chosen engines', () => {
  const trip = { source: 'case', kind: 'toggle', t: 2, model: 'Line', dev_idx: 'Line_2' };
  const fault: DisturbanceSpec = {
    kind: 'bus_fault',
    bus: 'bus:2',
    t_on: 1,
    t_clear: 1.1,
    r_pu: 0,
    x_pu: 0.01,
  };

  it('gives the session the scheduled disturbances, and runs with them and the events', async () => {
    openCase({ ...RING, events: [trip as unknown as CaseEvent] });
    useDisturbanceStore.getState().addDisturbance(fault);
    useAnalysesStore.setState({ engines: { tds: ['andes', 'sienna'] } });
    renderPanel();
    await pick('tds');
    expect(screen.getByPlaceholderText('0.0083333')).toBeInTheDocument();
    expect(screen.getByLabelText('Load model')).toHaveDisplayValue('As the case says');
    await userEvent.selectOptions(screen.getByLabelText('Load model'), 'power');
    await userEvent.click(runButton());
    await waitFor(() => expect(sent()).toMatchObject({ load_model: 'power', disturbances: null }));
    // Posted before the run, once: what one engine's run posts too.
    expect(post.mock.calls.map(([path]) => path.split('/').at(-1))).toEqual([
      'disturbances',
      'analyses',
    ]);
    expect(sentTo('/disturbances')[0]?.[1]?.body).toEqual({ disturbances: [fault] });
  });

  it('runs with the scheduled ones alone where the events of the case are left out', async () => {
    openCase({ ...RING, events: [trip as unknown as CaseEvent] });
    useDisturbanceStore.getState().addDisturbance(fault);
    useAnalysesStore.setState({ engines: { tds: ['andes', 'sienna'] } });
    renderPanel();
    await pick('tds');
    await userEvent.click(screen.getByRole('checkbox', { name: 'Apply the events the case sets' }));
    await userEvent.click(runButton());
    await waitFor(() => expect(sent()?.disturbances).toEqual([fault]));
    expect(sentTo('/disturbances')).toHaveLength(0);
  });
});

describe('a run', () => {
  it('says what the case still needs, and how to add it, and cannot be started', async () => {
    renderPanel();
    await pick('unbalanced_fault');
    expect(await screen.findByTestId('analysis-missing')).toHaveTextContent(
      'machine impedance: Open the case with a dynamic file',
    );
    expect(runButton()).toBeDisabled();
  });

  it('says it is running, then keeps the answer with the analysis it is of', async () => {
    let answer: (value: unknown) => void = () => undefined;
    post.mockImplementation(() => new Promise((resolve) => (answer = resolve as never)));
    renderPanel();
    await pick('contingency');
    await userEvent.click(runButton());
    expect(runButton()).toBeDisabled();
    expect(runStatus()).toHaveTextContent('Sienna: starting, then calculating');
    answer({
      routine: 'contingency',
      outcomes: [
        {
          engine: 'sienna',
          ran: true,
          seconds: 1,
          start_seconds: 0,
          document: { tables: { study: answerOf('contingency') } },
          problem: null,
          notes: [],
        },
      ],
      comparisons: [],
    });
    await waitFor(() => expect(runButton()).toBeEnabled());
    expect(useAnalysesStore.getState().runs.contingency).toMatchObject({
      analysis: { label: 'Contingency analysis' },
      stale: false,
    });
    expect(runStatus()).toHaveTextContent('Sienna: done in 1.0 s');

    // It has started by now, and an edit made while it runs is after its case.
    await userEvent.click(runButton());
    expect(runStatus()).toHaveTextContent('Sienna: calculating');
    useEditJournalStore
      .getState()
      .record({ op: 'edit', model: 'PQ', idx: 'PQ_1', params: { p0: 1 } });
    answer({ routine: 'contingency', outcomes: [], comparisons: [] });
    await waitFor(() => expect(runButton()).toBeEnabled());
    expect(useAnalysesStore.getState().runs.contingency?.stale).toBe(true);
  });

  it('is stopped by its job', async () => {
    let answer: (value: unknown) => void = () => undefined;
    post.mockImplementation(() => new Promise((resolve) => (answer = resolve as never)));
    del.mockResolvedValue(undefined as never);
    renderPanel();
    await pick('contingency');
    await userEvent.click(runButton());
    const job = { kind: 'analysis', status: 'running' };
    get.mockResolvedValue([
      { ...job, id: 'other', request_summary: { routine: 'pflow' } },
      { ...job, id: 'before', status: 'done', request_summary: { routine: 'contingency' } },
      { ...job, id: 'mine', request_summary: { routine: 'contingency' } },
    ] as never);
    await userEvent.click(screen.getByRole('button', { name: 'Stop' }));
    await waitFor(() => expect(del).toHaveBeenCalled());
    expect(del.mock.calls.map(([path]) => path)).toEqual(['/sessions/sess-1/jobs/mine']);
    expect(runStatus()).toHaveTextContent('Sienna: stopping');
    // The server ends the worker, whose error is not the user's to read.
    const problem = { status: 500, category: 'WorkerDiedError', detail: 'Out of memory?' };
    const outcome = { engine: 'sienna', ran: false, seconds: 1, document: null, problem };
    await act(async () => answer({ routine: 'contingency', outcomes: [outcome], comparisons: [] }));
    expect(runStatus()).toHaveTextContent('Stopped before any engine answered.');
    expect(useAnalysesStore.getState().runs.contingency).toBeUndefined();
  });

  it('drops the answer for a case that was closed meanwhile', async () => {
    let answer: (value: unknown) => void = () => undefined;
    post.mockImplementation(() => new Promise((resolve) => (answer = resolve as never)));
    renderPanel();
    await pick('contingency');
    await userEvent.click(runButton());
    act(() => useAnalysesStore.getState().clear());
    await act(async () => answer({ routine: 'contingency', outcomes: [], comparisons: [] }));
    expect(useAnalysesStore.getState().runs).toEqual({});
  });

  it('keeps Run at the foot of the tab, whichever form is over it', async () => {
    renderPanel();
    await pick('contingency');
    expect(screen.getByTestId('analysis-run-footer')).toContainElement(runButton());
    await pick('tds');
    expect(screen.getByTestId('analysis-run-footer')).toContainElement(
      screen.getByTestId('run-slot-tds'),
    );
  });

  it('shows why the server refused it', async () => {
    post.mockRejectedValue(
      new ProblemDetailsError({
        type: 'about:blank',
        title: 'Unprocessable',
        status: 422,
        detail: 'loading_limit_pct must be at least 1',
      } as never),
    );
    renderPanel();
    await pick('contingency');
    await userEvent.click(runButton());
    expect(await screen.findByTestId('analysis-run-error')).toHaveTextContent(
      '"Loading limit" must be at least 1',
    );
    expect(runButton()).toBeEnabled();
  });
});
