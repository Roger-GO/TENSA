/**
 * The diagram holds still while a system is edited: an element that is added or deleted
 * moves nothing that has a place, and a new bus gets free ground. ELK is replaced by one that
 * puts the buses somewhere else for every number of them, as the real one does.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import type { Edge, Node } from '@xyflow/react';

interface DrawnNode {
  id: string;
  type?: string;
  position: { x: number; y: number };
}
interface DrawnEdge {
  id: string;
}
type Change = {
  id: string;
  type: 'position';
  position: { x: number; y: number };
  dragging?: boolean;
};

const drawn: { nodes: DrawnNode[]; edges: DrawnEdge[] } = { nodes: [], edges: [] };
let moveNodes: (changes: Change[]) => void = () => undefined;

vi.mock('@xyflow/react', async () => {
  const { useMeasuredNodes } = await import('../../helpers/measuredNodes');
  return {
    ReactFlow: (props: {
      nodes: DrawnNode[];
      edges: DrawnEdge[];
      onNodesChange: (changes: Change[]) => void;
      children?: ReactNode;
    }) => {
      useMeasuredNodes(props.nodes, props.onNodesChange);
      Object.assign(drawn, { nodes: props.nodes, edges: props.edges });
      moveNodes = props.onNodesChange;
      return props.children ?? null;
    },
    ReactFlowProvider: ({ children }: { children: ReactNode }) => children,
    Handle: () => null,
    Background: () => null,
    Controls: () => null,
    MiniMap: () => null,
    BaseEdge: () => null,
    BackgroundVariant: { Lines: 'lines', Dots: 'dots', Cross: 'cross' },
    Position: { Top: 'top', Bottom: 'bottom', Left: 'left', Right: 'right' },
    SelectionMode: { Partial: 'partial', Full: 'full' },
    useStore: (selector: (s: { transform: [number, number, number] }) => unknown) =>
      selector({ transform: [0, 0, 1] }),
    useReactFlow: () => ({
      setCenter: vi.fn(),
      getZoom: () => 1,
      getNodes: () => [],
      fitView: vi.fn(),
      getNodesBounds: () => ({ x: 0, y: 0, width: 600, height: 400 }),
      screenToFlowPosition: (p: { x: number; y: number }) => p,
      flowToScreenPosition: (p: { x: number; y: number }) => p,
    }),
  };
});

vi.mock('@/components/sld/elkClient', () => ({
  elkLayout: vi.fn(async (graph: { children?: { id: string }[] }) => ({
    children: (graph.children ?? []).map((c, i, all) => ({
      id: c.id,
      x: 320 * ((i + all.length) % 3),
      y: 240 * Math.floor((i + all.length) / 3),
    })),
  })),
}));

import { NEW_BUS_ROW } from '@/components/sld/busPlace';
import { SldCanvas } from '@/components/sld/SldCanvas';
import { useCaseStore } from '@/store/case';
import { useDraftsStore } from '@/store/drafts';
import { hasEditsNotInFile, useEditJournalStore, type JournalOp } from '@/store/editJournal';
import { useLayoutHistoryStore } from '@/store/layoutHistory';
import { __requestSldCommand } from '@/store/sld';
import { parseWorkspacePath } from '@/api/types';
import type { SidecarLayout, TopologyEntry, TopologySummary } from '@/api/types';
import { defaultBarLengths } from '@/components/sld/graph';
import { bothWays } from '../../helpers/diagramStates';
import { TOPOLOGY_SCHEMA } from '../../helpers/topologySchema';

let mockTopology: TopologySummary | null = null;
const mockSidecar: SidecarLayout | null = null;
const mockSchema = TOPOLOGY_SCHEMA;
const putSidecarSpy = vi.fn();

vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return {
    ...actual,
    useGetSidecar: () => ({ data: mockSidecar, isLoading: false, isError: false, error: null }),
    usePutSidecar: () => ({ mutate: putSidecarSpy }),
    useCurrentTopology: () => mockTopology,
    useTopologySchema: () => ({ data: mockSchema }),
    useEditElements: () => ({ mutate: vi.fn(), isPending: false }),
    useConnectivity: () => ({
      data: null,
      isLoading: false,
      isFetching: false,
      isError: false,
      error: null,
      refetch: vi.fn(),
    }),
  };
});

function entry(idx: string, kind: string, params: TopologyEntry['params']): TopologyEntry {
  return { idx, name: idx, kind, params };
}

/** `buses` in a row of lines, with a load on the last but one. */
function chain(buses: number, more: Partial<TopologySummary> = {}): TopologySummary {
  const ids = Array.from({ length: buses }, (_, i) => String(i + 1));
  return {
    state: 'pre-setup',
    buses: ids.map((idx) => entry(idx, 'Bus', { Vn: 20 })),
    lines: ids.slice(1).map((idx, i) => entry(`L${i + 1}`, 'Line', { bus1: ids[i]!, bus2: idx })),
    transformers: [],
    generators: [],
    loads: [entry('PQ_1', 'PQ', { bus: '1' })],
    shunts: [],
    controllers: [],
    ...more,
  };
}

