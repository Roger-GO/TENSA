/** The runs of the Analysis tab in the HTML report, from the store to the document. */
import { afterEach, describe, expect, it } from 'vitest';
import type { AnalysisReadiness, RunAnalysisResponse } from '@/api/analysisTypes';
import { reportAnalyses } from '@/lib/analysisReport';
import { buildHtmlReport, hasReportContent } from '@/lib/htmlReport';
import { useAnalysesStore, type AnalysisRun } from '@/store/analyses';
import { answerOf, CPF, PFLOW, TDS } from '../helpers/analyses';

function ran(analysis: AnalysisReadiness, response: object, more: object = {}): void {
  useAnalysesStore.setState((state) => ({
    runs: {
      ...state.runs,
      [analysis.routine]: {
        id: 1,
        request: {},
        response: { comparisons: [], ...response } as unknown as RunAnalysisResponse,
        analysis,
        waiting: [],
        at: new Date(2026, 11, 24, 2, 26).getTime(),
        stale: false,
        ...more,
      } as unknown as AnalysisRun,
    },
  }));
}

const outcome = (engine: string, document: object | null, more: object = {}) => ({
  engine,
  ran: true,
  seconds: 2.9,
  start_seconds: 0,
  problem: null,
  notes: [],
  document,
  ...more,
});

const series = (of: string, y: (number | null)[]) => ({
  quantity: 'voltage',
  of,
  t: [0, 1, 2],
  y,
});

function html(): string {
  return buildHtmlReport({
    caseName: 'wscc9',
    files: [],
    generatedAt: new Date(2026, 11, 24, 3, 0),
    versions: null,
    pflow: null,
    comparison: null,
    runs: [],
    eig: null,
    analyses: reportAnalyses(),
    andesReports: [],
  });
}

afterEach(() => useAnalysesStore.getState().clear());

