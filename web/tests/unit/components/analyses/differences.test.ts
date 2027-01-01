import { describe, expect, it } from 'vitest';
import type { DocumentComparison, AnalysisDocument } from '@/api/analysisTypes';
import {
  buildComparisonPlot,
  differenceSentences,
  isSettled,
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

  it('begins with how far a comparison goes when an engine stopped early', () => {
    const early = {
      unit: 's',
      until: 3.2,
      asked: 10,
      reference_until: 10,
      comparison_until: 3.2,
      steps: null,
      of_steps: null,
    };
    const whole = comparison({ power_flow: pflow() });
    const part = comparison({ engine: 'sienna', power_flow: pflow(), covered: early });
    expect(differenceSentences([whole, part], 'andes')).toEqual([
      'Up to 3.2 s of the 10 s asked for, where Sienna stopped: Sienna agrees with ANDES within the tolerances.',
      'VeraGrid agrees with ANDES within the tolerances.',
    ]);
    expect(isSettled(whole)).toBe(true);
    // Agreement over a third of the run is not agreement on the run.
    expect(isSettled(part)).toBe(false);
    const both = comparison({
      power_flow: pflow({ rows: [{ ...row, diff: 0.1, within_tolerance: false }] }),
      covered: { ...early, reference_until: 3.2 },
    });
    expect(differenceSentences([both], 'andes')[0]).toMatch(
      /^Up to 3\.2 s of the 10 s asked for, where ANDES and VeraGrid stopped: VeraGrid differs from ANDES at 1 of 1 element/,
    );
  });

  it('does not call a comparison settled whose modes are mostly in one engine only', () => {
    const same = comparison({ power_flow: pflow() });
    const partly = {
      ...same,
      engine: 'sienna',
      unmatched_eigenvalues_reference: [3, 4],
    } as unknown as DocumentComparison;
    expect(differenceSentences([same, partly], 'andes')).toEqual([
      'VeraGrid agrees with ANDES within the tolerances.',
      'Sienna agrees with ANDES within the tolerances in what both have, and some of the results are in one of them only.',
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
      `Q from at branch:1, branch:2, branch:3 and 242 more is not compared: ${reason}.`,
      `Q at gen:1-1 is not compared: ${reason}.`,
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

  it('gives the time and the RMS of the largest difference of the series, and says why it can be large', () => {
    const series = (key: string, max_diff: number, rms_diff: number, within_tolerance = false) => ({
      quantity: 'voltage',
      key,
      unit: 'pu',
      max_diff,
      max_diff_t: 1.00012,
      rms_diff,
      swing_ref: 0.7,
      points: 100,
      within_tolerance,
      tolerance: 0.01,
    });
    const answer = comparison({
      events: [1, 1.1],
      series: [
        series('bus:4', 0.6634, 0.0171),
        series('bus:9', 0.2, 0.01),
        series('bus:1', 0.001, 0.0001, true),
      ] as unknown as DocumentComparison['series'],
    });
    expect(differenceSentences([answer, { ...answer, engine: 'pandapower' }], 'andes')).toEqual([
      'VeraGrid follows ANDES to within 2.4 % RMS of how far a quantity moves. The furthest apart is the bus voltage of bus:4, which moves over 0.7 pu and is 0.0171 pu RMS apart, 0.663 pu at most, at 1.0001 s. 2 of 3 series go past the tolerance at some instant.',
      'pandapower follows ANDES to within 2.4 % RMS of how far a quantity moves. The furthest apart is the bus voltage of bus:4, which moves over 0.7 pu and is 0.0171 pu RMS apart, 0.663 pu at most, at 1.0001 s. 2 of 3 series go past the tolerance at some instant.',
      'The step in which something is switched is left out: the engines record the jump a step apart.',
    ]);
    // A unit that trips is said once, whatever number of engines is compared.
    const tripped = { ...answer, tripped: { 'gen:2-1': 1.05 } };
    const sentences = differenceSentences(
      [tripped, { ...tripped, engine: 'pandapower' }],
      'andes',
    ).filter((sentence) => sentence.includes('gen:2-1'));
    expect(sentences).toEqual([
      'gen:2-1 trips at 1.05 s, and what it does is compared until then: off the network, each engine gives something else for it.',
    ]);
    // Nothing to explain where the series agree.
    const same = comparison({
      series: [series('bus:1', 0.001, 0.0001, true)] as unknown as DocumentComparison['series'],
    });
    expect(differenceSentences([same], 'andes')).toEqual([
      'VeraGrid agrees with ANDES within the tolerances.',
    ]);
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

  it('orders series of different units by how far each moves, and says when one hardly does', () => {
    const row = (quantity: string, key: string, unit: string, rms: number, swing: number) => ({
      quantity,
      key,
      unit,
      max_diff: rms * 2,
      max_diff_t: 2,
      rms_diff: rms,
      swing_ref: swing,
      points: 100,
      within_tolerance: false,
      tolerance: 0.001,
    });
    // The angle is further apart as a number, the speed for how far it moves.
    const rows = [
      row('angle', 'bus:1', 'rad', 0.02, 2),
      row('rotor_speed', 'gen:1-1', 'pu', 0.004, 0.01),
    ];
    const told = comparison({ series: rows as unknown as DocumentComparison['series'] });
    expect(differenceSentences([told], 'andes')[0]).toContain(
      'to within 40 % RMS of how far a quantity moves. The furthest apart is the rotor speed of gen:1-1',
    );
    const still = comparison({
      series: [row('angle', 'bus:1', 'rad', 0.02, 0)] as unknown as DocumentComparison['series'],
    });
    expect(differenceSentences([still], 'andes')[0]).toContain('which hardly moves in ANDES');
    // A run that got away follows nothing, whatever part of the movement that is.
    const away = comparison({
      series: [
        row('rotor_speed', 'gen:2-1', 'pu', 0.6, 0.06),
      ] as unknown as DocumentComparison['series'],
    });
    expect(differenceSentences([away], 'andes')[0]).toMatch(
      /does not follow ANDES\. The furthest apart is the rotor speed of gen:2-1, which moves over 0\.06 pu in ANDES/,
    );
  });
});
