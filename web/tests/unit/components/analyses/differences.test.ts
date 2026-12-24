import { describe, expect, it } from 'vitest';
import type { DocumentComparison, AnalysisDocument } from '@/api/analysisTypes';
import {
  buildComparisonPlot,
  differenceSentences,
  notComparedLines,
  outsideRows,
} from '@/components/analyses/differences';

function comparison(overrides: Partial<DocumentComparison> = {}): DocumentComparison {
  return {
    engine: 'veragrid',
    engine_reference: { name: 'andes', versions: {} },
    engine_comparison: { name: 'veragrid', versions: {} },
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
    ...overrides,
  } as DocumentComparison;
}

describe('analysis differences', () => {
  const row = {
    quantity: 'voltage',
    key: 'bus:9',
    unit: 'pu',
    reference: 1,
    value: 1,
    diff: 0,
    within_tolerance: true,
    tolerance: 0.001,
  };
  const none = { missing_in_comparison: [], missing_in_reference: [] };
  const pflow = (more: Partial<DocumentComparison['power_flow']> = {}) => ({
    converged_reference: true,
    converged_comparison: true,
    rows: [row],
    unmatched: none,
    not_comparable: [],
    ...more,
  });

  it('names every engine that agrees with the first that ran', () => {
    const same = comparison({ power_flow: pflow() });
    expect(differenceSentences([same], 'andes')).toEqual([
      'VeraGrid agrees with ANDES within the tolerances.',
    ]);
    expect(differenceSentences([same, { ...same, engine: 'pandapower' }], 'andes')).toEqual([
      'pandapower and VeraGrid agree with ANDES within the tolerances.',
    ]);
  });

  it('says once for a quantity what could not be compared, however many elements it has', () => {
    const reason = 'only one of the two results has a value';
    const rows = Array.from({ length: 245 }, (_, i) => ({
      quantity: 'q_from',
      key: `branch:${i + 1}`,
      reason,
    }));
    const missing = pflow({ not_comparable: [...rows, { quantity: 'q', key: 'gen:1-1', reason }] });
    expect(notComparedLines(comparison({ power_flow: missing }))).toEqual([
      `q_from at branch:1, branch:2, branch:3 and 242 more is not compared: ${reason}.`,
      `q at gen:1-1 is not compared: ${reason}.`,
    ]);
    expect(notComparedLines(comparison({ power_flow: pflow() }))).toEqual([]);
  });

  it('claims no agreement where nothing was judged', () => {
    const said = (more: Partial<DocumentComparison>) =>
      differenceSentences([comparison(more)], 'andes')[0];
    expect(said({})).toBe(
      'VeraGrid could not be compared with ANDES: the results have no value in common.',
    );
    expect(said({ power_flow: pflow({ converged_comparison: false }) })).toBe(
      'ANDES converged and VeraGrid did not.',
    );
    expect(
      said({ power_flow: pflow({ rows: [{ ...row, within_tolerance: null, tolerance: null }] }) }),
    ).toContain('none of the quantities has a tolerance');
  });

  it('judges an optimal power flow by its cost, a short circuit and a matrix too', () => {
    const opf = comparison({
      opf: {
        rows: [{ ...row, quantity: 'p', key: 'gen:1-1' }],
        unmatched: none,
        not_comparable: [],
        objective: {
          reference: 100,
          value: 110,
          diff: 10,
          relative_diff: 0.1,
          within_tolerance: false,
          tolerance: 0.001,
        },
        notes: [],
      },
    });
    expect(differenceSentences([opf], 'andes')).toEqual([
      'VeraGrid differs from ANDES at 1 of 2 elements. The largest is 10 USD/h at the whole system.',
    ]);
    const fault = comparison({
      short_circuit: {
        rows: [{ ...row, within_tolerance: false, diff: 2, unit: 'kA' }],
        unmatched: none,
        notes: [],
      },
    });
    expect(differenceSentences([fault], 'andes')[0]).toContain('The largest is 2 kA at bus:9.');
    const matrix = comparison({
      matrix: {
        kind: 'ptdf',
        differences: [
          {
            row_key: 'branch:1-2-1',
            col_key: 'bus:3',
            part: '',
            reference: 0.5,
            value: 0.7,
            diff: 0.2,
            within_tolerance: false,
            tolerance: 0.001,
          },
        ],
        outside_tolerance: 70,
        compared_entries: 400,
        unmatched_rows: none,
        unmatched_cols: none,
        notes: [],
      },
    });
    expect(differenceSentences([matrix], 'andes')).toEqual([
      'VeraGrid differs from ANDES at 70 of 400 entries. The largest is 0.2 at branch:1-2-1, bus:3.',
    ]);
  });

  it('counts differing buses and reports the largest difference', () => {
    const answer = comparison({
      power_flow: {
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
      },
    });
    expect(differenceSentences([answer], 'andes')[0]).toBe(
      'VeraGrid differs from ANDES at 1 of 2 elements. The largest is 0.012 pu at bus:9.',
    );
    expect(outsideRows(answer).table).toHaveLength(1);
  });

  it('aligns independent time axes, converts angles, and leaves nulls as gaps', () => {
    const document = (engine: string, t: number[], y: (number | null)[]): AnalysisDocument => ({
      tensa_results: 1,
      engine: { name: engine, versions: {} },
      status: 'completed',
      series: [{ quantity: 'angle', of: 'bus:1', unit: 'rad', t, y }],
      tables: {},
    });
    const plot = buildComparisonPlot(
      [
        { engine: 'andes', document: document('andes', [0, 1], [0, Math.PI]) },
        { engine: 'veragrid', document: document('veragrid', [0.5, 1], [null, Math.PI / 2]) },
      ],
      'angle',
      ['bus:1'],
    );
    expect([...plot.data[0]]).toEqual([0, 0.5, 1]);
    expect([...(plot.data[1] as Float64Array)]).toEqual([0, NaN, 180]);
    expect([...(plot.data[2] as Float64Array)]).toEqual([NaN, NaN, 90]);
    expect(plot.series.map((series) => series.label)).toEqual(['ANDES: bus:1', 'VeraGrid: bus:1']);
  });
});
