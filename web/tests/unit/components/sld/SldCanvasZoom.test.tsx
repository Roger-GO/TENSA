/**
 * How the canvas gets a diagram that is too small to read back to a size it
 * can be read at.
 *
 * A diagram is fitted to its pane when it opens, and a tall diagram in a
 * short pane comes out at a fifth of full size. The canvas then says so above
 * the diagram and offers a button that zooms to full size, a pick made away
 * from the diagram (a table row, the search) is shown at full size, and a
 * click on the diagram itself keeps the zoom.
 *
 * The canvas is rendered against a stand-in for React Flow that records the
 * nodes it is asked to draw and hands back the handler a click calls, with a
 * zoom the test sets.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';

interface DrawnNode {
  id: string;
  type?: string;
  position: { x: number; y: number };
  initialWidth?: number;
  initialHeight?: number;
  data: Record<string, unknown>;
}
type Change = {
  id: string;
  type: 'dimensions';
  dimensions: { width: number; height: number };
};

const { view, setCenterSpy, zoomToSpy, fitViewSpy } = vi.hoisted(() => ({
  view: { zoom: 1, bounds: { x: 0, y: 0, width: 200, height: 240 } },
  setCenterSpy: vi.fn(),
  zoomToSpy: vi.fn(),
  fitViewSpy: vi.fn(),
}));

const drawn: {
  nodes: DrawnNode[];
  onNodesChange: ((changes: Change[]) => void) | null;
  onNodeClick: ((event: unknown, node: DrawnNode) => void) | null;
  onMove: ((event: unknown) => void) | null;
} = { nodes: [], onNodesChange: null, onNodeClick: null, onMove: null };

vi.mock('@xyflow/react', () => ({
  ReactFlow: (props: {
    nodes: DrawnNode[];
    onNodesChange: (changes: Change[]) => void;
    onNodeClick: (event: unknown, node: DrawnNode) => void;
    onMove: (event: unknown) => void;
  }) => {
    drawn.onMove = props.onMove;
    drawn.nodes = props.nodes;
    drawn.onNodesChange = props.onNodesChange;
    drawn.onNodeClick = props.onNodeClick;
    return null;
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
    selector({ transform: [0, 0, view.zoom] }),
  useReactFlow: () => ({
    setCenter: setCenterSpy,
    zoomTo: zoomToSpy,
    getZoom: () => view.zoom,
    getNodes: () => [],
    fitView: fitViewSpy,
    // What a fit measures the diagram with.
    getNodesBounds: () => view.bounds,
    screenToFlowPosition: (p: { x: number; y: number }) => p,
  }),
}));

// Every case here opens with a saved layout that places its buses, so ELK
// never runs.
vi.mock('@/components/sld/elkClient', () => ({
  elkLayout: vi.fn(async () => ({ children: [] })),
}));

import { SldCanvas } from '@/components/sld/SldCanvas';
import { __clearAllPendingForTests, buildSidecarLayout } from '@/components/sld/sidecar';
import { FULL_ZOOM, LEGIBLE_ZOOM, middleOfDiagram } from '@/components/sld/zoom';
import { toast } from '@/lib/toast';
import { useCaseStore } from '@/store/case';
import { useLayoutStore } from '@/store/layout';
import { usePflowStore } from '@/store/pflow';
import { useSessionStore } from '@/store/session';
import { __requestSldCommand, useSldStore } from '@/store/sld';
import { parseSessionId, parseWorkspacePath } from '@/api/types';
import type { PflowResult, SidecarLayout, TopologyEntry, TopologySummary } from '@/api/types';

let mockTopology: TopologySummary | null = null;
let mockSidecar: SidecarLayout | null = null;

vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return {
    ...actual,
    useGetSidecar: () => ({ data: mockSidecar, isLoading: false, isError: false, error: null }),
    usePutSidecar: () => ({ mutate: vi.fn() }),
    useCurrentTopology: () => mockTopology,
    // The fields of each model: only a draft on the diagram is checked against them.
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

/** Two buses one above the other, a line between them, a load beside the lower one. */
function pair(): TopologySummary {
  return {
    state: 'pre-setup',
    buses: [entry(1, 'Bus', {}), entry(2, 'Bus', {})],
    lines: [entry('L', 'Line', { bus1: 1, bus2: 2 })],
    transformers: [],
    generators: [],
    loads: [{ idx: 'PQ', name: 'Mill', kind: 'PQ', params: { bus: 2 } }],
    shunts: [],
    controllers: [],
  };
}

