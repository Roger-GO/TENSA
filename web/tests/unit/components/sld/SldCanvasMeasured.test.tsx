/**
 * The lines of a diagram are drawn whenever React Flow measures its nodes.
 *
 * The other tests of the canvas put a stand-in in the place of React Flow.
 * This one renders the real one, because what it holds lies between the two:
 * React Flow reads the size of a node and the places of its handles off the
 * page when its ResizeObserver reports the node, and draws an edge only
 * between nodes whose handles it holds. A browser may report the nodes at any
 * moment, also after a render of the canvas is on the page and before the
 * effects of that render have handed its nodes over. Those nodes were made
 * before the size was known, and they must not take away what was read.
 *
 * jsdom lays nothing out, so every box is given one size here, and the test
 * says when the observer reports.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render, waitFor } from '@testing-library/react';
import { useLayoutEffect } from 'react';

vi.mock('@/components/sld/elkClient', () => ({
  elkLayout: vi.fn(async () => ({ children: [] })),
}));

import { SldCanvas } from '@/components/sld/SldCanvas';
import { __clearAllPendingForTests, buildSidecarLayout } from '@/components/sld/sidecar';
import { useCaseStore } from '@/store/case';
import { useSessionStore } from '@/store/session';
import { useSldStore } from '@/store/sld';
import { parseSessionId, parseWorkspacePath } from '@/api/types';
import type { SidecarLayout, TopologyEntry, TopologySummary } from '@/api/types';

let sidecar: SidecarLayout | null = null;

vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return {
    ...actual,
    useGetSidecar: () => ({ data: sidecar, isLoading: false, isError: false, error: null }),
    usePutSidecar: () => ({ mutate: vi.fn() }),
    useCurrentTopology: () => TOPOLOGY,
    useTopologySchema: () => ({ data: undefined }),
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

function entry(idx: string | number, kind: string, params: TopologyEntry['params']): TopologyEntry {
  return { idx, name: String(idx), kind, params };
}

/** Two buses with a line between them, and a load on the second: two edges. */
const TOPOLOGY: TopologySummary = {
  state: 'pre-setup',
  buses: [entry(1, 'Bus', {}), entry(2, 'Bus', {})],
  lines: [entry('L', 'Line', { bus1: 1, bus2: 2 })],
  transformers: [],
  generators: [],
  loads: [entry('PQ', 'PQ', { bus: 2 })],
  shunts: [],
  controllers: [],
};

/** An observer that reports what it observes when the test says so. */
class HeldObserver {
  static all = new Set<HeldObserver>();
  readonly targets = new Set<Element>();
  constructor(readonly callback: ResizeObserverCallback) {
    HeldObserver.all.add(this);
  }
  observe(target: Element): void {
    this.targets.add(target);
  }
  unobserve(target: Element): void {
    this.targets.delete(target);
  }
  disconnect(): void {
    this.targets.clear();
  }
}

const isNode = (el: Element): boolean => el.classList.contains('react-flow__node');

/** Report every node of the diagram that is observed, once: its size does not change after. */
function reportNodes(): number {
  let reported = 0;
  for (const observer of HeldObserver.all) {
    const entries = [...observer.targets]
      .filter(isNode)
      .map((target) => ({ target }) as unknown as ResizeObserverEntry);
    if (entries.length === 0) continue;
    observer.callback(entries, observer as unknown as ResizeObserver);
    reported += entries.length;
  }
  return reported;
}

/** What to run once a render that `selectedNodeId` caused is on the page, before its effects. */
let betweenRenderAndEffects: (() => void) | null = null;

function Page() {
  const selected = useSldStore((s) => s.selectedNodeId);
  useLayoutEffect(() => {
    betweenRenderAndEffects?.();
  }, [selected]);
  return <SldCanvas />;
}

const drawnNodes = () => document.querySelectorAll('.react-flow__node').length;
const drawnEdges = () =>
  [...document.querySelectorAll<HTMLElement>('.react-flow__edge')].map((el) => el.dataset.id);

beforeEach(() => {
  HeldObserver.all.clear();
  betweenRenderAndEffects = null;
  vi.stubGlobal('ResizeObserver', HeldObserver);
  vi.stubGlobal(
    'DOMMatrixReadOnly',
    class {
      readonly m22 = 1;
    },
  );
  vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(96);
  vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(40);
  sidecar = buildSidecarLayout(
    { '1': { x: 0, y: 0 }, '2': { x: 0, y: 200 } },
    { nonBusCoords: { load: { PQ: { x: 150, y: 120, bus: '2' } } } },
  );
  useSessionStore.setState({ sessionId: parseSessionId('sess-measured') });
  useSldStore.getState().clearSelectedNodeId();
  useCaseStore.getState().clearCase();
  useCaseStore
    .getState()
    .setCase({ primaryPath: parseWorkspacePath('measured.xlsx'), addfiles: [] });
});

afterEach(() => {
  cleanup();
  __clearAllPendingForTests();
  useCaseStore.getState().clearCase();
  useSldStore.getState().clearSelectedNodeId();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('the lines of a diagram once its nodes are measured', () => {
  it('are drawn when the nodes are reported with the canvas at rest', async () => {
    render(<Page />);
    await waitFor(() => expect(drawnNodes()).toBe(3));
    expect(drawnEdges()).toEqual([]);
    act(() => {
      expect(reportNodes()).toBe(3);
    });
    expect(drawnEdges().sort()).toEqual(['line-L', 'stub-load-PQ']);
  });

  it('are drawn when the nodes are reported between a render and its effects', async () => {
    render(<Page />);
    await waitFor(() => expect(drawnNodes()).toBe(3));
    expect(drawnEdges()).toEqual([]);

    // The canvas renders again, for a node that was picked, and the browser
    // reports the sizes when that render is on the page: the nodes it hands
    // over next were made before there was a size.
    let reported = 0;
    betweenRenderAndEffects = () => {
      betweenRenderAndEffects = null;
      reported = reportNodes();
    };
    act(() => useSldStore.getState().setSelectedNodeId('2', 'diagram'));
    expect(reported).toBe(3);

    expect(drawnEdges().sort()).toEqual(['line-L', 'stub-load-PQ']);
  });
});