const places = (): Record<string, { x: number; y: number }> =>
  Object.fromEntries(drawn.nodes.map((n) => [n.id, { ...n.position }]));

/** The automatic arrangement of the shape that was handed in is worked out. */
const settle = (): Promise<void> =>
  act(async () => {
    await new Promise((done) => setTimeout(done, 30));
  });

/** What a mutation does: the journal takes the edit, then the new topology arrives. */
async function edit(view: ReturnType<typeof render>, op: JournalOp, next: TopologySummary) {
  act(() => useEditJournalStore.getState().record(op));
  mockTopology = next;
  view.rerender(<SldCanvas />);
  await settle();
}

async function draw(topology: TopologySummary): Promise<ReturnType<typeof render>> {
  mockTopology = topology;
  const view = render(<SldCanvas />);
  await waitFor(() => expect(drawn.nodes.length).toBeGreaterThan(0));
  await settle();
  return view;
}

const ADD_BUS: JournalOp = { op: 'add', model: 'Bus', params: {} };

beforeEach(() => {
  Object.assign(drawn, { nodes: [], edges: [] });
  putSidecarSpy.mockReset();
  useCaseStore.getState().setCase({ primaryPath: parseWorkspacePath('feeder.xlsx'), addfiles: [] });
  useEditJournalStore.getState().reset();
  useLayoutHistoryStore.getState().clear();
});

afterEach(() => {
  cleanup();
  useCaseStore.getState().clearCase();
  useDraftsStore.setState({ byCase: {}, placements: {}, routes: {} });
});

describe('the diagram while a system is edited', () => {
  it('moves nothing for a bus that is added, which gets a place of its own', async () => {
    const view = await draw(chain(3));
    const before = places();
    const more = chain(3);
    await edit(view, ADD_BUS, { ...more, buses: [...more.buses, entry('4', 'Bus', { Vn: 20 })] });
    const after = places();
    expect(after).toMatchObject(before);
    expect(after['4']).toBeDefined();
    // Under the bus that was added before it, a row further down.
    expect(after['4']!.x).toBeCloseTo(after['3']!.x, -1);
    expect(after['4']!.y - after['3']!.y).toBeCloseTo(NEW_BUS_ROW, -1);
    // It is no arrangement of the user's: nothing to undo, and no file written for it.
    expect(useLayoutHistoryStore.getState().past).toHaveLength(0);
    expect(putSidecarSpy).not.toHaveBeenCalled();
    expect(hasEditsNotInFile()).toBe(true);
  });

  it('moves nothing for the line and the devices that come next', async () => {
    const view = await draw(chain(3));
    const base = chain(3);
    const buses = [...base.buses, entry('4', 'Bus', { Vn: 20 })];
    await edit(view, ADD_BUS, { ...base, buses });
    const four = places();
    const lines = [...base.lines, entry('L9', 'Line', { bus1: '1', bus2: '4' })];
    await edit(view, { op: 'add', model: 'Line', params: {} }, { ...base, buses, lines });
    expect(places()).toEqual(four);
    let loads = base.loads ?? [];
    for (const idx of ['PQ_2', 'PQ_3', 'PQ_4']) {
      const stood = places();
      loads = [...loads, entry(idx, 'PQ', { bus: '1' })];
      await edit(view, { op: 'add', model: 'PQ', params: {} }, { ...base, buses, lines, loads });
      expect(places()).toMatchObject(stood);
      expect(places()[`load-${idx}`]).toBeDefined();
    }
  });

  it('moves nothing for one that is deleted, and an Undo brings it back to its place', async () => {
    const view = await draw(chain(4));
    // One the user put somewhere else than the diagram would.
    const load0 = places()['load-PQ_1']!;
    act(() =>
      useCaseStore
        .getState()
        .setDragOverrides({ 'load-PQ_1': { x: load0.x - 120, y: load0.y - 30 } }),
    );
    const before = places();
    expect(before['load-PQ_1']).toEqual({ x: load0.x - 120, y: load0.y - 30 });
    const less = chain(4);
    await edit(
      view,
      { op: 'delete', model: 'Bus', idx: '4', cascade: true },
      { ...less, buses: less.buses.slice(0, 3), lines: less.lines.slice(0, 2), loads: [] },
    );
    const { 4: gone, 'load-PQ_1': load, ...left } = before;
    expect(places()).toEqual(left);
    await edit(view, { op: 'undo' }, chain(4));
    expect(places()).toEqual({ ...left, 4: gone, 'load-PQ_1': load });
  });

  it('arranges a system that no edit led to, and the whole of it for a reset', async () => {
    const view = await draw(chain(3));
    const before = places();
    // Another case under the same name, before the store hears of it.
    mockTopology = chain(5);
    view.rerender(<SldCanvas />);
    await settle();
    expect(places()['5']).toBeDefined();
    expect(places()).not.toMatchObject(before);
    const fresh = places();
    const less = chain(5);
    await edit(view, ADD_BUS, { ...less, buses: [...less.buses, entry('6', 'Bus', {})] });
    expect(places()).toMatchObject(fresh);
    act(() => __requestSldCommand('reset-layout'));
    await waitFor(() => expect(places()).not.toMatchObject(fresh));
  });
});