/** The canvas looks at what was resized in the frame after. */
const nextFrame = (): Promise<void> =>
  act(() => new Promise<void>((done) => requestAnimationFrame(() => done())));

/** How far the tall diagram of a short pane is zoomed out: a fifth of full size. */
const FITTED_TO_A_SHORT_PANE = 0.19;

const node = (id: string): DrawnNode => {
  const found = drawn.nodes.find((n) => n.id === id);
  if (found === undefined) throw new Error(`no node ${id}`);
  return found;
};

/** Open the case at `zoom`, with the load measured at 40 by 30. */
async function drawAt(zoom: number): Promise<void> {
  view.zoom = zoom;
  useCaseStore.getState().setCase({ primaryPath: parseWorkspacePath('pair.xlsx'), addfiles: [] });
  render(<SldCanvas />);
  await waitFor(() => expect(drawn.nodes.length).toBeGreaterThan(0));
  act(() =>
    drawn.onNodesChange?.([
      { id: 'load-PQ', type: 'dimensions', dimensions: { width: 40, height: 30 } },
    ]),
  );
}

/** The middle of the load's box: it is placed at (150, 120) and measured at 40 by 30. */
const LOAD_MIDDLE = { x: 170, y: 135 };

beforeEach(() => {
  mockTopology = pair();
  mockSidecar = buildSidecarLayout(
    { '1': { x: 0, y: 0 }, '2': { x: 0, y: 200 } },
    { nonBusCoords: { load: { PQ: { x: 150, y: 120, bus: '2' } } } },
  );
  drawn.nodes = [];
  setCenterSpy.mockClear();
  zoomToSpy.mockClear();
  useSessionStore.setState({ sessionId: parseSessionId('sess-zoom') });
  useCaseStore.getState().clearCase();
  useSldStore.getState().clearSelectedNodeId();
});

afterEach(() => {
  cleanup();
  __clearAllPendingForTests();
  useCaseStore.getState().clearCase();
  useSldStore.getState().clearSelectedNodeId();
});

