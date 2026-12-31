/**
 * Where a bus that was just added to the system comes to stand on a diagram that is drawn.
 *
 * What is on the diagram has its place, and only Tidy and a re-layout move it, so a new bus is
 * given free ground: room for its bar, its name and a row of devices over and under it, on no
 * symbol and on no line. It is looked for from the bus it is connected to, or with no line to
 * it yet from the bus that was added before it: under that one first, as the rows of the
 * automatic layout run, then beside it, and in the part of the diagram that is in view as long
 * as there is room in it.
 *
 * Pure: `SldCanvas` calls it with the diagram as it was last drawn.
 */
import type { TopologySummary } from '@/api/types';
import { BAR_LENGTH, type Rect } from './connections';
import { DEVICE_ROW_OFFSET, entryTerminals } from './graph';
import { GRID_STEP } from './tidy';

interface Point {
  x: number;
  y: number;
}

/** Half the room a new bus is given: its bar with a device past each tip, and a row of devices. */
const HALF_WIDTH = BAR_LENGTH / 2 + 2 * GRID_STEP;
const HALF_HEIGHT = DEVICE_ROW_OFFSET + GRID_STEP;

/** How far apart the places are that are looked at: the room of one bus beside the next. */
export const NEW_BUS_COLUMN = 2 * HALF_WIDTH + 2 * GRID_STEP;
export const NEW_BUS_ROW = Math.ceil((2 * HALF_HEIGHT) / GRID_STEP) * GRID_STEP;

/** How many places are looked at each way. A diagram as wide as that is out of view anyway. */
const REACH = 12;

export interface DrawnForPlacing {
  /** The middle of the bar of each bus that has a place, by idx. */
  bars: ReadonlyMap<string, Point>;
  /** The box of everything that is drawn: bars, devices, controllers, drafts, labels. */
  boxes: readonly Rect[];
  /** The points of every line and connector. */
  lines: readonly (readonly [number, number][])[];
  /** The part of the diagram that is in view, or `null` where it is not known. */
  view: Rect | null;
  /** What floats over the diagram and hides a part of it: the minimap, the zoom controls. */
  over?: readonly Rect[];
}

export interface BusPlaces {
  /** The middle of the bar of each bus that found a place. */
  at: Map<string, Point>;
  /** Whether one of them is out of view, there being no room in it. */
  outOfView: boolean;
}

const reaches = (a: Rect, b: Rect): boolean =>
  a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;

const roomAt = ({ x, y }: Point): Rect => ({
  left: x - HALF_WIDTH,
  right: x + HALF_WIDTH,
  top: y - HALF_HEIGHT,
  bottom: y + HALF_HEIGHT,
});

/** The boxes of the runs of a line; a slanted one takes the box it crosses. */
function runsOf(points: readonly (readonly [number, number])[]): Rect[] {
  const boxes: Rect[] = [];
  for (let i = 1; i < points.length; i += 1) {
    const [ax, ay] = points[i - 1]!;
    const [bx, by] = points[i]!;
    boxes.push({
      left: Math.min(ax, bx) - 1,
      right: Math.max(ax, bx) + 1,
      top: Math.min(ay, by) - 1,
      bottom: Math.max(ay, by) + 1,
    });
  }
  return boxes;
}

/** The places that are looked at, as steps from the first one, the ones to prefer first. */
const STEPS: readonly Point[] = (() => {
  const steps: (Point & { cost: number })[] = [];
  for (let column = -REACH; column <= REACH; column += 1) {
    for (let row = -REACH; row <= REACH; row += 1) {
      if (column === 0 && row === 0) continue;
      const [x, y] = [column * NEW_BUS_COLUMN, row * NEW_BUS_ROW];
      // Under and to the right before over and to the left, as a page is read.
      const cost = Math.abs(x) * (x < 0 ? 1.5 : 1) + Math.abs(y) * (y < 0 ? 1.5 : 1);
      steps.push({ x, y, cost });
    }
  }
  return steps.sort((a, b) => a.cost - b.cost).map(({ x, y }) => ({ x, y }));
})();

/**
 * Where each of the buses `added` of `topology` goes on the diagram `drawn`. One that finds no
 * free place within reach is not in the answer.
 */
export function placesForNewBuses(
  added: readonly string[],
  topology: TopologySummary,
  drawn: DrawnForPlacing,
): BusPlaces {
  let outOfView = false;
  const places = new Map<string, Point>();
  const bars = new Map(drawn.bars);
  const taken = [...drawn.boxes, ...drawn.lines.flatMap(runsOf)];
  const next = new Map<string, string[]>();
  for (const entry of [...topology.lines, ...topology.transformers]) {
    const ends = entryTerminals(entry);
    if (ends === null) continue;
    next.set(ends.from, [...(next.get(ends.from) ?? []), ends.to]);
    next.set(ends.to, [...(next.get(ends.to) ?? []), ends.from]);
  }
  const order = topology.buses.map((bus) => String(bus.idx));
  const inView = ({ x, y }: Point): boolean => {
    if (drawn.view === null) return true;
    // The bar and the name under it.
    const seen = {
      left: x - BAR_LENGTH / 2,
      right: x + BAR_LENGTH / 2,
      top: y - GRID_STEP,
      bottom: y + 2 * GRID_STEP,
    };
    return (
      seen.left >= drawn.view.left &&
      seen.right <= drawn.view.right &&
      seen.top >= drawn.view.top &&
      seen.bottom <= drawn.view.bottom &&
      !(drawn.over ?? []).some((box) => reaches(seen, box))
    );
  };
  // A bus that hangs on another new one is placed after it, whichever was named first.
  const waiting = [...added];
  while (waiting.length > 0) {
    const joined = waiting.findIndex((bus) => (next.get(bus) ?? []).some((to) => bars.has(to)));
    const [bus] = waiting.splice(Math.max(joined, 0), 1) as [string];
    const from =
      (next.get(bus) ?? []).find((to) => bars.has(to)) ??
      order.slice(0, order.indexOf(bus)).findLast((before) => bars.has(before)) ??
      order.findLast((other) => bars.has(other));
    const start = from === undefined ? undefined : bars.get(from);
    if (start === undefined) continue;
    const free = STEPS.map((step) => ({ x: start.x + step.x, y: start.y + step.y })).filter(
      (at) => {
        const room = roomAt(at);
        return !taken.some((box) => reaches(room, box));
      },
    );
    const seen = free.find(inView);
    const place = seen ?? free[0];
    if (place === undefined) continue;
    if (seen === undefined) outOfView = true;
    places.set(bus, place);
    bars.set(bus, place);
    taken.push(roomAt(place));
  }
  return { at: places, outOfView };
}
