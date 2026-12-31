/**
 * What stands on what once a symbol has changed size.
 *
 * The symbol of a generating unit is as wide as the models it names
 * (`unitBoxSize`), and its control chain can be drawn out beside it. A unit
 * that gains an exciter or has its chain drawn out therefore takes room that
 * was free when it was placed, and the diagram holds still while a system is
 * edited, so nothing else makes that room. `grownPlaces` does:
 *
 * - a symbol grows about its middle, so the machine it stands for and the tap
 *   of its connector stay where they are;
 * - where it then has something else drawn on it, it goes to the nearest place
 *   that is clear, by the rules a dropped device is held to (`clearDrop`) and
 *   by the picture;
 * - a symbol the user put where it stands stays there where the others can
 *   give way: the devices it now reaches into, when no hand put them where
 *   they are, go to the nearest clear place instead.
 *
 * Pure: the canvas says what grew, and keeps the places.
 */
import type { ConnectionEdge, ConnectionLayout, NodeSize } from './connections';
import { DRAFT_NODE_TYPE } from './drafts';
import { clearDrop } from './dropPlace';
import type { UnitNodeData } from './graph';
import { unitChipLabel } from '@/lib/generatingUnits';
import { markerId, type LabelNode } from './labels';
import type { Overlap } from './overlapCheck';
import { overlapsOf, type PictureOptions } from './picture';

type At = { x: number; y: number };

/** How a symbol is drawn, as far as it says how much room that takes. */
export interface SymbolRoom {
  width: number;
  height: number;
  /** What the symbol names, and whether its chain is drawn out. */
  drawn: string;
}

/** The room of the symbol of every device of `nodes`, by node id. */
export function symbolRooms(nodes: readonly LabelNode[]): Map<string, SymbolRoom> {
  const rooms = new Map<string, SymbolRoom>();
  for (const node of nodes) {
    if (node.type !== 'generator') continue;
    const unit = (node.data as { unit?: UnitNodeData } | undefined)?.unit;
    rooms.set(node.id, {
      width: node.initialWidth ?? 0,
      height: node.initialHeight ?? 0,
      drawn: [...(unit?.members.map(unitChipLabel) ?? []), unit?.expanded === true].join(' '),
    });
  }
  return rooms;
}

/** The symbols of `now` that were in `before` and are drawn otherwise. */
export function resized(
  before: ReadonlyMap<string, SymbolRoom>,
  now: ReadonlyMap<string, SymbolRoom>,
): string[] {
  return [...now]
    .filter(([id, room]) => {
      const was = before.get(id);
      return was !== undefined && (was.drawn !== room.drawn || was.width !== room.width);
    })
    .map(([id]) => id);
}

/** Whether the same symbols take the same room in both. */
export function sameRooms(
  before: ReadonlyMap<string, SymbolRoom>,
  now: ReadonlyMap<string, SymbolRoom>,
): boolean {
  return (
    before.size === now.size &&
    [...now.keys()].every((id) => before.has(id)) &&
    resized(before, now).length === 0
  );
}

export interface GrowthOptions {
  /** The room each symbol took before. */
  before: ReadonlyMap<string, SymbolRoom>;
  /** The symbols that stand where a hand put them. */
  byHand: ReadonlySet<string>;
  picture: PictureOptions;
  connections: ConnectionLayout;
  /** The grid the nodes snap to, while they do. */
  step?: number;
  /** How many places the picture is asked about for each symbol that has to move. */
  pictures?: number;
}

/** The devices and bars a part of the picture belongs to, by the ids `drawnDiagram` gives. */
const partsOf = (id: string): string[] => [id, `stub-${id}`, `chain:${id}`, markerId(id)];

/**
 * Where the symbols of `nodes` have to stand now that those of `grown` are
 * drawn otherwise: the ones that move, each with its place.
 */
export function grownPlaces(
  nodes: readonly LabelNode[],
  edges: readonly ConnectionEdge[],
  grown: readonly string[],
  { before, byHand, picture, connections, step, pictures }: GrowthOptions,
): Map<string, At> {
  const rooms = symbolRooms(nodes);
  // A symbol is measured again a moment after it is drawn: until then its size
  // is the one it is drawn by.
  const sizes = new Map<string, NodeSize>(picture.sizes);
  for (const id of grown) {
    const room = rooms.get(id);
    if (room !== undefined) sizes.set(id, { width: room.width, height: room.height });
  }
  const options: PictureOptions = { ...picture, sizes };
  let standing: readonly LabelNode[] = nodes.map((node) => {
    const [was, room] = [before.get(node.id), rooms.get(node.id)];
    if (!grown.includes(node.id) || was === undefined || room === undefined) return node;
    const { x, y } = node.position;
    return { ...node, position: { x: x + (was.width - room.width) / 2, y } };
  });
  const drafts = new Set(
    nodes.filter((n) => n.type === DRAFT_NODE_TYPE).flatMap((n) => partsOf(n.id)),
  );
  // A draft that something came to stand on gives way by itself (`settledPlaces`).
  const over = (there: readonly LabelNode[]): Overlap[] =>
    overlapsOf(there, edges, options).filter(({ a, b }) => !drafts.has(a) && !drafts.has(b));
  const has = (overlap: Overlap, id: string): boolean => {
    const parts = partsOf(id);
    return parts.includes(overlap.a) || parts.includes(overlap.b);
  };
  const named = ({ kind, a, b }: Overlap): string => `${kind}|${a}|${b}`;

  /** `there` with the symbol `id` at the nearest place that is clear, or `null` with none. */
  const cleared = (there: readonly LabelNode[], id: string): readonly LabelNode[] | null => {
    const known = new Set(over(there).map(named));
    const clear = (at: readonly LabelNode[]) =>
      over(at).every((overlap) => !has(overlap, id) && known.has(named(overlap)));
    const shift = clearDrop(there, edges, new Set([id]), connections, {
      sizes,
      step,
      atRest: connections,
      pictures,
      clear,
    });
    if (shift === null) return null;
    return there.map((n) =>
      n.id === id
        ? { ...n, position: { x: n.position.x + shift.dx, y: n.position.y + shift.dy } }
        : n,
    );
  };

  for (const id of grown) {
    const on = over(standing).filter((overlap) => has(overlap, id));
    if (on.length === 0) continue;
    if (byHand.has(id)) {
      const others = nodes
        .filter((n) => n.id !== id && n.type !== 'bus' && on.some((o) => has(o, n.id)))
        .map((n) => n.id);
      if (others.length > 0 && others.every((other) => !byHand.has(other))) {
        let there: readonly LabelNode[] | null = standing;
        for (const other of others) there = there === null ? null : cleared(there, other);
        if (there !== null && !over(there).some((overlap) => has(overlap, id))) {
          standing = there;
          continue;
        }
      }
    }
    standing = cleared(standing, id) ?? standing;
  }

  const moves = new Map<string, At>();
  standing.forEach((node, i) => {
    const { x, y } = nodes[i]!.position;
    if (node.position.x !== x || node.position.y !== y) moves.set(node.id, node.position);
  });
  return moves;
}