describe('a diagram too small to read', () => {
  it('says so above the diagram, with the zoom and the ways to get closer', async () => {
    await drawAt(FITTED_TO_A_SHORT_PANE);
    const notice = screen.getByTestId('sld-canvas-too-small');
    expect(notice).toHaveTextContent('The diagram is zoomed out to 19%, too small to read.');
    expect(notice).toHaveTextContent('Press Zoom to 100%');
    expect(notice).toHaveTextContent('pick a bus, a device or a line in a table below');
    expect(screen.getByRole('button', { name: 'Zoom to 100%' })).toBeInTheDocument();
    // The line it stands in for is about dragging, which cannot be aimed yet.
    expect(screen.queryByTestId('sld-canvas-hint')).not.toBeInTheDocument();
  });

  it('says nothing of it, and offers no button, once the names can be read', async () => {
    await drawAt(LEGIBLE_ZOOM);
    expect(screen.getByTestId('sld-canvas-hint')).toBeInTheDocument();
    expect(screen.queryByTestId('sld-canvas-too-small')).not.toBeInTheDocument();
    expect(screen.queryByTestId('sld-zoom-readable')).not.toBeInTheDocument();
  });

  it('zooms to full size on the middle of the diagram when nothing is selected', async () => {
    await drawAt(FITTED_TO_A_SHORT_PANE);
    const button = screen.getByRole('button', { name: 'Zoom to 100%' });
    expect(button).toHaveAttribute('title', 'Show the middle of the diagram at full size (100%)');
    fireEvent.click(button);
    // On something that is drawn: the node nearest to the middle, not the
    // ground between the two buses, and not wherever the view happens to be.
    const to = middleOfDiagram(
      drawn.nodes.map((n) => ({
        ...n.position,
        width: n.id === 'load-PQ' ? 40 : (n.initialWidth ?? 0),
        height: n.id === 'load-PQ' ? 30 : (n.initialHeight ?? 0),
      })),
    )!;
    expect(setCenterSpy).toHaveBeenCalledExactlyOnceWith(
      to.x,
      to.y,
      expect.objectContaining({ zoom: FULL_ZOOM, duration: 250 }),
    );
    expect(zoomToSpy).not.toHaveBeenCalled();
  });

  it('names the selected device on the button, and zooms to full size on its middle', async () => {
    await drawAt(FITTED_TO_A_SHORT_PANE);
    act(() => drawn.onNodeClick?.({}, node('load-PQ')));
    setCenterSpy.mockClear();

    const button = screen.getByRole('button', { name: 'Zoom to Mill' });
    expect(screen.getByTestId('sld-canvas-too-small')).toHaveTextContent('Press Zoom to Mill');
    fireEvent.click(button);
    expect(setCenterSpy).toHaveBeenCalledWith(
      LOAD_MIDDLE.x,
      LOAD_MIDDLE.y,
      expect.objectContaining({ zoom: FULL_ZOOM }),
    );
    expect(zoomToSpy).not.toHaveBeenCalled();
  });
});

describe('a bus or device picked away from the diagram', () => {
  it('is shown at full size when the diagram is too small to read', async () => {
    await drawAt(FITTED_TO_A_SHORT_PANE);
    // What a click on a row of the Loads table writes.
    act(() => useSldStore.getState().setSelectedNodeId('load-PQ'));
    expect(setCenterSpy).toHaveBeenCalledTimes(1);
    expect(setCenterSpy).toHaveBeenCalledWith(
      LOAD_MIDDLE.x,
      LOAD_MIDDLE.y,
      expect.objectContaining({ zoom: FULL_ZOOM }),
    );
  });

  it('is centred at the zoom the diagram has when that can be read', async () => {
    await drawAt(0.8);
    act(() => useSldStore.getState().setSelectedNodeId('load-PQ'));
    expect(setCenterSpy).toHaveBeenCalledWith(
      LOAD_MIDDLE.x,
      LOAD_MIDDLE.y,
      expect.objectContaining({ zoom: 0.8 }),
    );
  });

  it('shows the symbol of its unit for a machine or a controller, which has no node of its own', async () => {
    // A generator with its machine and a governor: one symbol, placed at
    // (150, -90) and measured at 80 by 41.
    mockTopology = {
      ...pair(),
      generators: [entry(1, 'PV', { bus: 1 }), entry('GENROU_1', 'GENROU', { bus: 1, gen: 1 })],
      controllers: [entry('TGOV1_1', 'TGOV1', { syn: 'GENROU_1' })],
    };
    mockSidecar = buildSidecarLayout(
      { '1': { x: 0, y: 0 }, '2': { x: 0, y: 200 } },
      {
        nonBusCoords: {
          load: { PQ: { x: 150, y: 120, bus: '2' } },
          generator: { '1': { x: 150, y: -90, bus: '1' } },
        },
      },
    );
    await drawAt(FITTED_TO_A_SHORT_PANE);
    act(() =>
      drawn.onNodesChange?.([
        { id: 'generator-1', type: 'dimensions', dimensions: { width: 80, height: 41 } },
      ]),
    );
    expect(drawn.nodes.map((n) => n.id)).not.toContain('generator-GENROU_1');
    // What a row of the Machines table writes, then a row of the governors.
    for (const picked of ['generator-GENROU_1', 'controller-TGOV1-TGOV1_1']) {
      setCenterSpy.mockClear();
      act(() => useSldStore.getState().setSelectedNodeId(picked));
      expect(setCenterSpy).toHaveBeenCalledTimes(1);
      expect(setCenterSpy).toHaveBeenCalledWith(
        190,
        -69.5,
        expect.objectContaining({ zoom: FULL_ZOOM }),
      );
      expect((node('generator-1') as { selected?: boolean }).selected).toBe(true);
    }
    // And the button above the diagram zooms to the same symbol.
    setCenterSpy.mockClear();
    fireEvent.click(screen.getByRole('button', { name: 'Zoom to 1' }));
    expect(setCenterSpy).toHaveBeenCalledWith(190, -69.5, expect.objectContaining({ zoom: 1 }));
  });

  it('keeps the zoom when it is clicked on the diagram itself, however small', async () => {
    await drawAt(FITTED_TO_A_SHORT_PANE);
    act(() => drawn.onNodeClick?.({}, node('load-PQ')));
    expect(useSldStore.getState().selectedNodeId).toBe('load-PQ');
    expect(setCenterSpy).toHaveBeenCalledWith(
      LOAD_MIDDLE.x,
      LOAD_MIDDLE.y,
      expect.objectContaining({ zoom: FITTED_TO_A_SHORT_PANE }),
    );
  });
});

