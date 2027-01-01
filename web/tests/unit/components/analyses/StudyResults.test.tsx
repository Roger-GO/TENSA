/** The answers of studies in the Results bar, on one engine and on several. */
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type {
  AnalysisOutcome,
  AnalysisReadiness,
  StudyAnswer,
  StudyComparison,
} from '@/api/analysisTypes';
import { AnalysisResultsPanel } from '@/components/analyses/AnalysisResultsPanel';
import { useKeptStore } from '@/lib/useKept';
import { useAnalysesStore } from '@/store/analyses';
import { useCaseStore } from '@/store/case';
import { useSldStore } from '@/store/sld';
import { CONTINGENCY, CPF, RING, answerOf, column } from '../../helpers/analyses';

vi.mock('@/api/queries', () => ({}));
vi.mock('@/components/plots/UPlot', () => ({
  UPlot: ({
    options,
    data,
  }: {
    options: { series: { label?: string; dash?: number[] }[] };
    data: number[][];
  }) => (
    <ul data-testid="mock-uplot" data-points={data[0]?.length}>
      {options.series.slice(1).map((series, index) => (
        <li key={index}>{`${series.label}|${(series.dash ?? []).join(' ')}`}</li>
      ))}
    </ul>
  ),
}));

function outcome(engine: string, study: StudyAnswer): AnalysisOutcome {
  return {
    engine,
    ran: true,
    seconds: 1.5,
    start_seconds: 0,
    document: { tables: { study } } as never,
    problem: null,
    notes: [],
  };
}

function show(
  analysis: AnalysisReadiness | null,
  outcomes: AnalysisOutcome[],
  studies: { engine: string; study: StudyComparison }[] = [],
  unsolved: { engine: string; status: string }[] = [],
) {
  const routine = outcomes[0]!.document!.tables!.study!.routine;
  useAnalysesStore.getState().setRun(
    {
      routine,
      engines: outcomes.map((entry) => entry.engine),
      options: {},
      engine_options: {},
      load_model: null,
      disturbances: null,
      tolerances: {},
    },
    { routine, outcomes, comparisons: studies, unsolved },
    analysis,
  );
  render(<AnalysisResultsPanel />);
}

const contingency = (loading: number) =>
  answerOf('contingency', {
    method: 'DC',
    summary: { studied: 2, with_violations: 1, worst_key: 'branch:1-2-1', secure: false },
    tables: {
      outages: [
        {
          key: 'branch:1-2-1',
          solved: true,
          max_loading_pct: loading,
          max_loading_key: 'branch:2-3-1',
          v_min_pu: null,
        },
        {
          key: 'branch:7-8-1',
          solved: false,
          max_loading_pct: null,
          max_loading_key: null,
          v_min_pu: null,
        },
      ],
    },
    notes: ['Generators keep their output.'],
  });

beforeEach(() => {
  useCaseStore.setState({ topology: RING });
  useSldStore.getState().setSelectedNodeId(null);
});
afterEach(() => {
  cleanup();
  useAnalysesStore.getState().clear();
  useCaseStore.setState({ topology: null, selectedElement: null });
});

