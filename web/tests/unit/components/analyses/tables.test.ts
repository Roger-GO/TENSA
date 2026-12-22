import { describe, expect, it } from 'vitest';
import type { AnalysisDocument } from '@/api/analysisTypes';
import { buildTdsPlot, cellText, matrixWindow, readMatrix } from '@/components/analyses/tables';

describe('analysis table helpers', () => {
  it('keeps null cells empty and never turns them into zero', () => {
    expect(cellText(null)).toBe('');
    expect(cellText(0)).toBe('0');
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