describe('reportAnalyses', () => {
  it('has nothing before an analysis was run, and is enough for a report after one', () => {
    const nothing = { pflow: null, comparison: null, runs: [], eig: null };
    expect(hasReportContent({ ...nothing, analyses: reportAnalyses() })).toBe(false);
    ran(PFLOW, { outcomes: [outcome('andes', { status: 'completed', tables: {} })] });
    expect(hasReportContent({ ...nothing, analyses: reportAnalyses() })).toBe(true);
  });

  it('charts the engines of a time-domain run together and says how far apart they are', () => {
    const keys = Array.from({ length: 30 }, (_, index) => `bus:${index + 1}`);
    const document = (status: string) => ({
      status,
      tables: {},
      series: keys.map((key) => series(key, [1, null, 0.9])),
    });
    ran(TDS, {
      outcomes: [
        outcome('andes', document('completed')),
        outcome('sienna', document('aborted'), { notes: ['A <b>note</b>.'] }),
      ],
      comparisons: [
        {
          engine: 'sienna',
          power_flow: null,
          series: [
            {
              quantity: 'voltage',
              key: 'bus:7',
              unit: 'pu',
              max_diff: 0.658,
              max_diff_t: 1.0001,
              rms_diff: 0.0267,
              swing_ref: 0.682,
              within_tolerance: false,
              tolerance: 0.001,
            },
          ],
          eigenvalues: [],
          model_notes: ['Sienna ran without the governor of gen:1-1.'],
        },
      ],
    });
    const [analysis] = reportAnalyses();
    expect(analysis?.remarks).toEqual([
      'ANDES: done in 2.9 s',
      'Sienna: stopped after 2.9 s, with what it had',
    ]);
    const charts = (analysis?.blocks ?? []).flatMap((block) =>
      block.kind === 'chart' ? [block.chart] : [],
    );
    // Ten elements on two engines are what a chart has room for, and it says so.
    expect(charts.map(({ title, unit }) => `${title} (${unit})`)).toEqual([
      'Bus voltage, the first 10 of 30 elements (pu)',
    ]);
    expect(charts[0]?.series.slice(0, 3).map(({ name }) => name)).toEqual([
      'ANDES: bus:1',
      'Sienna: bus:1',
      'ANDES: bus:2',
    ]);
    expect(charts[0]?.series).toHaveLength(20);
    expect(charts[0]?.series[0]?.y).toEqual([1, NaN, 0.9]);

    const page = html();
    expect(page).toContain('<h2>Time domain</h2>');
    expect(page).toContain('Sienna follows ANDES to within 3.9 % RMS');
    expect(page).toContain('Sienna ran without the governor of gen:1-1.');
    expect(page).toContain('0.0267');
    expect(page).toContain('A &lt;b&gt;note&lt;/b&gt;.');
    expect(page).not.toContain('<b>note');
  });

  it('writes the tables of a power flow, and why an engine has none', () => {
    const pflow = {
      converged: true,
      buses: [{ key: 'bus:1', v_pu: 1.04, angle_rad: Math.PI / 6 }],
      branches: [],
      generators: [],
      loads: [],
    };
    const problem = { status: 422, category: 'x', detail: 'No reference bus.' };
    ran(
      PFLOW,
      {
        outcomes: [
          outcome('andes', { status: 'completed', tables: { pflow } }),
          outcome('pandapower', null, { ran: false, problem }),
        ],
      },
      { stale: true },
    );
    const page = html();
    expect(page).toContain('<h4>Buses (1)</h4>');
    expect(page).toMatch(/bus:1<\/td><td class="n">1\.04<\/td><td class="n">30</);
    expect(page).toContain('<h3>pandapower (failed)</h3>\n<p>No reference bus.</p>');
    expect(page).toContain('The case was edited after this run.');
  });

  it('says of machines out of step when and which, and not among the notes', () => {
    ran(PFLOW, {
      outcomes: [
        outcome(
          'andes',
          { status: 'failed', tables: {} },
          {
            notes: ['The machines fell out of step.'],
            out_of_step: { t: 2.5, ahead: 'gen:2-1', behind: 'gen:1-1' },
          },
        ),
      ],
    });
    const page = html();
    expect(page).toContain(
      'The machines lost step at t = 2.5 s: the rotors of gen:2-1 and gen:1-1',
    );
    expect(page).not.toContain('fell out of step');
  });

  it('draws the curves of a study over their own axis, and its summary and tables', () => {
    const [curves] = CPF.curves;
    const table: AnalysisReadiness['tables'][number] = {
      name: 'steps',
      label: 'Steps',
      by: ['bus'],
      columns: [
        { name: 'bus', label: 'Bus', kind: 'key', unit: '' },
        { name: 'margin_mw', label: 'Margin', kind: 'number', unit: 'MW' },
        { name: 'q_mvar', label: 'Q', kind: 'number', unit: 'MVAr' },
      ],
    };
    const answer = answerOf('cpf', {
      curves: { [curves!.name]: { x: [1, 2, 1.5], lines: { 'bus:4': [1, 0.7, 0.5] } } },
      tables: { steps: [{ bus: 'bus:4', margin_mw: 12.5, q_mvar: null }] },
      notes: ['Said once.'],
    });
    ran(
      { ...CPF, tables: [table] },
      {
        outcomes: [
          outcome(
            'andes',
            { status: 'completed', tables: { study: answer } },
            { notes: ['Said once.'] },
          ),
        ],
      },
    );
    const page = html();
    expect(page).toMatch(/<h4>Steps \(1\)<\/h4>\n.*\n.*Bus<.*Margin \(MW\)</);
    // The engine gives no Q, so there is no column of it.
    expect(page).not.toContain('Q (MVAr)');
    expect(page).toContain(`text-anchor="end">${curves!.x}`);
    expect(page.split('Said once.')).toHaveLength(2);
  });

  it('prints a small matrix whole and says of a large one that it does not', () => {
    const matrix = (size: number) => {
      const keys = Array.from({ length: size }, (_, index) => `bus:${index + 1}`);
      return {
        kind: 'ybus',
        row_keys: keys,
        column_keys: keys,
        data: keys.map(() => keys.map(() => 0.25)),
      };
    };
    const show = (size: number) =>
      ran({ ...PFLOW, routine: 'matrices', label: 'Network matrices' } as AnalysisReadiness, {
        outcomes: [outcome('andes', { status: 'completed', tables: { matrix: matrix(size) } })],
      });
    show(3);
    expect(html()).toContain('<h4>Values (3)</h4>');
    show(60);
    expect(html()).toContain('ybus: 60 rows by 60 columns. It is too large to print');
    expect(html()).not.toContain('<h4>Values');
  });
});