/** What is drawn over what on the diagram as it stands, without and with values. */
const overlaps = (): string[] =>
  bothWays({
    topology: mockTopology!,
    nodes: drawn.nodes as Node[],
    edges: drawn.edges as Edge[],
    barLengths: defaultBarLengths(mockTopology!),
  });

/** `units` generators on a bus with no line yet, of which each has the first `models[i]` of its dynamic models. */
function plant(models: readonly number[]): TopologySummary {
  const base = chain(3);
  const generators = models.map((_, i) => entry(`Hydro ${i + 1}`, 'PV', { bus: '3' }));
  const controllers: TopologyEntry[] = [];
  models.forEach((held, i) => {
    const machine = `GENROU_${i + 1}`;
    if (held > 0) {
      generators.push(entry(machine, 'GENROU', { bus: '3', gen: `Hydro ${i + 1}` }));
    }
    if (held > 1) controllers.push(entry(`EXST1_${i + 1}`, 'EXST1', { syn: machine }));
    if (held > 2) controllers.push(entry(`TGOV1_${i + 1}`, 'TGOV1', { syn: machine }));
    if (held > 3) controllers.push(entry(`IEEEST_${i + 1}`, 'IEEEST', { avr: `EXST1_${i + 1}` }));
  });
  return { ...base, lines: [], generators, controllers };
}

const ADD_MODEL: JournalOp = { op: 'add', model: 'GENROU', params: {} };
/** `count` plain generators on the bus, added one after the other. */
async function plainUnits(count: number): Promise<ReturnType<typeof render>> {
  const view = await draw(plant([]));
  for (let i = 1; i <= count; i += 1) {
    await edit(view, { op: 'add', model: 'PV', params: {} }, plant(new Array<number>(i).fill(0)));
  }
  return view;
}
const middleOf = (id: string): number => {
  const node = drawn.nodes.find((n) => n.id === id) as Node;
  return node.position.x + node.initialWidth! / 2;
};

describe('a unit that gains models', () => {
  for (const units of [2, 3]) {
    it(`leaves no symbol on another with ${units} units on a bus, model by model`, async () => {
      const models = Array.from({ length: units }, () => 0);
      const view = await plainUnits(units);
      expect(overlaps()).toEqual([]);
      for (let unit = 0; unit < units; unit += 1) {
        for (let held = 1; held <= 4; held += 1) {
          models[unit] = held;
          await edit(view, ADD_MODEL, plant(models));
          expect(overlaps(), `unit ${unit + 1} with ${held} models`).toEqual([]);
        }
      }
      // And with its chain drawn out.
      for (let unit = 1; unit <= units; unit += 1) {
        act(() => useCaseStore.getState().setUnitExpansion({ [`Hydro ${unit}`]: true }));
        await settle();
        expect(overlaps(), `the chain of unit ${unit}`).toEqual([]);
      }
    });
  }

  it('keeps a symbol the user placed where it is, and the one beside it gives way', async () => {
    const view = await plainUnits(2);
    const [one, two] = [middleOf('generator-Hydro 1'), middleOf('generator-Hydro 2')];
    const at = places()['generator-Hydro 1']!;
    // Put there by the arrow keys: a pixel to the side, and back.
    for (const x of [at.x + 1, at.x]) {
      act(() =>
        moveNodes([
          { id: 'generator-Hydro 1', type: 'position', position: { ...at, x }, dragging: false },
        ]),
      );
    }
    expect(middleOf('generator-Hydro 1')).toBe(one);
    for (let held = 1; held <= 3; held += 1) await edit(view, ADD_MODEL, plant([held, 0]));
    expect(middleOf('generator-Hydro 1')).toBeCloseTo(one, 6);
    expect(places()['generator-Hydro 1']!.y).toBe(at.y);
    expect(middleOf('generator-Hydro 2')).not.toBeCloseTo(two, 0);
    expect(overlaps()).toEqual([]);
  });

  it('moves nothing that has room for it', async () => {
    const view = await plainUnits(1);
    const [middle, before] = [middleOf('generator-Hydro 1'), places()];
    await edit(view, ADD_MODEL, plant([3]));
    expect(middleOf('generator-Hydro 1')).toBeCloseTo(middle, 6);
    const { 'generator-Hydro 1': own, ...others } = before;
    expect(places()).toMatchObject(others);
    expect(places()['generator-Hydro 1']!.y).toBe(own!.y);
  });
});
