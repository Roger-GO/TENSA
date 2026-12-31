/**
 * The curves of a study as a plot draws them, for one engine or several at once.
 *
 * The plot takes one ascending axis for all of its lines. The curves of two engines
 * have points of their own, and the axis of a nose curve turns back at the nose, so
 * a line is cut where its axis turns and each piece is drawn as a series, all of
 * them on the axis of every point there is. A place a piece has no point at is
 * `undefined`, which the plot draws across; a value the engine did not give is null,
 * which it leaves open.
 */
import type { StudyAnswer, StudyCurves } from '@/api/analysisTypes';
import { recordsToCsv } from '@/components/export/exportToCsv';
import type { KeyedElement } from '@/lib/elementKeys';
import { engineLabel } from '@/lib/engines';
import { namesIn } from '@/lib/keyNames';
import { columnLabel } from './study';

export interface EngineAnswer {
  engine: string;
  answer: StudyAnswer;
}

export interface StudyPiece {
  engine: string;
  line: string;
  /** Whether it is the first piece of its line, which the legend names. */
  first: boolean;
}

export interface StudyPlotData {
  x: number[];
  values: (number | null | undefined)[][];
  pieces: StudyPiece[];
}

/** The names of the lines of one set of curves, over every engine. */
export function lineNames(answers: readonly EngineAnswer[], curves: string): string[] {
  return [
    ...new Set(answers.flatMap(({ answer }) => Object.keys(answer.curves[curves]?.lines ?? {}))),
  ];
}

type Point = [number, number | null];

/** The pieces of a line whose axis only goes one way, each with its axis ascending. */
export function monotonePieces(
  x: readonly (number | null)[],
  line: readonly (number | null)[],
): Point[][] {
  const pieces: Point[][] = [];
  let piece: Point[] = [];
  let direction = 0;
  const close = () => {
    if (piece.length > 0) pieces.push(direction < 0 ? piece.reverse() : piece);
    piece = [];
    direction = 0;
  };
  for (const [index, place] of x.entries()) {
    if (place === null || !Number.isFinite(place)) {
      close();
      continue;
    }
    const value = line[index] ?? null;
    const last = piece.at(-1);
    if (last !== undefined) {
      const step = Math.sign(place - last[0]);
      if (step === 0) close();
      else if (direction !== 0 && step !== direction) {
        close();
        // The turning point belongs to both pieces, so the line does not open there.
        piece.push([...last]);
        direction = step;
      } else direction = step;
    }
    piece.push([place, value]);
  }
  close();
  return pieces;
}

export function studyPlotData(
  answers: readonly EngineAnswer[],
  curves: string,
  picked: readonly string[],
): StudyPlotData {
  const found: { piece: StudyPiece; points: Point[] }[] = [];
  for (const { engine, answer } of answers) {
    const set = answer.curves[curves];
    if (set === undefined) continue;
    for (const line of picked) {
      const values = set.lines[line];
      if (values === undefined) continue;
      for (const [index, points] of monotonePieces(set.x, values).entries()) {
        found.push({ piece: { engine, line, first: index === 0 }, points });
      }
    }
  }
  const x = [...new Set(found.flatMap(({ points }) => points.map(([place]) => place)))].sort(
    (a, b) => a - b,
  );
  const at = new Map(x.map((place, index) => [place, index]));
  const values = found.map(({ points }) => {
    const row = new Array<number | null | undefined>(x.length).fill(undefined);
    for (const [place, value] of points) row[at.get(place) as number] = value;
    return row;
  });
  return { x, values, pieces: found.map(({ piece }) => piece) };
}

/** Every line of the curves, drawn or not, on the points each engine gave it at. */
export function curvesCsv(
  curves: StudyCurves,
  answers: readonly EngineAnswer[],
  elements: ReadonlyMap<string, KeyedElement>,
): Blob {
  const several = answers.length > 1;
  const named = lineNames(answers, curves.name).some((line) => namesIn(line, elements) !== '');
  const rows = answers.flatMap(({ engine, answer }) => {
    const held = answer.curves[curves.name];
    if (held === undefined) return [];
    return Object.entries(held.lines).flatMap(([line, values]) =>
      held.x.map((x, index) => [
        ...(several ? [engineLabel(engine)] : []),
        ...(named ? [namesIn(line, elements)] : []),
        line,
        x,
        values[index] ?? null,
      ]),
    );
  });
  return recordsToCsv({
    columns: [
      ...(several ? ['Engine'] : []),
      ...(named ? ['Name'] : []),
      'Line',
      columnLabel({ label: curves.x, unit: curves.x_unit }),
      columnLabel(curves),
    ],
    rows,
  });
}
