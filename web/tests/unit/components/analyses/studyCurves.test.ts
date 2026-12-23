import { describe, expect, it } from 'vitest';
import { lineNames, monotonePieces, studyPlotData } from '@/components/analyses/studyCurves';
import { answerOf } from '../../helpers/analyses';

const nose = answerOf('cpf', {
  curves: { voltage: { x: [0, 1, 2, 1], lines: { 'bus:1': [1, 0.9, 0.7, 0.4] } } },
});
const other = answerOf('cpf', {
  curves: { voltage: { x: [0, 1.5], lines: { 'bus:1': [1, 0.8], 'bus:2': [1, null] } } },
});

describe('monotonePieces', () => {
  it('cuts a line where its axis turns back and joins the two there', () => {
    expect(monotonePieces([0, 1, 2, 1], [1, 0.9, 0.7, 0.4])).toEqual([
      [
        [0, 1],
        [1, 0.9],
        [2, 0.7],
      ],
      [
        [1, 0.4],
        [2, 0.7],
      ],
    ]);
  });

  it('starts afresh after a missing place and at a step in place', () => {
    expect(monotonePieces([0, null, 1, 1], [1, 2, 3, 4])).toEqual([[[0, 1]], [[1, 3]], [[1, 4]]]);
  });

  it('is nothing for no points', () => {
    expect(monotonePieces([], [])).toEqual([]);
  });
});

describe('studyPlotData', () => {
  const answers = [
    { engine: 'andes', answer: nose },
    { engine: 'veragrid', answer: other },
  ];

  it('names every line there is', () => {
    expect(lineNames(answers, 'voltage')).toEqual(['bus:1', 'bus:2']);
    expect(lineNames(answers, 'nothing')).toEqual([]);
  });

  it('puts the lines of both engines on one axis', () => {
    const plot = studyPlotData(answers, 'voltage', ['bus:1', 'bus:2']);
    expect(plot.x).toEqual([0, 1, 1.5, 2]);
    expect(plot.pieces.map(({ engine, line, first }) => [engine, line, first])).toEqual([
      ['andes', 'bus:1', true],
      ['andes', 'bus:1', false],
      ['veragrid', 'bus:1', true],
      ['veragrid', 'bus:2', true],
    ]);
    // Undefined where the other engine has the point, null where none was given.
    expect(plot.values).toEqual([
      [1, 0.9, undefined, 0.7],
      [undefined, 0.4, undefined, 0.7],
      [1, undefined, 0.8, undefined],
      [1, undefined, null, undefined],
    ]);
  });
});
