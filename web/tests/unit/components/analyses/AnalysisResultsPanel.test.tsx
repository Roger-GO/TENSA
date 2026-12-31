import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { AnalysisOutcome, RunAnalysisRequest } from '@/api/analysisTypes';
import type { DocumentComparison } from '@/api/analysisTypes';
import { AnalysisResultsPanel } from '@/components/analyses/AnalysisResultsPanel';
import { useLayoutStore } from '@/store/layout';
import { useEditJournalStore } from '@/store/editJournal';
import { useStaleResultsStore } from '@/store/staleResults';
import { useAnalysesStore } from '@/store/analyses';
import type { AnalysisRun } from '@/store/analyses';

vi.mock('@/api/queries', () => ({}));
vi.mock('@/components/plots/UPlot', () => ({
  UPlot: ({ options }: { options: { series: { label?: string }[] } }) => (
    <div data-testid="mock-uplot">{options.series.map((series) => series.label).join(', ')}</div>
  ),
}));

const request: RunAnalysisRequest = {
  routine: 'pflow',
  engines: ['andes'],
  options: {},
  engine_options: {},
  load_model: null,
  disturbances: null,
  tolerances: {},
};

function outcome(engine: string, overrides: Partial<AnalysisOutcome> = {}): AnalysisOutcome {
  return {
    engine,
    ran: true,
    seconds: 0.25,
    start_seconds: 0,
    document: {
      tensa_results: 1,
      engine: { name: engine, versions: {} },
      status: 'completed',
      series: [],
      tables: {
        pflow: {
          converged: true,
          buses: [{ key: 'bus:9', v_pu: 1.02, angle_rad: Math.PI / 2 }],
          branches: [],
          generators: [],
          loads: [],
        },
      },
    },
    problem: null,
    notes: [],
    ...overrides,
  };
}

function emptyComparison(engine: string): DocumentComparison {
  return {
    engine,
    engine_reference: { name: 'andes', versions: {} },
    engine_comparison: { name: engine, versions: {} },
    operating_point_differs: false,
    power_flow: null,
    series: [],
    not_comparable: [],
    unmatched_series_reference: [],
    unmatched_series_comparison: [],
    eigenvalues: [],
    unmatched_eigenvalues_reference: [],
    unmatched_eigenvalues_comparison: [],
    errors: [],
  } as DocumentComparison;
}

function seed(run: AnalysisRun | null) {
  useAnalysesStore.setState({
    runs: run === null ? {} : { pflow: run },
    shown: run === null ? null : 'pflow',
    routine: 'pflow',
  });
}

function runWith(outcomes: AnalysisOutcome[], comparisons: DocumentComparison[] = []): AnalysisRun {
  return {
    id: 1,
    request,
    response: { routine: 'pflow', outcomes, comparisons },
    analysis: null,
    waiting: [],
    at: 1_700_000_000_000,
    stale: false,
  };
}