describe('a diagram that opens too small to read under the bottom drawer', () => {
  // The sizes the browser would give the diagram's pane and the drawer.
  const sizes = { pane: { width: 1100, height: 110 }, drawer: 553 };
  let drawer: HTMLElement;
  const widths = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'clientWidth');
  const heights = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'clientHeight');

  /** Open the case with every node measured, which is when the diagram is fitted. */
  async function open(): Promise<void> {
    useCaseStore.getState().setCase({ primaryPath: parseWorkspacePath('pair.xlsx'), addfiles: [] });
    render(<SldCanvas />);
    await waitFor(() => expect(drawn.nodes.length).toBeGreaterThan(0));
    act(() =>
      drawn.onNodesChange?.(
        drawn.nodes.map((n) => ({
          id: n.id,
          type: 'dimensions' as const,
          dimensions: { width: 92, height: 30 },
        })),
      ),
    );
  }

  beforeEach(() => {
    fitViewSpy.mockClear();
    view.zoom = 1;
    // As tall as IEEE 14 is drawn.
    view.bounds = { x: 0, y: 0, width: 600, height: 1150 };
    sizes.pane = { width: 1100, height: 110 };
    sizes.drawer = 553;
    drawer = document.createElement('div');
    drawer.setAttribute('data-testid', 'bottom-drawer');
    document.body.appendChild(drawer);
    const sized = (side: 'width' | 'height') =>
      function (this: HTMLElement): number {
        if (this === drawer) return side === 'height' ? sizes.drawer : 1100;
        if (this.getAttribute('data-testid') === 'sld-canvas-surface') return sizes.pane[side];
        return 0;
      };
    Object.defineProperty(HTMLElement.prototype, 'clientWidth', {
      configurable: true,
      get: sized('width'),
    });
    Object.defineProperty(HTMLElement.prototype, 'clientHeight', {
      configurable: true,
      get: sized('height'),
    });
    useLayoutStore.setState({ bottomDrawerCollapsed: false, drawerLoweredForDiagram: false });
  });

  afterEach(() => {
    drawer.remove();
    if (widths) Object.defineProperty(HTMLElement.prototype, 'clientWidth', widths);
    if (heights) Object.defineProperty(HTMLElement.prototype, 'clientHeight', heights);
    vi.restoreAllMocks();
    useLayoutStore.setState({ bottomDrawerCollapsed: false, drawerLoweredForDiagram: false });
  });

  it('lowers the drawer to its tabs, once, and says so', async () => {
    const info = vi.spyOn(toast, 'info');
    await open();
    await waitFor(() => expect(useLayoutStore.getState().bottomDrawerCollapsed).toBe(true));
    expect(info).toHaveBeenCalledExactlyOnceWith(
      'The System bar was lowered to its tabs',
      expect.objectContaining({
        description: expect.stringContaining('Click a tab of the bar'),
      }),
    );
    // Kept, so the next case that opens small leaves the drawer as the user has it.
    expect(useLayoutStore.getState().drawerLoweredForDiagram).toBe(true);
  });

  it('stands what floats over the top left corner beside the zoom controls in a short pane, not on them', async () => {
    // The pane is measured as it changes size, which the test browser has no way to say.
    class Measured {
      observe(): void {}
      disconnect(): void {}
    }
    vi.stubGlobal('ResizeObserver', Measured);
    // A solved power flow, so the legend of the bus colours is drawn.
    const solved = {
      run_id: 'pf-1',
      converged: true,
      iterations: 3,
      mismatch: 1e-9,
      bus_voltages: { '1': 1.0 },
      bus_angles: { '1': 0 },
      line_flows: {},
    } as unknown as PflowResult;
    try {
      useLayoutStore.setState({ drawerLoweredForDiagram: true });
      await open();
      act(() => usePflowStore.setState({ lastRun: solved }));
      const over = screen.getByTestId('sld-draw-line').closest('[data-short-pane]');
      expect(over).toHaveAttribute('data-short-pane', 'true');
      expect(over).toHaveClass('left-14');
      // The legend has its rows and not the sentence under them: whole, the
      // legends reached past the bottom of a pane this short.
      expect(await screen.findByTestId('sld-voltage-legend')).toHaveTextContent('Within limits');
      expect(screen.queryByTestId('sld-voltage-legend-note')).toBeNull();
      cleanup();
      useCaseStore.getState().clearCase();
      // With room for both, it stands in the corner, and the legend is whole.
      sizes.pane = { width: 1100, height: 600 };
      await open();
      act(() => usePflowStore.setState({ lastRun: solved }));
      expect(screen.getByTestId('sld-draw-line').closest('[data-short-pane]')).toBeNull();
      expect(await screen.findByTestId('sld-voltage-legend-note')).toBeInTheDocument();
    } finally {
      usePflowStore.setState({ lastRun: null });
      vi.unstubAllGlobals();
    }
  });

  it('fits the diagram again clear of the legends when they come, unless the view was moved', async () => {
    const watched = new Map<Element, () => void>();
    class Measured {
      constructor(private readonly said: () => void) {}
      observe(element: Element): void {
        watched.set(element, this.said);
      }
      disconnect(): void {}
    }
    vi.stubGlobal('ResizeObserver', Measured);
    try {
      useLayoutStore.setState({ drawerLoweredForDiagram: true });
      sizes.pane = { width: 1100, height: 600 };
      // Three buses, which a fit draws from edge to edge.
      view.bounds = { x: 0, y: 0, width: 800, height: 300 };
      await open();
      await waitFor(() => expect(fitViewSpy).toHaveBeenCalled());
      expect(fitViewSpy.mock.lastCall?.[0]).toMatchObject({ padding: { left: '24px' } });
      const legends = [...watched.keys()].find((el) => el.className.includes('w-[200px]'))!;
      let height = 130;
      legends.getBoundingClientRect = () => new DOMRect(8, 40, 200, height);

      // The fit itself moves the view, which is no move of the user's.
      act(() => drawn.onMove?.(null));
      fitViewSpy.mockClear();
      act(() => watched.get(legends)!());
      await waitFor(() => expect(fitViewSpy).toHaveBeenCalledTimes(1));
      // The room beside the legends, or the room under them.
      const { left, top } = fitViewSpy.mock.lastCall![0].padding as Record<string, string>;
      expect(parseFloat(left!) >= 208 || parseFloat(top!) >= 170).toBe(true);

      // The user moved the view: it stays where it is when the legends grow.
      act(() => drawn.onMove?.(new MouseEvent('mousemove')));
      height = 200;
      act(() => watched.get(legends)!());
      await nextFrame();
      expect(fitViewSpy).toHaveBeenCalledTimes(1);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('fits the diagram again when its pane takes another size, until the view is moved', async () => {
    const watching: { element: Element; said: () => void }[] = [];
    class Measured {
      constructor(private readonly said: () => void) {}
      observe(element: Element): void {
        watching.push({ element, said: this.said });
      }
      disconnect(): void {}
    }
    vi.stubGlobal('ResizeObserver', Measured);
    const resize = async (width: number, height: number): Promise<void> => {
      sizes.pane = { width, height };
      const pane = screen.getByTestId('sld-canvas-surface');
      act(() => watching.filter((w) => w.element === pane).forEach((w) => w.said()));
      await nextFrame();
    };
    try {
      useLayoutStore.setState({ drawerLoweredForDiagram: true });
      sizes.pane = { width: 1100, height: 400 };
      await open();
      await waitFor(() => expect(fitViewSpy).toHaveBeenCalled());
      act(() => drawn.onMove?.(null));
      fitViewSpy.mockClear();
      // A drawer that is dragged down, and a window that is enlarged.
      await resize(1100, 600);
      expect(fitViewSpy).toHaveBeenCalledTimes(1);
      await resize(1500, 600);
      expect(fitViewSpy).toHaveBeenCalledTimes(2);
      // Hidden behind a results section that takes the whole column, and back.
      await resize(0, 0);
      await resize(1500, 600);
      expect(fitViewSpy).toHaveBeenCalledTimes(2);
      // An element that is picked right after a fit takes the view to it, and the line
      // above the diagram has another height for it: the view stays with the element.
      act(() => useSldStore.getState().setSelectedNodeId('load-PQ'));
      act(() => drawn.onMove?.(null));
      await resize(1500, 598);
      expect(fitViewSpy).toHaveBeenCalledTimes(2);
      // Fitted again when it is asked for, and then again with the pane.
      act(() => __requestSldCommand('fit-view'));
      expect(fitViewSpy).toHaveBeenCalledTimes(3);
      await resize(1500, 600);
      expect(fitViewSpy).toHaveBeenCalledTimes(4);
      // Once the user has zoomed or panned, the view is theirs.
      act(() => drawn.onMove?.(new MouseEvent('mousemove')));
      await resize(900, 500);
      expect(fitViewSpy).toHaveBeenCalledTimes(4);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('leaves the drawer where the user has it once it has done so before', async () => {
    const info = vi.spyOn(toast, 'info');
    useLayoutStore.setState({ drawerLoweredForDiagram: true });
    await open();
    await waitFor(() => expect(fitViewSpy).toHaveBeenCalled());
    expect(useLayoutStore.getState().bottomDrawerCollapsed).toBe(false);
    expect(info).not.toHaveBeenCalled();
  });

  it('leaves it in a pane of a usable height, and for a diagram that its room would not make readable', async () => {
    const info = vi.spyOn(toast, 'info');
    // Small in a pane 400 high, and the drawer is where the user expects it.
    sizes.pane = { width: 700, height: 400 };
    sizes.drawer = 283;
    await open();
    await waitFor(() => expect(fitViewSpy).toHaveBeenCalled());
    expect(useLayoutStore.getState().bottomDrawerCollapsed).toBe(false);
    cleanup();
    useCaseStore.getState().clearCase();

    // A case of a hundred buses is small with or without the drawer.
    fitViewSpy.mockClear();
    sizes.pane = { width: 1100, height: 250 };
    view.bounds = { x: 0, y: 0, width: 6000, height: 5000 };
    await open();
    await waitFor(() => expect(fitViewSpy).toHaveBeenCalled());
    expect(useLayoutStore.getState()).toMatchObject({
      bottomDrawerCollapsed: false,
      drawerLoweredForDiagram: false,
    });
    expect(info).not.toHaveBeenCalled();
  });
});
