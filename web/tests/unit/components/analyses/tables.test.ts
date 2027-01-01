import { describe, expect, it } from 'vitest';
import type { AnalysisDocument } from '@/api/analysisTypes';
import {
  buildTdsPlot,
  cellText,
  matrixWindow,
  readMatrix,
  resultLines,
  resultTables,
} from '@/components/analyses/tables';

describe('analysis table helpers', () => {
  it('keeps null cells empty and never turns them into zero', () => {
    expect(cellText(null)).toBe('');
    expect(cellText(0)).toBe('0');
  });

  it('says of an optimal power flow which units and branches stand at a limit', () => {
    const tables = resultTables('opf', {
      tensa_results: 1,
      engine: { name: 'pandapower', versions: {} },
      status: 'completed',
      tables: {
        opf: {
          status: 'solved',
          network_model: 'dc',
          generators: [
            { key: 'gen:1-1', p_mw: 80, at_limit: 'Highest output' },
            { key: 'gen:2-1', p_mw: 30, at_limit: null },
          ],
          buses: [],
          branches: [{ key: 'branch:1-2-1', p_from_mw: 100, at_limit: 'At its rating' }],
        },
      },
    } as AnalysisDocument);
    const said = (id: string) => {
      const table = tables?.find((entry) => entry.id === id);
      expect(table?.columns.map((column) => column.label)).toContain('At a limit');
      return table?.rows.map((row) => row['at_limit']);
    };
    expect(said('generators')).toEqual(['Highest output', 'No']);
    expect(said('branches')).toEqual(['At its rating']);
  });

  it('windows a matrix by row and column key', () => {
    const matrix = readMatrix({
      kind: 'ptdf',
      row_keys: ['branch:1-2-1', 'branch:2-3-1'],
      column_keys: ['bus:1', 'bus:2'],
      data: [
        [0.5, null],
        [-0.25, 0.25],
      ],
    });
    expect(matrix).not.toBeNull();
    const window = matrixWindow(matrix!, 0, 1);
    expect(window.columns).toEqual(['bus:2']);
    expect(window.rows[0]).toEqual({ id: 'branch:1-2-1', row: 'branch:1-2-1', 'bus:2': null });
  });

  it('puts the modes to look at first and says whether one grows', () => {
    const mode = (re: number, im: number) => ({
      re,
      im,
      frequency_hz: im / (2 * Math.PI),
      damping_ratio: re === 0 && im === 0 ? 1 : -re / Math.hypot(re, im),
    });
    const of = (...eigenvalues: ReturnType<typeof mode>[]) =>
      ({ tables: { eig: { eigenvalues } } }) as unknown as AnalysisDocument;
    const stable = of(mode(-10, 0), mode(-1, 2 * Math.PI), mode(0, 0), mode(-0.1, 6));
    expect(resultTables('eig', stable)?.[0]?.rows.map((row) => row.key)).toEqual([
      '3',
      '1',
      '2',
      '0',
    ]);
    expect(resultLines(stable)).toEqual([
      'None of the 4 modes has a positive real part.',
      'Least damped oscillation: 0.955 Hz with a damping of 1.7 %.',
    ]);
    expect(resultLines(of(mode(-10, 0), mode(0.2, 0)))).toEqual([
      '1 of the 2 modes has a positive real part: the system is unstable at this operating point.',
    ]);
  });

  it('plots angles in degrees and preserves a null as a gap', () => {
    const document: AnalysisDocument = {
      tensa_results: 1,
      engine: { name: 'andes', versions: {} },
      status: 'completed',
      series: [
        { quantity: 'rotor_angle', of: 'gen:1-1', unit: 'rad', t: [0, 1], y: [Math.PI, null] },
      ],
      tables: {},
    };
    const plot = buildTdsPlot(document, 'rotor_angle', ['gen:1-1']);
    expect([...(plot.data[1] as Float64Array)]).toEqual([180, NaN]);
    expect(plot.unit).toBe('degrees');
  });
});
