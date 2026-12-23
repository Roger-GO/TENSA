import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { AnalysisOutcome, RunAnalysisRequest } from '@/api/analysisTypes';
import type { DocumentComparison } from '@/api/analysisTypes';
import { AnalysisResultsPanel } from '@/components/analyses/AnalysisResultsPanel';
import { useLayoutStore } from '@/store/layout';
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
    request,
    response: { routine: 'pflow', outcomes, comparisons },
    analysis: null,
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

  it('shows the run header, stale warning, tables in degrees, and Run again', () => {
    const run = runWith([outcome('andes')]);
    run.stale = true;
    seed(run);
    render(<AnalysisResultsPanel />);
    expect(screen.getByText('The case was edited after this run')).toBeDefined();
    expect(screen.getByTestId('analysis-pflow-andes-buses-cell-bus:9-angle_deg').textContent).toBe(
      '90',
    );
    fireEvent.click(screen.getByRole('button', { name: 'Run again' }));
    expect(useAnalysesStore.getState().routine).toBe('pflow');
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

  it('does not draw a differences section for one engine', () => {
    seed(runWith([outcome('andes')]));
    render(<AnalysisResultsPanel />);
    expect(screen.queryByTestId('analysis-differences')).toBeNull();
    expect(screen.queryByRole('tablist')).toBeNull();
    expect(screen.getByText('ANDES')).toBeDefined();
  });
});