describe('AnalysisResultsPanel', () => {
  beforeEach(() => seed(null));
  afterEach(() => {
    cleanup();
    seed(null);
  });

  it('offers to run an analysis when there is no run', () => {
    render(<AnalysisResultsPanel />);
    fireEvent.click(screen.getByRole('button', { name: 'Run an analysis' }));
    expect(useLayoutStore.getState().rightSidebarTab).toBe('analysis');
  });

  it('names the engines still at work, and keeps the picked engine as others answer', () => {
    const early = { ...runWith([outcome('andes'), outcome('veragrid')]), waiting: ['sienna'] };
    seed(early);
    render(<AnalysisResultsPanel />);
    expect(screen.getByTestId('analysis-waiting').textContent).toBe('Still running: Sienna');
    expect(screen.queryByText(/^Ran /)).toBeNull();
    expect(screen.queryByTestId('analysis-run-again')).toBeNull();
    fireEvent.click(screen.getByTestId('analysis-engine-tab-veragrid'));
    act(() =>
      seed({
        ...runWith([outcome('andes'), outcome('sienna'), outcome('veragrid')]),
        at: early.at + 5000,
      }),
    );
    expect(screen.queryByTestId('analysis-waiting')).toBeNull();
    expect(screen.getByTestId('analysis-engine-tab-veragrid').getAttribute('data-state')).toBe(
      'active',
    );
  });

  it('opens on an engine that has an answer, and stays on it as others answer', () => {
    const failed = {
      ...outcome('andes'),
      ran: false,
      document: null,
      problem: { detail: 'No.' },
    } as ReturnType<typeof outcome>;
    const first = { ...runWith([failed]), waiting: ['sienna', 'veragrid'] };
    seed(first);
    render(<AnalysisResultsPanel />);
    const active = () =>
      screen
        .getAllByRole('tab')
        .filter((tab) => tab.getAttribute('data-state') === 'active')
        .map((tab) => tab.getAttribute('data-testid'));
    act(() => seed({ ...first, ...runWith([failed, outcome('veragrid')]) }));
    expect(active()).toEqual(['analysis-engine-tab-veragrid']);
    act(() => seed({ ...first, ...runWith([failed, outcome('sienna'), outcome('veragrid')]) }));
    expect(active()).toEqual(['analysis-engine-tab-veragrid']);
  });

  it('shows the run header, stale warning, tables in degrees, and Run again', () => {
    const run = runWith([outcome('andes')]);
    run.stale = true;
    seed(run);
    render(<AnalysisResultsPanel />);
    expect(screen.getByText('Results of the case before your last change')).toBeDefined();
    expect(screen.getByTestId('analysis-pflow-andes-buses-cell-bus:9-angle_deg').textContent).toBe(
      '90',
    );
    fireEvent.click(screen.getByRole('button', { name: 'Run again…' }));
    expect(useAnalysesStore.getState().routine).toBe('pflow');
  });

  it('names the change since the run, and goes on Undo', () => {
    const { record } = useEditJournalStore.getState();
    seed({ ...runWith([outcome('andes')]), madeOn: useStaleResultsStore.getState().changes });
    render(<AnalysisResultsPanel />);
    act(() => record({ op: 'edit', model: 'PQ', idx: 'PQ_1', params: { p0: 1 } }));
    expect(screen.getByTestId('analysis-stale')).toHaveTextContent(
      'Results of the case before you changed p0 of PQ_1',
    );
    act(() => record({ op: 'undo' }));
    expect(screen.queryByTestId('analysis-stale')).toBeNull();
  });

  it('shows a failure with its recovery command without hiding the other engine', () => {
    seed(
      runWith([
        outcome('andes'),
        outcome('veragrid', {
          ran: false,
          document: null,
          problem: {
            detail: 'VeraGrid is not installed.',
            recovery: { install_command: 'pip install tensa[veragrid]' },
          },
        }),
      ]),
    );
    render(<AnalysisResultsPanel />);
    expect(screen.getByRole('alert').textContent).toBe(
      'VeraGrid failed: VeraGrid is not installed.',
    );
    fireEvent.click(screen.getByTestId('analysis-engine-tab-veragrid'));
    expect(screen.getAllByRole('alert')).toHaveLength(1);
    expect(screen.getByText('pip install tensa[veragrid]')).toBeDefined();
  });

  it('says over the largest differences up to when they are of', () => {
    const comparison = emptyComparison('veragrid');
    comparison.series = [
      {
        quantity: 'voltage',
        key: 'bus:1',
        unit: 'pu',
        samples: 5,
        t_start: 0,
        t_end: 3.2,
        max_diff: 0.2,
        max_diff_t: 1,
        rms_diff: 0.1,
        swing_ref: 0.3,
        within_tolerance: false,
        tolerance: 0.001,
      },
    ];
    comparison.covered = {
      unit: 's',
      until: 3.2,
      asked: 10,
      reference_until: 10,
      comparison_until: 3.2,
      steps: null,
      of_steps: null,
    };
    seed(runWith([outcome('andes'), outcome('veragrid')], [comparison]));
    render(<AnalysisResultsPanel />);
    expect(screen.getAllByTestId('analysis-difference-sentence')[0]).toHaveTextContent(
      /^Up to 3.2 s of the 10 s asked for, where VeraGrid stopped: VeraGrid /,
    );
    for (const heading of ['Largest difference, up to 3.2 s', 'RMS difference, up to 3.2 s'])
      expect(screen.getByRole('columnheader', { name: new RegExp(heading) })).toBeInTheDocument();
  });

  it('puts differences above the engine tables and reveals all rows on request', () => {
    const comparison = emptyComparison('veragrid');
    comparison.power_flow = {
      converged_reference: true,
      converged_comparison: true,
      rows: [
        {
          quantity: 'voltage',
          key: 'bus:9',
          unit: 'pu',
          reference: 1,
          value: 1.012,
          diff: 0.012,
          within_tolerance: false,
          tolerance: 0.001,
        },
        {
          quantity: 'voltage',
          key: 'bus:8',
          unit: 'pu',
          reference: 1,
          value: 1,
          diff: 0,
          within_tolerance: true,
          tolerance: 0.001,
        },
      ],
      unmatched: { missing_in_comparison: [], missing_in_reference: [] },
    };
    seed(runWith([outcome('andes'), outcome('veragrid')], [comparison]));
    render(<AnalysisResultsPanel />);
    expect(
      screen
        .getByTestId('analysis-differences')
        .compareDocumentPosition(screen.getByRole('tablist')) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(screen.getByTestId('analysis-difference-sentence').textContent).toContain(
      'VeraGrid differs from ANDES',
    );
    expect(screen.queryByTestId('analysis-difference-table-veragrid-row-voltage|bus:8')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Show all' }));
    expect(
      screen.getByTestId('analysis-difference-table-veragrid-row-voltage|bus:8'),
    ).toBeDefined();
  });

  it('says in one line that the engines agree, with the numbers a click away', () => {
    const comparison = emptyComparison('veragrid');
    comparison.power_flow = {
      converged_reference: true,
      converged_comparison: true,
      rows: [
        {
          quantity: 'angle_rel',
          key: 'bus:9',
          unit: 'rad',
          reference: 1,
          value: 1,
          diff: 0,
          within_tolerance: true,
          tolerance: 0.001,
        },
      ],
      unmatched: { missing_in_comparison: [], missing_in_reference: [] },
    };
    seed(runWith([outcome('andes'), outcome('veragrid')], [comparison]));
    render(<AnalysisResultsPanel />);
    expect(screen.getByTestId('analysis-differences')).not.toHaveAttribute('open');
    expect(screen.getAllByText(/agree/)).toHaveLength(1);
    expect(screen.getByTestId('analysis-difference-sentence')).toHaveTextContent(
      'VeraGrid agrees with ANDES within the tolerances.',
    );
    expect(screen.queryByRole('button', { name: 'Show all' })).toBeNull();
    // The quantity by its label, with its unit in a column.
    const row = screen.getByTestId('analysis-difference-table-veragrid-row-angle_rel|bus:9');
    expect(row).toHaveTextContent('Relative bus angle');
    expect(row).toHaveTextContent('rad');
    expect(row).not.toHaveTextContent('angle_rel');
  });

  it('keeps them open where the engines agree and something is in one of them only', () => {
    const comparison = emptyComparison('veragrid');
    comparison.power_flow = {
      converged_reference: true,
      converged_comparison: true,
      rows: [
        {
          quantity: 'voltage',
          key: 'bus:9',
          unit: 'pu',
          reference: 1,
          value: 1,
          diff: 0,
          within_tolerance: true,
          tolerance: 0.001,
        },
      ],
      unmatched: { missing_in_comparison: ['bus:4'], missing_in_reference: [] },
    };
    seed(runWith([outcome('andes'), outcome('veragrid')], [comparison]));
    render(<AnalysisResultsPanel />);
    expect(screen.getByTestId('analysis-differences')).toHaveAttribute('open');
    expect(screen.getByText('Only ANDES has 1 element.')).toBeInTheDocument();
  });

  it('says above the differences what the engines do not model alike', () => {
    const comparison = emptyComparison('sienna');
    comparison.model_notes = ['Sienna ran without these models: EXDC2 of gen:1-1.'];
    comparison.eigenvalues = [
      {
        index_ref: 22,
        index_new: 10,
        eigenvalue_ref_re: -0.6,
        eigenvalue_ref_im: 6.9,
        eigenvalue_new_re: -0.7,
        eigenvalue_new_im: 6.9,
        distance: 0.1,
        frequency_hz_ref: 1.1,
        frequency_hz_new: 1.1,
        damping_ratio_ref: 0.087,
        damping_ratio_new: 0.101,
        within_tolerance: false,
      },
    ];
    seed(runWith([outcome('andes'), outcome('sienna')], [comparison]));
    render(<AnalysisResultsPanel />);
    expect(screen.getByTestId('analysis-difference-models-sienna').textContent).toContain(
      'EXDC2 of gen:1-1',
    );
    // A mode has a number, not a measure.
    const modes = screen.getByTestId('analysis-difference-modes-sienna');
    expect(modes.textContent).toContain('22');
    expect(modes.textContent).not.toContain('22.000');
  });

  it('says before the numbers that two engines follow different methods', () => {
    const comparison = emptyComparison('veragrid');
    const note = 'The two follow different methods, so their currents are not meant to be equal.';
    comparison.short_circuit = {
      rows: [
        {
          quantity: 'ik',
          key: 'bus:9',
          unit: 'kA',
          reference: 10,
          value: 12,
          diff: 2,
          within_tolerance: false,
          tolerance: 0.5,
        },
      ],
      unmatched: { missing_in_comparison: [], missing_in_reference: [] },
      notes: [note],
    };
    seed(runWith([outcome('pandapower'), outcome('veragrid')], [comparison]));
    render(<AnalysisResultsPanel />);
    const table = screen.getByTestId('analysis-difference-table-veragrid');
    expect(
      screen.getByText(note).compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it('words the refusal of a case with models an engine lacks for the page', () => {
    seed(
      runWith([
        outcome('sienna', {
          ran: false,
          document: null,
          problem: {
            detail: 'Load it with on_unsupported "drop" to leave them out.',
            category: 'CaseLoadError',
            unsupported: [
              { model: 'EXDC2', bus: '1', id: '1' },
              { model: 'EXDC2', bus: '2', id: '1' },
              { model: 'IEESGO', bus: '3', id: '1' },
            ],
          },
        }),
      ]),
    );
    render(<AnalysisResultsPanel />);
    const failure = screen.getByTestId('analysis-failure-sienna');
    expect(failure).toHaveTextContent('EXDC2 at buses 1, 2; IEESGO at bus 3');
    expect(failure).toHaveTextContent('"Leave out models Sienna lacks"');
    expect(failure).not.toHaveTextContent('on_unsupported');
  });

  it('says a long reason of one engine of several in a sentence, with the rest behind More', async () => {
    const values = Array.from({ length: 9 }, (_, at) => `REPCA1 K${at} = 1 (it takes 0)`);
    const problem = {
      detail: `Wind (gen:5-1) has values VeraGrid does not take: ${values.join(', ')}`,
      category: 'CaseLoadError',
    };
    seed(runWith([outcome('andes'), outcome('veragrid', { ran: false, document: null, problem })]));
    render(<AnalysisResultsPanel />);
    const failures = screen.getByTestId('analysis-failures');
    expect(failures.querySelector('p')!.textContent).toBe(
      'VeraGrid failed: Wind (gen:5-1) has values VeraGrid does not take.',
    );
    expect(screen.queryByText(values[8]!)).toBeNull();
    await userEvent.click(within(failures).getByRole('button', { name: 'More about VeraGrid' }));
    expect(screen.getByText(values[8]!)).toBeInTheDocument();
  });

  it('says what a unit lacks beside its models, and does not call them models Sienna lacks', () => {
    const why = 'Harbour wind has a converter (REGCA1) and no plant control; Sienna needs REPCA1';
    seed(
      runWith([
        outcome('sienna', {
          ran: false,
          document: null,
          problem: {
            detail: why,
            category: 'CaseLoadError',
            unsupported: [{ model: 'REGCA1', bus: '5', id: '1', why }],
          },
        }),
      ]),
    );
    render(<AnalysisResultsPanel />);
    const failure = screen.getByTestId('analysis-failure-sienna');
    expect(failure).toHaveTextContent(`${why}. Tick`);
    expect(failure).not.toHaveTextContent('does not have these dynamic models');
  });

  it('gives the time-domain plot the height the results view has', () => {
    const tds = outcome('andes');
    tds.document = {
      ...tds.document!,
      series: [{ quantity: 'voltage', of: 'bus:1', unit: 'pu', t: [0, 1], y: [1, 1] }],
      tables: {},
    };
    useAnalysesStore.setState({
      runs: {
        tds: { ...runWith([tds]), response: { routine: 'tds', outcomes: [tds], comparisons: [] } },
      },
      shown: 'tds',
    });
    render(<AnalysisResultsPanel />);
    // jsdom lays nothing out: the plot is sized in units of the view, which is their box.
    expect(screen.getByTestId('analysis-tds-plot').className).toContain('cqh');
    expect(screen.getByTestId('analysis-results').className).toContain('[container-type:size]');
  });

  it('keeps the elements and the quantity of a time-domain plot while the panel is elsewhere', () => {
    const tds = outcome('andes');
    const series = (quantity: string, of: string) =>
      ({ quantity, of, unit: 'pu', t: [0, 1], y: [1, 1] }) as never;
    tds.document = {
      ...tds.document!,
      series: [
        series('voltage', 'bus:1'),
        series('rotor_speed', 'gen:1-1'),
        series('rotor_speed', 'gen:2-1'),
      ],
      tables: {},
    };
    useAnalysesStore.setState({
      runs: {
        tds: { ...runWith([tds]), response: { routine: 'tds', outcomes: [tds], comparisons: [] } },
      },
      shown: 'tds',
    });
    render(<AnalysisResultsPanel />);
    fireEvent.change(screen.getByTestId('analysis-tds-quantity'), {
      target: { value: 'rotor_speed' },
    });
    fireEvent.click(screen.getByRole('checkbox', { name: 'Plot gen:2-1' }));
    cleanup();
    render(<AnalysisResultsPanel />);
    expect(screen.getByTestId('analysis-tds-quantity')).toHaveValue('rotor_speed');
    expect(screen.getByRole('checkbox', { name: 'Plot gen:1-1' })).toBeChecked();
    expect(screen.getByRole('checkbox', { name: 'Plot gen:2-1' })).not.toBeChecked();
  });

  it.each([
    ['failed', 'Sienna did not get through: the run ended at 1 s'],
    ['aborted', 'Sienna stopped: the run ended at 1 s'],
  ] as const)('says first why a run ended %s, and once', (status, said) => {
    const sienna = outcome('sienna', { notes: ['the run ended at 1 s', 'a note'] });
    sienna.document = { ...sienna.document!, status };
    seed(runWith([outcome('andes'), sienna]));
    render(<AnalysisResultsPanel />);
    expect(screen.getByTestId('analysis-failures').textContent).toBe(said);
    fireEvent.click(screen.getByTestId('analysis-engine-tab-sienna'));
    expect(screen.getAllByText(/the run ended at 1 s/)).toHaveLength(1);
    expect(screen.getByText('a note')).toBeDefined();
    cleanup();
    seed(runWith([sienna]));
    render(<AnalysisResultsPanel />);
    expect(screen.getByTestId('analysis-ended-sienna').textContent).toBe('the run ended at 1 s');
    expect(screen.getAllByText(/the run ended at 1 s/)).toHaveLength(1);
  });

  it('warns of machines out of step above the results, as an answer and once', () => {
    const lost = (engine: string, status: 'completed' | 'failed') => {
      const of = outcome(engine, {
        notes: ['The machines fell out of step.', 'a note'],
        out_of_step: { t: 2.5, ahead: 'gen:2-1', behind: 'gen:1-1' },
      });
      return { ...of, document: { ...of.document!, status } };
    };
    seed(runWith([lost('andes', 'failed'), lost('veragrid', 'completed')]));
    render(<AnalysisResultsPanel />);
    const warning = screen.getByTestId('out-of-step-warning').textContent;
    expect(warning).toMatch(/ANDES: The machines lost step at t = 2.5 s: .*The run ended there/);
    expect(warning).toMatch(/VeraGrid: The machines lost step at t = 2.5 s: .*no longer run/);
    expect(screen.queryByTestId('analysis-failures')).toBeNull();
    expect(screen.queryByText(/did not converge/)).toBeNull();
    expect(screen.queryByText('The machines fell out of step.')).toBeNull();
    expect(screen.getByText('a note')).toBeDefined();
    cleanup();
    seed(runWith([lost('andes', 'failed')]));
    render(<AnalysisResultsPanel />);
    expect(screen.getByTestId('out-of-step-warning').textContent).toMatch(/^The machines lost/);
    expect(screen.queryByTestId('analysis-ended-andes')).toBeNull();
  });

  it('says that an analysis has no results, and does not show those of another as its own', () => {
    seed(runWith([outcome('andes')]));
    act(() => useAnalysesStore.getState().show('contingency'));
    render(<AnalysisResultsPanel />);
    expect(screen.getByRole('status').textContent).toBe('contingency: no results.');
    expect(screen.queryByTestId('analysis-results')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'pflow' }));
    expect(screen.getByTestId('analysis-results')).toBeDefined();
  });

  it('does not draw a differences section for one engine', () => {
    seed(runWith([outcome('andes')]));
    render(<AnalysisResultsPanel />);
    expect(screen.queryByTestId('analysis-differences')).toBeNull();
    expect(screen.queryByRole('tablist')).toBeNull();
    expect(screen.getByText('ANDES')).toBeDefined();
  });
});
