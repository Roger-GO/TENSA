/**
 * The diagram holds still while a system is edited: an element that is added or deleted
 * moves nothing that has a place, and a new bus gets free ground. ELK is replaced by one that
 * puts the buses somewhere else for every number of them, as the real one does.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';

interface DrawnNode {
  id: string;
  type?: string;
  position: { x: number; y: number };
}
interface DrawnEdge {
  id: string;
}
type Change = { id: string; type: 'position'; position: { x: number; y: number } };

const drawn: { nodes: DrawnNode[]; edges: DrawnEdge[] } = { nodes: [], edges: [] };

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
