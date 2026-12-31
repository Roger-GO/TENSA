import { describe, expect, it } from 'vitest';
import type { TopologyEntry, TopologySummary } from '@/api/types';
import {
  NEW_BUS_COLUMN,
  NEW_BUS_ROW,
  placesForNewBuses as placed,
  type DrawnForPlacing,
} from '@/components/sld/busPlace';

const entry = (idx: string, kind: string, params: TopologyEntry['params']): TopologyEntry => ({
  idx,
  name: idx,
  kind,
  params,
});

function system(buses: string[], lines: [string, string][] = []): TopologySummary {
  return {
    state: 'pre-setup',
    buses: buses.map((idx) => entry(idx, 'Bus', {})),
    lines: lines.map(([a, b]) => entry(`${a}-${b}`, 'Line', { bus1: a, bus2: b })),
    transformers: [],
    generators: [],
    loads: [],
    shunts: [],
    controllers: [],
  };
}

const placesForNewBuses = (...asked: Parameters<typeof placed>) => placed(...asked).at;

const bare = (bars: Record<string, [number, number]>): DrawnForPlacing => ({
  bars: new Map(Object.entries(bars).map(([idx, [x, y]]) => [idx, { x, y }])),
  boxes: Object.values(bars).map(([x, y]) => ({
    left: x - 46,
    right: x + 46,
    top: y - 3,
    bottom: y + 3,
  })),
  lines: [],
  view: null,
});

describe('placesForNewBuses', () => {
  it('puts a bus with no line yet under the one that was added before it', () => {
    const at = placesForNewBuses(['3'], system(['1', '2', '3']), bare({ 1: [0, 0], 2: [500, 0] }));
    expect(at.get('3')).toEqual({ x: 500, y: NEW_BUS_ROW });
  });

  it('puts a bus with a line under the bus it is connected to', () => {
    const at = placesForNewBuses(
      ['3'],
      system(['1', '2', '3'], [['1', '3']]),
      bare({ 1: [0, 0], 2: [500, 0] }),
    );
    expect(at.get('3')).toEqual({ x: 0, y: NEW_BUS_ROW });
  });

  it('keeps off the symbols and the lines that are drawn', () => {
    const drawn = bare({ 1: [0, 0] });
    const load = { left: -30, right: 30, top: 60, bottom: 100 };
    expect(
      placesForNewBuses(['2'], system(['1', '2']), { ...drawn, boxes: [...drawn.boxes, load] }).get(
        '2',
      ),
    ).toEqual({ x: NEW_BUS_COLUMN, y: 0 });
    const line: [number, number][] = [
      [0, 3],
      [0, 400],
    ];
    expect(
      placesForNewBuses(['2'], system(['1', '2']), { ...drawn, lines: [line] }).get('2'),
    ).toEqual({ x: NEW_BUS_COLUMN, y: 0 });
  });

  it('stays in view while there is room in it, and goes out of it when there is none', () => {
    const drawn = bare({ 1: [0, 0] });
    const wide = { left: -100, right: 600, top: -60, bottom: 60 };
    expect(placesForNewBuses(['2'], system(['1', '2']), { ...drawn, view: wide }).get('2')).toEqual(
      { x: NEW_BUS_COLUMN, y: 0 },
    );
    const tight = { left: -60, right: 60, top: -60, bottom: 60 };
    expect(
      placesForNewBuses(['2'], system(['1', '2']), { ...drawn, view: tight }).get('2'),
    ).toEqual({ x: 0, y: NEW_BUS_ROW });
  });

  it('takes what floats over the diagram for ground that is not in view', () => {
    const drawn = bare({ 1: [0, 0] });
    const view = { left: -100, right: 600, top: -60, bottom: 400 };
    const minimap = { left: -80, right: 120, top: 100, bottom: 400 };
    const asked = [['2'], system(['1', '2'])] as const;
    expect(placed(...asked, { ...drawn, view })).toMatchObject({ outOfView: false });
    expect(placesForNewBuses(...asked, { ...drawn, view }).get('2')).toEqual({
      x: 0,
      y: NEW_BUS_ROW,
    });
    expect(placesForNewBuses(...asked, { ...drawn, view, over: [minimap] }).get('2')).toEqual({
      x: NEW_BUS_COLUMN,
      y: 0,
    });
    expect(placed(...asked, { ...drawn, view, over: [view] }).outOfView).toBe(true);
  });

  it('gives several at once a place each, one that hangs on another after it', () => {
    const at = placesForNewBuses(
      ['3', '2'],
      system(
        ['1', '2', '3'],
        [
          ['1', '2'],
          ['2', '3'],
        ],
      ),
      bare({ 1: [0, 0] }),
    );
    expect(at.get('2')).toEqual({ x: 0, y: NEW_BUS_ROW });
    expect(at.get('3')).toEqual({ x: 0, y: 2 * NEW_BUS_ROW });
  });
});