describe('the answer of one engine', () => {
  it('shows the summary and the tables under the words of the server', () => {
    show(CONTINGENCY, [outcome('sienna', contingency(123.456789))]);
    expect(screen.getByRole('heading', { name: 'Contingency analysis' })).toBeInTheDocument();
    expect(screen.queryByTestId('study-differences')).toBeNull();
    const id = 'study-contingency-sienna';
    expect(screen.getByTestId(`${id}-summary-with_violations`)).toHaveTextContent('1');
    expect(screen.getByTestId(`${id}-summary-secure`)).toHaveTextContent('No');
    const table = screen.getByTestId(`${id}-table-outages`);
    expect(table).toHaveTextContent('Highest loading (%)');
    expect(table).toHaveTextContent('123.4568');
    // What the engine gives for no row is said, not drawn as an empty column.
    expect(table).not.toHaveTextContent('Lowest voltage');
    expect(screen.getByText('Not given by this engine: Lowest voltage.')).toBeInTheDocument();
    expect(screen.getByText('Generators keep their output.')).toBeInTheDocument();
  });

  it('selects an element of the case from the summary, a row, and the second key of a row', async () => {
    show(CONTINGENCY, [outcome('sienna', contingency(120))]);
    await userEvent.click(
      within(screen.getByTestId('study-contingency-sienna-summary-worst_key')).getByRole('button'),
    );
    expect(useCaseStore.getState().selectedElement).toEqual({ kind: 'line', idx: 'Line_1' });
    useCaseStore.setState({ selectedElement: null });
    await userEvent.click(screen.getByRole('row', { name: /branch:1-2-1/ }));
    expect(useSldStore.getState().selectedNodeId).toBe('line-Line_1');
    await userEvent.click(screen.getByRole('button', { name: 'branch:2-3-1' }));
    expect(useSldStore.getState().selectedNodeId).toBe('line-Line_2');
  });

  it('shows a note once, which the study and the run both have', () => {
    show(CONTINGENCY, [
      {
        ...outcome('sienna', contingency(120)),
        notes: ['Read twice.', 'Generators keep their output.'],
      },
    ]);
    expect(screen.getAllByText('Generators keep their output.')).toHaveLength(1);
    expect(screen.getByText('Read twice.')).toBeInTheDocument();
  });

  it('leaves a key that is not in the open case as its text', () => {
    show(CONTINGENCY, [
      outcome('sienna', answerOf('contingency', { summary: { worst_key: 'branch:7-8-1' } })),
    ]);
    const worst = screen.getByTestId('study-contingency-sienna-summary-worst_key');
    expect(worst).toHaveTextContent('branch:7-8-1');
    expect(within(worst).queryByRole('button')).toBeNull();
  });

  it('reads an answer the list of analyses did not describe', () => {
    show(null, [
      outcome(
        'andes',
        answerOf('new_study', { summary: { total_mw: 1e-9 }, tables: { steps: [{ load_mw: 5 }] } }),
      ),
    ]);
    expect(screen.getByRole('heading', { name: 'new study' })).toBeInTheDocument();
    expect(screen.getByText('Total mw').parentElement).toHaveTextContent('1e-9');
    expect(screen.getByRole('table', { name: 'Steps' })).toHaveTextContent('Load mw');
  });

  it('says so when it did not converge', () => {
    show(CPF, [outcome('andes', answerOf('cpf', { converged: false, status: 'no nose' }))]);
    expect(screen.getByRole('alert')).toHaveTextContent('did not converge: no nose');
  });
});

describe('the curves', () => {
  const curves = (count: number) => ({
    voltage: {
      x: [0, 1, 0.5],
      lines: Object.fromEntries(
        Array.from({ length: count }, (_, i) => [`bus:${i + 1}`, [1, 0.8, 0.5]]),
      ),
    },
  });

  it('draws them all while they are few, with no picker', () => {
    show(CPF, [outcome('andes', answerOf('cpf', { curves: curves(1) }))]);
    // The nose turns back, so its one line is drawn in two pieces.
    expect(screen.getAllByText('North (bus:1)|')).toHaveLength(2);
    expect(screen.queryByRole('group', { name: /to plot/ })).toBeNull();
  });

  it('has a picker when they are many', async () => {
    show(CPF, [outcome('andes', answerOf('cpf', { curves: curves(20) }))]);
    expect(screen.getByText('12 of 20 lines drawn, up to 12 at once.')).toBeInTheDocument();
    expect(screen.getByRole('checkbox', { name: 'bus:15' })).toBeDisabled();
    await userEvent.click(screen.getByRole('checkbox', { name: 'North (bus:1)' }));
    await userEvent.type(
      screen.getByRole('textbox', { name: 'Filter the lines of Voltage against loading' }),
      'bus:15',
    );
    await userEvent.click(screen.getByRole('checkbox', { name: 'bus:15' }));
    expect(screen.queryAllByText('North (bus:1)|')).toHaveLength(0);
    expect(screen.getAllByText('bus:15|')).toHaveLength(2);
  });
});

describe('several engines', () => {
  const study: StudyComparison = {
    routine: 'contingency',
    quantities: [
      {
        quantity: 'outages.max_loading_pct',
        label: 'Highest loading',
        unit: '%',
        largest: 2.5,
        at: 'branch:1-2-1',
        rms: 2.5,
        compared: 1,
        scale: 122.5,
      },
      {
        quantity: 'summary.studied',
        label: 'Outages studied',
        unit: '1',
        largest: 0,
        at: '',
        rms: 0,
        compared: 1,
        scale: 1,
      },
    ],
    only: { reference: ['outages: branch:7-8-1'], other: [] },
    disagreements: [{ quantity: 'summary.secure', at: '', reference: false, other: true }],
  };

  it('shows an outage that leaves load dark as plainly as one past a limit', () => {
    const analysis = {
      ...CONTINGENCY,
      summary: [
        { ...column('with_load_lost', 'Outages that leave load without supply'), alarm: true },
        { ...column('with_violations', 'Outages past a limit'), alarm: true },
      ],
      tables: [
        {
          name: 'outages',
          label: 'Outages',
          by: ['key'],
          columns: [
            column('key', 'Taken out', 'key'),
            {
              ...column('load_lost_mw', 'Load without supply', 'number', 'MW'),
              alarm: true,
              none: 'depends on the engine',
            },
            { ...column('violations', 'Violations', 'number', '1'), alarm: true },
          ],
        },
      ],
    };
    const answer = answerOf('contingency', {
      summary: { with_load_lost: 1, with_violations: 0 },
      tables: {
        outages: [
          { key: 'branch:1-2-1', load_lost_mw: 12.5, violations: 0 },
          { key: 'branch:2-3-1', load_lost_mw: 0, violations: 2 },
          { key: 'gen:1-1', load_lost_mw: null, violations: 0 },
        ],
      },
    });
    show(analysis, [outcome('sienna', answer)]);
    const grid = 'study-contingency-sienna-table-outages';
    const cell = (row: number, name: string) => screen.getByTestId(`${grid}-cell-${row}-${name}`);
    expect(cell(0, 'load_lost_mw')).toHaveTextContent('12.5');
    expect(cell(0, 'load_lost_mw')).toHaveClass('text-danger');
    expect(cell(1, 'violations')).toHaveClass('text-danger');
    expect(cell(1, 'load_lost_mw')).toHaveTextContent('0');
    expect(cell(1, 'load_lost_mw')).not.toHaveClass('text-danger');
    // Which unit takes over is the engine's: no number, and not zero.
    expect(cell(2, 'load_lost_mw')).toHaveTextContent('depends on the engine');
    expect(screen.getByTestId('study-contingency-sienna-summary-with_load_lost')).toHaveClass(
      'text-danger',
    );
    expect(screen.getByTestId('study-contingency-sienna-summary-with_violations')).not.toHaveClass(
      'text-danger',
    );
  });

  it('says that nothing was found where a list of findings is empty', () => {
    const empty = 'No check of the data found anything that is likely to be wrong.';
    const found = {
      name: 'findings',
      label: 'Findings',
      by: ['key'],
      columns: [column('key', 'Key', 'key')],
    };
    const analysis = { ...CONTINGENCY, summary: [], tables: [{ ...found, empty }] };
    const none = answerOf('contingency', { tables: { findings: [] } });
    show(analysis, [outcome('sienna', none)]);
    const id = 'study-contingency-sienna-table-findings';
    expect(screen.getByTestId(`${id}-nothing`)).toHaveTextContent(`Nothing was found. ${empty}`);
    expect(screen.queryByTestId(id)).toBeNull();
    cleanup();

    // An analysis that came to no end looked at nothing.
    show(analysis, [outcome('sienna', { ...none, converged: false })]);
    expect(screen.queryByTestId(`${id}-nothing`)).toBeNull();
  });

  it('says where the second differs, above the answers of both', async () => {
    show(
      CONTINGENCY,
      [outcome('sienna', contingency(120)), outcome('pandapower', contingency(122.5))],
      [{ engine: 'pandapower', study }],
    );
    expect(screen.getByTestId('study-difference-sentence')).toHaveTextContent(
      'pandapower differs from Sienna in 1 of 2 quantities by more than 0.1 % of the largest value, at most by 2 %; answers 1 entry differently; 1 row is in one of them only.',
    );
    const quantities = screen.getByTestId('study-difference-quantities-pandapower');
    expect(quantities).toHaveTextContent('Outages, highest loading');
    expect(screen.getByTestId('study-difference-disagreements-pandapower')).toHaveTextContent(
      'Secure',
    );
    expect(screen.getByText('Only Sienna has 1 row')).toBeInTheDocument();
    await userEvent.click(screen.getByTestId('analysis-engine-tab-pandapower'));
    expect(screen.getByTestId('study-contingency-pandapower-table-outages')).toHaveTextContent(
      '122.5',
    );
  });

  it('names first the engine that found no solution, and compares the others', () => {
    const none = answerOf('contingency', { converged: false, status: 'the base case diverges' });
    const unsolved = [{ engine: 'sienna', status: 'the base case diverges' }];
    show(
      CONTINGENCY,
      [
        outcome('sienna', none),
        outcome('andes', contingency(120)),
        outcome('pandapower', contingency(122.5)),
      ],
      [{ engine: 'pandapower', study }],
      unsolved,
    );
    expect(screen.getByTestId('analysis-failures').textContent).toBe(
      'Sienna found no solution: the base case diverges. It is left out of the comparison.',
    );
    // The first that has a solution is what the other is compared with.
    expect(screen.getByTestId('study-difference-sentence')).toHaveTextContent(
      /^pandapower differs from ANDES/,
    );
    cleanup();

    show(CONTINGENCY, [outcome('andes', contingency(120)), outcome('sienna', none)], [], unsolved);
    expect(screen.getByTestId('analysis-failures').textContent).toBe(
      'Sienna found no solution: the base case diverges. Only ANDES has a solution, so nothing is compared.',
    );
    expect(screen.queryByTestId('study-differences')).toBeNull();
  });

  it('writes the name of a quantity whole', () => {
    show(
      CONTINGENCY,
      [outcome('sienna', contingency(120)), outcome('pandapower', contingency(122.5))],
      [{ engine: 'pandapower', study }],
    );
    const name = within(screen.getByTestId('study-difference-quantities-pandapower')).getByText(
      'Outages, highest loading',
    );
    expect(name).not.toHaveClass('truncate');
    expect(name).toHaveClass('break-words');
  });

  it('keeps what was set in a result while the panel is elsewhere, and not in the next', async () => {
    const user = userEvent.setup();
    const names = Array.from({ length: 14 }, (_, index) => `bus:9|${index + 1}`);
    const wave = { x: [0, 1], lines: Object.fromEntries(names.map((name) => [name, [1, 2]])) };
    const answers = () =>
      ['andes', 'veragrid'].map((engine) =>
        outcome(engine, answerOf('cpf', { curves: { voltage: wave } })),
      );
    show(CPF, answers());
    await user.click(screen.getByTestId('analysis-engine-tab-veragrid'));
    const chart = () => within(screen.getByTestId('study-cpf-veragrid-curves-voltage'));
    const box = (name: string) => chart().getByRole('checkbox', { name });
    await user.click(box('bus:9|1'));
    await user.click(box('bus:9|14'));
    await user.type(chart().getByRole('textbox'), '9|1');

    // The view over the whole window draws another panel, and the diagram a third.
    cleanup();
    render(<AnalysisResultsPanel />);
    expect(chart().getByRole('textbox')).toHaveValue('9|1');
    expect(box('bus:9|1')).not.toBeChecked();
    expect(box('bus:9|14')).toBeChecked();

    // Run again, it is another result, which begins as every one does.
    cleanup();
    show(CPF, answers());
    await user.click(screen.getByTestId('analysis-engine-tab-veragrid'));
    expect(chart().getByRole('textbox')).toHaveValue('');
    // What was set in the one before is not held any longer.
    expect(Object.keys(useKeptStore.getState().views)).toHaveLength(1);
    expect(box('bus:9|1')).toBeChecked();
  });

  it('keeps the filter and the order of a table while the panel is elsewhere', async () => {
    const user = userEvent.setup();
    show(CONTINGENCY, [outcome('sienna', contingency(120)), outcome('andes', contingency(9))]);
    const table = () => within(screen.getByTestId('study-contingency-sienna-table-outages'));
    await user.click(table().getAllByRole('columnheader')[0]!.querySelector('button')!);
    const order = () =>
      table()
        .getAllByRole('columnheader')
        .map((header) => header.getAttribute('aria-sort'));
    const sorted = order();
    expect(sorted).toContain('ascending');
    cleanup();
    render(<AnalysisResultsPanel />);
    expect(order()).toEqual(sorted);
  });

  it('says before the numbers why two right answers differ', () => {
    const notes = ['The two cost about the same.'];
    show(
      CONTINGENCY,
      [outcome('sienna', contingency(120)), outcome('pandapower', contingency(122.5))],
      [{ engine: 'pandapower', study: { ...study, notes } }],
    );
    const note = screen.getByText('The two cost about the same.');
    const table = screen.getByTestId('study-difference-quantities-pandapower');
    expect(note.compareDocumentPosition(table)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it('says over the largest differences of how many steps they are', () => {
    const covered = {
      unit: 'h',
      until: 5,
      asked: 23,
      reference_until: 23,
      comparison_until: 5,
      steps: 6,
      of_steps: 24,
    };
    show(
      CONTINGENCY,
      [outcome('sienna', contingency(120)), outcome('pandapower', contingency(122.5))],
      [{ engine: 'pandapower', study: { ...study, covered } }],
    );
    expect(screen.getByTestId('study-difference-sentence')).toHaveTextContent(
      /^At the 6 of 24 steps that both answered, up to 5 h: pandapower differs/,
    );
    expect(
      screen.getByRole('columnheader', { name: /Largest difference, 6 of 24 steps/ }),
    ).toBeInTheDocument();
  });

  it('says so when both answer the same, and lays their curves over each other', () => {
    const answer = answerOf('cpf', {
      curves: { voltage: { x: [0, 1], lines: { 'bus:1': [1, 0.8] } } },
    });
    show(
      CPF,
      [outcome('andes', answer), outcome('veragrid', answer)],
      [
        {
          engine: 'veragrid',
          study: {
            ...study,
            quantities: [],
            only: { reference: [], other: [] },
            disagreements: [],
          },
        },
      ],
    );
    expect(screen.getByTestId('study-difference-sentence')).toHaveTextContent(
      'VeraGrid gives the same values as ANDES.',
    );
    const overlay = within(screen.getByTestId('study-difference-curves-voltage'));
    expect(screen.queryByTestId('study-methods')).toBeNull();
    expect(screen.getByTestId('study-differences')).toHaveAttribute('open');
    expect(overlay.getByText('ANDES: North (bus:1)|')).toBeInTheDocument();
    expect(overlay.getByText('VeraGrid: North (bus:1)|6 4')).toBeInTheDocument();
  });

  it('says it in one line, closed, where there are no curves to lay over each other', () => {
    const near = { ...study.quantities[1]!, largest: 1e-6, scale: 1 };
    show(
      CONTINGENCY,
      [outcome('sienna', contingency(120)), outcome('pandapower', contingency(120))],
      [
        {
          engine: 'pandapower',
          study: {
            ...study,
            quantities: [near],
            only: { reference: [], other: [] },
            disagreements: [],
          },
        },
      ],
    );
    expect(screen.getByTestId('study-differences')).not.toHaveAttribute('open');
    expect(screen.getAllByTestId('study-difference-sentence')).toHaveLength(1);
    expect(screen.getByTestId('study-difference-sentence')).toHaveTextContent(
      'pandapower agrees with Sienna',
    );
  });

  it('says how each engine worked it out where they did it in two ways', () => {
    show(CONTINGENCY, [
      outcome('sienna', contingency(120)),
      outcome('pandapower', { ...contingency(122), method: 'AC, by Newton-Raphson' }),
    ]);
    const methods = within(screen.getByTestId('study-differences')).getByTestId('study-methods');
    expect(methods).toHaveTextContent('Sienna: DC');
    expect(methods).toHaveTextContent('pandapower: AC, by Newton-Raphson');
  });

  it('shows no differences when one of the two failed', () => {
    show(CONTINGENCY, [
      outcome('sienna', contingency(120)),
      {
        ...outcome('pandapower', contingency(1)),
        ran: false,
        document: null,
        problem: { detail: 'pandapower found no solution.' },
      },
    ]);
    expect(screen.queryByTestId('study-differences')).toBeNull();
  });
});
