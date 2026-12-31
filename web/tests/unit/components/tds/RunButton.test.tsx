/**
 * Tests for the v0.2 `<RunButton />`.
 *
 * The button is the orchestrator for both PF (legacy v0.1) and TDS (new
 * v0.2 streaming flow). The TDS branch wires through the substrate's
 * commit-disturbances + abort + reload endpoints AND opens a WebSocket
 * via ``RunStream``. We mock-socket the WS server, mock fetch for the
 * HTTP endpoints, and assert on the visible UI states + store mutations.
 */
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import type { MockInstance } from 'vitest';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClientProvider } from '@tanstack/react-query';
import { useEffect, type ReactNode } from 'react';
import { Server as MockServer, WebSocket as MockWebSocket } from 'mock-socket';

const toastSuccessMock = vi.fn();
const toastErrorMock = vi.fn();
const toastWarningMock = vi.fn();
const toastInfoMock = vi.fn();

vi.mock('@/lib/toast', () => ({
  toast: {
    success: (...args: unknown[]) => toastSuccessMock(...args),
    error: (...args: unknown[]) => toastErrorMock(...args),
    warning: (...args: unknown[]) => toastWarningMock(...args),
    info: (...args: unknown[]) => toastInfoMock(...args),
    dismiss: vi.fn(),
  },
}));

const tdsInitMutateMock = vi.fn();
let tdsInitPending = false;
let tdsInitHandlers: {
  onSuccess?: (data: unknown) => void;
  onError?: (err: unknown) => void;
} = {};

vi.mock('@/api/queries', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/queries')>();
  return {
    ...actual,
    useTdsInit: () => ({
      mutate: (vars: unknown, handlers?: typeof tdsInitHandlers) => {
        tdsInitHandlers = handlers ?? {};
        tdsInitMutateMock(vars, handlers);
      },
      isPending: tdsInitPending,
    }),
  };
});

import { RunButton } from '@/components/tds/RunButton';
import { ProblemDetailsError } from '@/api/client';
import { loadArrowDecoder } from '@/streaming/RunStream';
import { makeQueryClient, queryKeys, useCurrentTopology } from '@/api/queries';
import { useSessionStore } from '@/store/session';
import { useCaseStore } from '@/store/case';
import { usePflowStore } from '@/store/pflow';
import { useDisturbanceStore } from '@/store/disturbance';
import { DEFAULT_LAYOUT, useLayoutStore } from '@/store/layout';
import { useRunsStore, DEFAULT_MEMORY_BUDGET_BYTES } from '@/store/runs';
import { useRunModeStore } from '@/store/runMode';
import { runLabel } from '@/lib/runLabel';
import { parseSessionId, parseWorkspacePath } from '@/api/types';
import type { CaseEvent, FaultSpec } from '@/api/types';
import { arrowFrame } from '../../helpers/frames';
import { chooseEngines, engineEntry, forgetEngines } from '../../helpers/engines';

// A run waits for the lazily loaded Arrow decoder before it sends its command;
// load it once so the waits below measure the flow and not the first import.
beforeAll(async () => {
  await loadArrowDecoder();
  // The Check initialisation dialog is a chunk of its own, fetched when it
  // first opens. Fetched here, so a test waits for its mount and not for a
  // cold import that takes longer than a wait while the whole suite runs.
  await import('@/components/tds/TdsInitResultDialog');
});

const SESSION_ID = 'sess-1';
const WS_HOST = 'localhost:9876';

// Override window.location for this test file so the buildRunStreamWsUrl
// helper resolves to a known mock-socket address. jsdom lets us
// monkey-patch ``location`` via Object.defineProperty.
beforeEach(() => {
  Object.defineProperty(window, 'location', {
    configurable: true,
    value: {
      ...window.location,
      protocol: 'http:',
      host: WS_HOST,
    },
  });
  // Per Unit 3 of the v2.0 polish plan: toasts route through the
  // global wrapper. Reset mocks at the file-level so every nested
  // describe sees a clean call log.
  toastSuccessMock.mockReset();
  toastErrorMock.mockReset();
  toastWarningMock.mockReset();
  toastInfoMock.mockReset();
});

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function arrowBatch(t: number[], cols: Record<string, number[]>): ArrayBuffer {
  return arrowFrame(t, cols);
}

interface ServerSocket {
  send: (data: string | ArrayBuffer | ArrayBufferView) => void;
  close: (opts?: { code?: number; reason?: string; wasClean?: boolean }) => void;
  on: (ev: string, cb: (...args: unknown[]) => void) => void;
}

interface MockServerHandle {
  on: (ev: 'connection', cb: (socket: ServerSocket) => void) => void;
  close: () => void;
  stop: () => void;
}

function makeWrapper() {
  const client = makeQueryClient();
  function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  }
  return { Wrapper, client };
}

// A TDS-runnable case has dynamic models; the topology carries one so the
// dynamic-content gate keeps the TDS button enabled.
const DYNAMIC_CONTROLLER = { idx: 'TGOV1_1', name: 't', kind: 'TGOV1', params: {} };

/**
 * Mounts the topology query and keeps the case-store mirror in step with it,
 * as the app's root does, so a refresh of the query is seen by the next click.
 */
function TopologyMirror() {
  const topology = useCurrentTopology();
  const setTopology = useCaseStore((s) => s.setTopology);
  useEffect(() => {
    if (topology !== null) setTopology(topology);
  }, [topology, setTopology]);
  return null;
}

function seedReady(
  opts: {
    withDisturbances?: boolean;
    topologyState?: 'pre-setup' | 'committed';
    events?: CaseEvent[];
    /** The session has edited its elements: the topology names the newest edit. */
    edited?: boolean;
    /** The system was built from scratch and has no case file. */
    blank?: boolean;
  } = {},
) {
  useCaseStore.setState({
    selection: opts.blank
      ? { primaryPath: null, addfiles: [], blank: true }
      : { primaryPath: parseWorkspacePath('ieee14.raw'), addfiles: [] },
    topology: {
      state: opts.topologyState ?? 'pre-setup',
      buses: [],
      lines: [],
      transformers: [],
      generators: [],
      loads: [],
      controllers: [DYNAMIC_CONTROLLER],
      events: opts.events ?? [],
      undo: opts.edited ? { op: 'delete', model: 'Line', idx: 'Line_3', also: 0 } : null,
    },
    layoutSidecar: null,
    selectedElement: null,
  });
  useSessionStore.setState({ sessionId: parseSessionId(SESSION_ID) });
  if (opts.withDisturbances) {
    const spec: FaultSpec = {
      kind: 'fault',
      bus_idx: '4',
      tf: 1,
      tc: 1.1,
      xf: 0.0001,
      rf: 0,
    };
    useDisturbanceStore.setState({
      disturbances: [{ id: 'd-1', spec }],
      dirty: true,
      committed: false,
    });
  }
}

function tick(ms = 10): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

const TDS_INIT_OK = {
  initialized: true,
  test_ok: true,
  test_init: true,
  clamped: [],
  residuals: [],
  max_residual: 0,
  nan_residuals: 0,
  n_states: 10,
  n_algeb: 20,
  diagnostics_truncated: false,
};

function topologyBody(state: 'pre-setup' | 'committed') {
  return {
    state,
    buses: [],
    lines: [],
    transformers: [],
    generators: [],
    loads: [],
    controllers: [DYNAMIC_CONTROLLER],
  };
}

/**
 * Fake what the substrate keeps from one run to the next: the disturbances posted to it,
 * which a second post adds to and only ``/reload`` (or a clear) takes off, and whether the
 * last run left its state. ``calls`` records which endpoint was hit, in order, a reload
 * that keeps the edits as ``reload:keep``. The returned handle says how many disturbances
 * the session holds and moves the System in or out of the committed state.
 *
 * ``singleFlight`` makes the reads (topology, operating point) share the
 * session's lock as the real substrate does: one that arrives while another
 * is still being answered is refused with a 409 ``session is busy``, and its
 * call is recorded with that status. ``holdOperatingPoint`` keeps the first
 * operating-point read open until the handle's ``releaseOperatingPoint``.
 */
function fakeSubstrate(
  fetchSpy: MockInstance<typeof fetch>,
  calls: string[],
  opts: {
    reloadFails?: boolean;
    committed?: boolean;
    singleFlight?: boolean;
    holdOperatingPoint?: boolean;
  } = {},
) {
  let committed = opts.committed ?? true;
  let held = 0;
  let reading = false;
  let holdOperatingPoint = opts.holdOperatingPoint ?? false;
  let releaseOperatingPoint: (() => void) | null = null;
  const serveRead = (name: string, body: () => unknown, hold?: Promise<void>) => {
    if (opts.singleFlight && reading) {
      calls.push(`${name}:409`);
      return Promise.resolve(
        jsonResponse(
          {
            title: 'Conflict',
            status: 409,
            detail: 'session is busy with an in-flight operation',
            recovery: { kind: 'wait-for-job', label: 'Wait' },
          },
          409,
        ),
      );
    }
    calls.push(name);
    reading = true;
    return (hold ?? Promise.resolve()).then(() => {
      reading = false;
      return jsonResponse(body());
    });
  };
  fetchSpy.mockImplementation((input) => {
    const url = typeof input === 'string' ? input : ((input as Request).url ?? String(input));
    if (url.endsWith('/topology')) {
      return serveRead('topology', () => topologyBody(committed ? 'committed' : 'pre-setup'));
    }
    if (url.endsWith('/operating-point')) {
      const hold = holdOperatingPoint
        ? new Promise<void>((resolve) => {
            releaseOperatingPoint = resolve;
          })
        : undefined;
      return serveRead('operating-point', () => ({}), hold);
    }
    if (url.includes('/reload')) {
      if (opts.reloadFails) {
        calls.push('reload:409');
        return Promise.resolve(
          jsonResponse({ title: 'Conflict', status: 409, detail: 'no case has been loaded' }, 409),
        );
      }
      calls.push(url.endsWith('/reload?keep_edits=true') ? 'reload:keep' : 'reload');
      committed = false;
      held = 0;
      return Promise.resolve(jsonResponse(topologyBody('pre-setup'), 200));
    }
    if (url.includes('/disturbances')) {
      held += 1;
      calls.push('disturbances:200');
      return Promise.resolve(jsonResponse({ accepted: [{ kind: 'fault', idx: 'Fault_0' }] }, 200));
    }
    return Promise.resolve(jsonResponse({}, 200));
  });
  return {
    held: () => held,
    setCommitted: (value: boolean) => {
      committed = value;
    },
    releaseOperatingPoint: () => {
      holdOperatingPoint = false;
      releaseOperatingPoint?.();
      releaseOperatingPoint = null;
    },
  };
}

/**
 * Answer ``start_tds`` with a stream that starts and finishes at once.
 * ``onStart`` runs when the command arrives, before the stream starts; ``runId``
 * can be a function to give each run its own id.
 */
function serveShortRun(
  server: MockServerHandle,
  runId: string | (() => string),
  onStart?: () => void,
) {
  server.on('connection', (socket) => {
    socket.send(JSON.stringify({ type: 'ready' }));
    socket.on('message', (raw: unknown) => {
      const msg = JSON.parse(String(raw)) as { type: string };
      if (msg.type !== 'start_tds') return;
      onStart?.();
      const id = typeof runId === 'string' ? runId : runId();
      socket.send(
        JSON.stringify({
          type: 'stream_start',
          run_id: id,
          metadata: { schema_version: '2.0', vars: ['bus_v'], var_columns: ['Bus_1_v'] },
        }),
      );
      socket.send(
        JSON.stringify({
          type: 'done',
          run_id: id,
          converged: true,
          final_t: 5,
          callpert_count: 0,
        }),
      );
      socket.close({ code: 1000 });
    });
  });
}

// Patch the global WebSocket so RunStream picks up the mock-socket
// constructor via its default deps. (The Unit-7 RunButton wires
// RunStream with default deps — no injection point.)
const RealWebSocket = globalThis.WebSocket;

function installMockWebSocket() {
  (globalThis as unknown as { WebSocket: typeof WebSocket }).WebSocket =
    MockWebSocket as unknown as typeof WebSocket;
}

function restoreWebSocket() {
  (globalThis as unknown as { WebSocket: typeof WebSocket }).WebSocket = RealWebSocket;
}

describe('<RunButton /> v0.2 — disabled / enabled', () => {
  let fetchSpy: MockInstance<typeof fetch>;

  beforeEach(() => {
    fetchSpy = vi.spyOn(globalThis as unknown as { fetch: typeof fetch }, 'fetch');
    useSessionStore.setState({ sessionId: null });
    useCaseStore.setState({
      selection: null,
      topology: null,
      layoutSidecar: null,
      selectedElement: null,
    });
    usePflowStore.setState({ lastRun: null, isRunning: false, error: null });
    useDisturbanceStore.setState({
      disturbances: [],
      dirty: false,
      committed: false,
      leftovers: false,
      adopted: false,
    });
    useRunsStore.setState({
      runs: {},
      activeRunId: null,
      memoryBudgetBytes: DEFAULT_MEMORY_BUDGET_BYTES,
    });
  });

  afterEach(() => {
    fetchSpy.mockRestore();
  });

  it('is disabled and tooltip explains the cause when no case is loaded', () => {
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    // PF mode by default (no disturbances).
    expect(screen.getByTestId('run-pflow-button')).toBeDisabled();
  });

  it('is enabled in PF mode when case + session are present', () => {
    seedReady();
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    expect(screen.getByTestId('run-pflow-button')).toBeEnabled();
    // Mode selector visible; PF active.
    expect(screen.getByTestId('run-mode-pf')).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByTestId('run-mode-tds')).toHaveAttribute('aria-checked', 'false');
  });

  it('auto-switches to TDS mode when disturbances are present', () => {
    seedReady({ withDisturbances: true });
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    expect(screen.getByTestId('run-tds-button')).toBeEnabled();
    expect(screen.getByTestId('run-mode-tds')).toHaveAttribute('aria-checked', 'true');
  });

  it('says in the run mode buttons what PF and TDS are', () => {
    seedReady();
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    expect(screen.getByTestId('run-mode-pf')).toHaveAttribute(
      'title',
      expect.stringMatching(/power flow/i),
    );
    expect(screen.getByTestId('run-mode-tds')).toHaveAttribute(
      'title',
      expect.stringMatching(/time-domain.*faults/i),
    );
  });

  it('manual mode override sticks across re-renders', async () => {
    seedReady();
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    expect(screen.getByTestId('run-mode-tds')).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByTestId('run-tds-button')).toBeInTheDocument();
  });

  // ---- Run-readiness gates (v2.0 polish, Unit 4) -----------------------

  it('shows the "No case loaded." tooltip on hover when no case is loaded', async () => {
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    const button = screen.getByTestId('run-pflow-button');
    await userEvent.hover(button.parentElement!);
    const matches = await screen.findAllByText(/No case loaded/i);
    expect(matches.length).toBeGreaterThan(0);
  });

  it('shows "Sweep ... in progress" tooltip when an active sweep is running', async () => {
    seedReady();
    const { useSweepStore } = await import('@/store/sweep');
    useSweepStore.setState({
      activeSweepId: 'sweep-7',
      sweeps: {
        'sweep-7': {
          sweepId: 'sweep-7',
          parameterKind: 'disturbance.fault.tc',
          parameterTarget: 0,
          snapshotName: 'snap-A',
          total: 5,
          state: 'running',
          iterations: [],
          truncated: false,
          error: null,
          startedAt: 0,
        },
      },
    });

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    expect(screen.getByTestId('run-pflow-button')).toBeDisabled();

    const button = screen.getByTestId('run-pflow-button');
    await userEvent.hover(button.parentElement!);
    const matches = await screen.findAllByText(/Sweep sweep-7 in progress/i);
    expect(matches.length).toBeGreaterThan(0);

    // Cleanup so the next test gets a clean slate.
    useSweepStore.setState({ activeSweepId: null, sweeps: {} });
  });

  it('keeps the disabled reason in the page, so the button is described by it without a hover', () => {
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    const button = screen.getByTestId('run-pflow-button');
    expect(button).toBeDisabled();
    expect(button).toHaveAccessibleDescription(/No case loaded/i);
  });

  it('runs a power flow after an eigenvalue analysis and after a time-domain run', async () => {
    seedReady({ topologyState: 'committed' });
    const { useAnalyzeStore } = await import('@/store/analyze');
    useAnalyzeStore.setState({ eigResult: { tds_initialized: true } as never });
    useRunsStore.getState().startRun({ runId: 'r1', tf: 5, columnNames: ['Bus_1_v'] });
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    // Only while the run is under way does the power flow wait for it.
    expect(screen.getByTestId('run-pflow-button')).toBeDisabled();
    act(() => useRunsStore.getState().markRunDone('r1', 5, true));
    expect(screen.getByTestId('run-pflow-button')).toBeEnabled();
    useAnalyzeStore.setState({ eigResult: null });
  });
});

describe('<RunButton /> v0.2 — PF branch (legacy v0.1 flow still works)', () => {
  let fetchSpy: MockInstance<typeof fetch>;

  beforeEach(() => {
    fetchSpy = vi.spyOn(globalThis as unknown as { fetch: typeof fetch }, 'fetch');
    seedReady();
    usePflowStore.setState({ lastRun: null, isRunning: false, error: null });
  });

  afterEach(() => {
    fetchSpy.mockRestore();
    useSessionStore.setState({ sessionId: null });
    useCaseStore.setState({
      selection: null,
      topology: null,
      layoutSidecar: null,
      selectedElement: null,
    });
    useDisturbanceStore.setState({
      disturbances: [],
      dirty: false,
      committed: false,
      leftovers: false,
      adopted: false,
    });
  });

  it('on PF success (converged), fires toast.success', async () => {
    fetchSpy.mockImplementation(() =>
      Promise.resolve(
        jsonResponse({
          run_id: 'run-abc',
          converged: true,
          iterations: 3,
          mismatch: 1e-7,
          bus_voltages: { '1': 1.0 },
          bus_angles: { '1': 0 },
          line_flows: {},
        }),
      ),
    );
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-pflow-button'));
    // Under the headline: that the result is kept, and under which name.
    await waitFor(() =>
      expect(toastSuccessMock).toHaveBeenCalledWith('PF converged in 3 iterations.', {
        description: 'Kept as PF #1 in the Power flow results.',
        duration: 8000,
      }),
    );
  });

  it('on PF success, the toast also names the options the run used that are not ANDES defaults', async () => {
    fetchSpy.mockImplementation(() =>
      Promise.resolve(
        jsonResponse({
          run_id: 'run-abc',
          converged: true,
          iterations: 5,
          mismatch: 1e-7,
          bus_voltages: { '1': 1.0 },
          bus_angles: { '1': 0 },
          line_flows: {},
          settings: {
            tolerance: 1e-6,
            max_iterations: 25,
            flat_start: false,
            enforce_q_limits: true,
          },
        }),
      ),
    );
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-pflow-button'));
    await waitFor(() =>
      expect(toastSuccessMock).toHaveBeenCalledWith(
        'PF converged in 5 iterations (Q limits enforced).',
        expect.anything(),
      ),
    );
  });

  it('runs the power flow a command asked for, and goes to PF mode for it', async () => {
    // "Run power flow (PF)" in the Run menu and the palette.
    useDisturbanceStore.setState({
      disturbances: [
        { id: 'd1', spec: { kind: 'fault', bus_idx: 1, tf: 1, tc: 1.1 } as unknown as FaultSpec },
      ],
      dirty: true,
      committed: false,
    });
    const posted: string[] = [];
    fetchSpy.mockImplementation((input) => {
      const url = typeof input === 'string' ? input : ((input as Request).url ?? String(input));
      posted.push(url);
      return Promise.resolve(
        jsonResponse({
          run_id: 'run-asked',
          converged: true,
          iterations: 3,
          mismatch: 1e-7,
          bus_voltages: { '1': 1.0 },
          bus_angles: { '1': 0 },
          line_flows: {},
        }),
      );
    });
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    // A disturbance is scheduled, so the button stands on TDS.
    expect(screen.getByTestId('run-mode-tds')).toHaveAttribute('aria-checked', 'true');

    act(() => useRunModeStore.getState().requestRun('pflow'));

    await waitFor(() => expect(posted.some((url) => url.endsWith('/pflow'))).toBe(true));
    expect(screen.getByTestId('run-mode-pf')).toHaveAttribute('aria-checked', 'true');
    await waitFor(() =>
      expect(toastSuccessMock).toHaveBeenCalledWith(
        'PF converged in 3 iterations.',
        expect.anything(),
      ),
    );
  });

  it('on 5xx, sets pflow.error to ServerError (no toast — modal owns it)', async () => {
    fetchSpy.mockImplementation(() =>
      Promise.resolve(
        jsonResponse({ title: 'Internal Server Error', status: 500, detail: 'boom' }, 500),
      ),
    );
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-pflow-button'));
    await waitFor(() => {
      expect(usePflowStore.getState().error).not.toBeNull();
      expect(usePflowStore.getState().error?.status).toBe(500);
    });
    // 5xx routes through pflow.error to RuntimeCrashModal — no toast.
    expect(toastErrorMock).not.toHaveBeenCalled();
  });

  it('on 4xx, fires toast.error with the substrate detail', async () => {
    fetchSpy.mockImplementation(() =>
      Promise.resolve(jsonResponse({ title: 'Bad Request', status: 422, detail: 'bad case' }, 422)),
    );
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-pflow-button'));
    await waitFor(() =>
      expect(toastErrorMock).toHaveBeenCalledWith(
        'Run PF failed',
        expect.objectContaining({ description: 'bad case' }),
      ),
    );
  });
});

describe('<RunButton /> v0.2 — TDS branch (happy path + error routing)', () => {
  let fetchSpy: MockInstance<typeof fetch>;
  let server: MockServerHandle;

  beforeEach(() => {
    installMockWebSocket();
    fetchSpy = vi.spyOn(globalThis as unknown as { fetch: typeof fetch }, 'fetch');
    useRunsStore.setState({
      runs: {},
      activeRunId: null,
      memoryBudgetBytes: DEFAULT_MEMORY_BUDGET_BYTES,
    });
    server = new MockServer(`ws://${WS_HOST}/api/ws/${SESSION_ID}`) as unknown as MockServerHandle;
  });

  afterEach(() => {
    server.stop();
    fetchSpy.mockRestore();
    restoreWebSocket();
    useSessionStore.setState({ sessionId: null });
    useCaseStore.setState({
      selection: null,
      topology: null,
      layoutSidecar: null,
      selectedElement: null,
    });
    useDisturbanceStore.setState({
      disturbances: [],
      dirty: false,
      committed: false,
      leftovers: false,
      adopted: false,
    });
    useRunsStore.setState({
      runs: {},
      activeRunId: null,
      memoryBudgetBytes: DEFAULT_MEMORY_BUDGET_BYTES,
    });
  });

  it('happy path with disturbances: commits → opens WS → frames → done', async () => {
    seedReady({ withDisturbances: true });

    let postedDisturbances = false;
    fetchSpy.mockImplementation((input) => {
      const url = typeof input === 'string' ? input : ((input as Request).url ?? String(input));
      if (url.includes('/disturbances')) {
        postedDisturbances = true;
        return Promise.resolve(
          jsonResponse({ accepted: [{ kind: 'fault', idx: 'Fault_0' }] }, 200),
        );
      }
      return Promise.resolve(jsonResponse({}, 200));
    });

    server.on('connection', (socket) => {
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        const msg = JSON.parse(String(raw)) as { type: string };
        if (msg.type === 'start_tds') {
          socket.send(
            JSON.stringify({
              type: 'stream_start',
              run_id: 'run-tds-1',
              metadata: {
                schema_version: '2.0',
                decimation: {
                  algorithm: 'mean',
                  mode: 'mean',
                  source_rate_hz: null,
                  output_rate_hz: 30,
                  fixed_step: null,
                },
                vars: ['bus_v'],
                var_columns: ['Bus_1_v'],
              },
            }),
          );
          socket.send(arrowBatch([0.0, 0.01], { Bus_1_v: [1.0, 0.999] }));
          socket.send(
            JSON.stringify({
              type: 'done',
              run_id: 'run-tds-1',
              converged: true,
              final_t: 5,
              callpert_count: 0,
            }),
          );
          socket.close({ code: 1000 });
        }
      });
    });

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });

    await userEvent.click(screen.getByTestId('run-tds-button'));
    // Wait for the run to land + stream to complete.
    await waitFor(() => {
      expect(useRunsStore.getState().runs['run-tds-1']?.state).toBe('done');
    });

    expect(postedDisturbances).toBe(true);
    expect(useDisturbanceStore.getState().committed).toBe(true);
    // After done, the button offers the next run at once.
    await waitFor(() => {
      expect(screen.getByTestId('run-tds-button')).toHaveTextContent('Run TDS');
    });
    expect(screen.getByTestId('run-tds-button')).toBeEnabled();
  });

  it('happy path (free-evolution): empty disturbances → SKIPS POST /disturbances', async () => {
    seedReady();
    // Manual mode → TDS so we get the TDS branch even with empty
    // disturbances (the auto rule would pick PF here).
    useDisturbanceStore.setState({
      disturbances: [],
      dirty: false,
      committed: false,
      leftovers: false,
      adopted: false,
    });

    let disturbancesPosted = false;
    fetchSpy.mockImplementation((input) => {
      const url = typeof input === 'string' ? input : ((input as Request).url ?? String(input));
      if (url.includes('/disturbances')) {
        disturbancesPosted = true;
      }
      return Promise.resolve(jsonResponse({}, 200));
    });

    server.on('connection', (socket) => {
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        const msg = JSON.parse(String(raw)) as { type: string };
        if (msg.type === 'start_tds') {
          socket.send(
            JSON.stringify({
              type: 'stream_start',
              run_id: 'run-free',
              metadata: {
                schema_version: '2.0',
                decimation: {
                  algorithm: 'mean',
                  mode: 'mean',
                  source_rate_hz: null,
                  output_rate_hz: 30,
                  fixed_step: null,
                },
                vars: ['bus_v'],
                var_columns: ['Bus_1_v'],
              },
            }),
          );
          socket.send(
            JSON.stringify({
              type: 'done',
              run_id: 'run-free',
              converged: true,
              final_t: 5,
              callpert_count: 0,
            }),
          );
          socket.close({ code: 1000 });
        }
      });
    });

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    await userEvent.click(screen.getByTestId('run-tds-button'));

    await waitFor(() => {
      expect(useRunsStore.getState().runs['run-free']?.state).toBe('done');
    });
    expect(disturbancesPosted).toBe(false);
  });

  it('records the unit bases of the open case on the run it starts', async () => {
    seedReady();
    // The case's rated voltages and system frequency, as the topology carries them.
    const seeded = useCaseStore.getState().topology!;
    useCaseStore.setState({
      topology: {
        ...seeded,
        buses: [
          { idx: 1, name: 'b1', kind: 'Bus', params: { Vn: 230 } },
          { idx: 2, name: 'b2', kind: 'Bus', params: {} },
        ],
        freq_hz: 50,
      },
    });
    fetchSpy.mockImplementation(() => Promise.resolve(jsonResponse({}, 200)));
    serveShortRun(server, 'run-bases');

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    await userEvent.click(screen.getByTestId('run-tds-button'));

    await waitFor(() => {
      expect(useRunsStore.getState().runs['run-bases']?.state).toBe('done');
    });
    // The run keeps them, so it can be read in kV and Hz after another case is loaded.
    expect(useRunsStore.getState().runs['run-bases']?.bases).toEqual({
      busKv: { '1': 230 },
      freqHz: 50,
    });
  });

  it('records the name of the open case on the run it starts', async () => {
    seedReady();
    useCaseStore.setState({
      selection: { primaryPath: parseWorkspacePath('studies/kundur_full.xlsx'), addfiles: [] },
    });
    fetchSpy.mockImplementation(() => Promise.resolve(jsonResponse({}, 200)));
    serveShortRun(server, 'run-of-kundur');

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    await userEvent.click(screen.getByTestId('run-tds-button'));

    await waitFor(() => {
      expect(useRunsStore.getState().runs['run-of-kundur']?.state).toBe('done');
    });
    // The file's name without its directory or extension, as an export names a case.
    expect(useRunsStore.getState().runs['run-of-kundur']?.caseName).toBe('kundur_full');
  });

  it("records when the run first disturbs the system: the earliest of its disturbances and the case's events", async () => {
    seedReady({ withDisturbances: true });
    const seeded = useCaseStore.getState().topology!;
    // The case trips a line of its own at 0.5 s, before the fault of the sidebar.
    useCaseStore.setState({
      topology: {
        ...seeded,
        events: [{ kind: 'toggle', t: 0.5, label: 'Toggle Line_8' } as unknown as CaseEvent],
      },
    });
    fetchSpy.mockImplementation(() => Promise.resolve(jsonResponse({}, 200)));
    serveShortRun(server, 'run-disturbed');

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-tds-button'));

    await waitFor(() => {
      expect(useRunsStore.getState().runs['run-disturbed']?.state).toBe('done');
    });
    expect(useRunsStore.getState().runs['run-disturbed']?.disturbedAt).toBe(0.5);
  });

  it('records no such time for a run that nothing disturbs', async () => {
    seedReady();
    fetchSpy.mockImplementation(() => Promise.resolve(jsonResponse({}, 200)));
    serveShortRun(server, 'run-quiet');

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    await userEvent.click(screen.getByTestId('run-tds-button'));

    await waitFor(() => {
      expect(useRunsStore.getState().runs['run-quiet']?.state).toBe('done');
    });
    expect(useRunsStore.getState().runs['run-quiet']).not.toHaveProperty('disturbedAt');
  });

  describe('a run asked for by a command', () => {
    // "Run time-domain simulation (TDS)" in the Run menu and the palette: the
    // button goes to that mode and starts, as by a click on it.
    beforeEach(() => useRunModeStore.setState({ runRequest: null }));

    it('goes to TDS mode and starts the run', async () => {
      seedReady();
      fetchSpy.mockImplementation(() => Promise.resolve(jsonResponse({}, 200)));
      serveShortRun(server, 'run-asked');
      const { Wrapper } = makeWrapper();
      render(<RunButton />, { wrapper: Wrapper });
      // PF mode until it is asked for.
      expect(screen.getByTestId('run-mode-pf')).toHaveAttribute('aria-checked', 'true');

      act(() => useRunModeStore.getState().requestRun('tds'));

      await waitFor(() => {
        expect(useRunsStore.getState().runs['run-asked']?.state).toBe('done');
      });
      expect(screen.getByTestId('run-mode-tds')).toHaveAttribute('aria-checked', 'true');
      expect(useRunModeStore.getState().runRequest).toBeNull();
    });

    it('starts the next run over a finished one, which stays in the history', async () => {
      seedReady();
      fetchSpy.mockImplementation(() => Promise.resolve(jsonResponse(topologyBody('pre-setup'))));
      let started = 0;
      serveShortRun(server, () => `run-${(started += 1)}`);
      const { Wrapper } = makeWrapper();
      render(<RunButton />, { wrapper: Wrapper });
      for (const id of ['run-1', 'run-2']) {
        act(() => useRunModeStore.getState().requestRun('tds'));
        await waitFor(() => {
          expect(useRunsStore.getState().runs[id]?.state).toBe('done');
        });
      }
      expect(Object.keys(useRunsStore.getState().runs)).toEqual(['run-1', 'run-2']);
      expect(useRunsStore.getState().activeRunId).toBe('run-2');
    });
  });

  it('records no case name for a system with no file behind it', async () => {
    seedReady();
    useCaseStore.setState({ selection: { primaryPath: null, addfiles: [] } });
    fetchSpy.mockImplementation(() => Promise.resolve(jsonResponse({}, 200)));
    serveShortRun(server, 'run-of-blank');

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    await userEvent.click(screen.getByTestId('run-tds-button'));

    await waitFor(() => {
      expect(useRunsStore.getState().runs['run-of-blank']?.state).toBe('done');
    });
    expect(useRunsStore.getState().runs['run-of-blank']).not.toHaveProperty('caseName');
  });

  describe('naming the run it starts', () => {
    it('numbers the run and says which disturbance it was started with', async () => {
      seedReady({ withDisturbances: true });
      useRunsStore.setState({ runCount: 0 });
      fetchSpy.mockImplementation(() =>
        Promise.resolve(jsonResponse({ accepted: [{ kind: 'fault', idx: 'Fault_0' }] }, 200)),
      );
      serveShortRun(server, 'run-named');

      const { Wrapper } = makeWrapper();
      render(<RunButton />, { wrapper: Wrapper });
      await userEvent.click(screen.getByTestId('run-tds-button'));

      await waitFor(() => {
        expect(useRunsStore.getState().runs['run-named']?.state).toBe('done');
      });
      const run = useRunsStore.getState().runs['run-named']!;
      expect(run.ordinal).toBe(1);
      expect(run.scenario).toBe('fault bus 4');
      expect(runLabel(run)).toBe('TDS #1 - fault bus 4');
    });

    it('gives a run that schedules nothing a number and no scenario', async () => {
      seedReady();
      useRunsStore.setState({ runCount: 0 });
      fetchSpy.mockImplementation(() => Promise.resolve(jsonResponse({}, 200)));
      serveShortRun(server, 'run-unnamed');

      const { Wrapper } = makeWrapper();
      render(<RunButton />, { wrapper: Wrapper });
      await userEvent.click(screen.getByTestId('run-mode-tds'));
      await userEvent.click(screen.getByTestId('run-tds-button'));

      await waitFor(() => {
        expect(useRunsStore.getState().runs['run-unnamed']?.state).toBe('done');
      });
      const run = useRunsStore.getState().runs['run-unnamed']!;
      expect(run).not.toHaveProperty('scenario');
      expect(runLabel(run)).toBe('TDS #1');
    });
  });

  describe('a run with no fault', () => {
    function serveShort(runId: string) {
      server.on('connection', (socket) => {
        socket.send(JSON.stringify({ type: 'ready' }));
        socket.on('message', (raw: unknown) => {
          const msg = JSON.parse(String(raw)) as { type: string };
          if (msg.type !== 'start_tds') return;
          socket.send(
            JSON.stringify({
              type: 'stream_start',
              run_id: runId,
              metadata: {
                schema_version: '2.0',
                decimation: {
                  algorithm: 'mean',
                  mode: 'mean',
                  source_rate_hz: null,
                  output_rate_hz: 30,
                  fixed_step: null,
                },
                vars: ['bus_v'],
                var_columns: ['Bus_1_v'],
              },
            }),
          );
          socket.send(
            JSON.stringify({
              type: 'done',
              run_id: runId,
              converged: true,
              final_t: 5,
              callpert_count: 0,
            }),
          );
          socket.close({ code: 1000 });
        });
      });
    }

    beforeEach(() => {
      fetchSpy.mockImplementation(() =>
        Promise.resolve(jsonResponse({ accepted: [{ kind: 'fault', idx: 'Fault_0' }] }, 200)),
      );
    });

    it('says that nothing is scheduled, and where to add a fault, as it starts', async () => {
      seedReady();
      serveShort('run-nofault');

      const { Wrapper } = makeWrapper();
      render(<RunButton />, { wrapper: Wrapper });
      await userEvent.click(screen.getByTestId('run-mode-tds'));
      await userEvent.click(screen.getByTestId('run-tds-button'));
      await waitFor(() => {
        expect(useRunsStore.getState().runs['run-nofault']?.state).toBe('done');
      });

      expect(toastInfoMock).toHaveBeenCalledTimes(1);
      const [title, opts] = toastInfoMock.mock.calls[0] as [string, { description: string }];
      expect(title).toBe('No fault is set');
      expect(opts.description).toMatch(
        /Neither the list of disturbances nor the case schedules.*Disturbances in the time-domain setup \(Analysis tab\)/,
      );
      // It claims nothing about the curves.
      expect(opts.description).not.toMatch(/flat/);
    });

    it('says nothing of the kind when the case defines an event of its own', async () => {
      // The Kundur case trips Line_8 at 2 s with nothing scheduled in the UI.
      seedReady({
        events: [
          {
            source: 'case',
            kind: 'toggle',
            name: 'Toggler_1',
            t: 2,
            model: 'Line',
            dev_idx: 'Line_8',
          },
        ],
      });
      serveShort('run-case-event');

      const { Wrapper } = makeWrapper();
      render(<RunButton />, { wrapper: Wrapper });
      await userEvent.click(screen.getByTestId('run-mode-tds'));
      await userEvent.click(screen.getByTestId('run-tds-button'));
      await waitFor(() => {
        expect(useRunsStore.getState().runs['run-case-event']?.state).toBe('done');
      });

      expect(toastInfoMock).not.toHaveBeenCalledWith('No fault is set', expect.anything());
    });

    it('says nothing of the kind when a bundle or snapshot replayed a disturbance', async () => {
      seedReady({
        events: [{ source: 'restored', kind: 'fault', t: 1, tc: 1.1, model: 'Bus', dev_idx: 4 }],
      });
      serveShort('run-restored');

      const { Wrapper } = makeWrapper();
      render(<RunButton />, { wrapper: Wrapper });
      await userEvent.click(screen.getByTestId('run-mode-tds'));
      await userEvent.click(screen.getByTestId('run-tds-button'));
      await waitFor(() => {
        expect(useRunsStore.getState().runs['run-restored']?.state).toBe('done');
      });

      expect(toastInfoMock).not.toHaveBeenCalledWith('No fault is set', expect.anything());
    });

    it('says nothing of the kind when a fault is set', async () => {
      seedReady({ withDisturbances: true });
      serveShort('run-fault');

      const { Wrapper } = makeWrapper();
      render(<RunButton />, { wrapper: Wrapper });
      await userEvent.click(screen.getByTestId('run-tds-button'));
      await waitFor(() => {
        expect(useRunsStore.getState().runs['run-fault']?.state).toBe('done');
      });

      expect(toastInfoMock).not.toHaveBeenCalledWith('No fault is set', expect.anything());
    });
  });

  describe('showing the run where it is plotted', () => {
    /** A server that starts a short run named ``runId`` and finishes it. */
    function serveRun(runId: string) {
      server.on('connection', (socket) => {
        socket.send(JSON.stringify({ type: 'ready' }));
        socket.on('message', (raw: unknown) => {
          const msg = JSON.parse(String(raw)) as { type: string };
          if (msg.type !== 'start_tds') return;
          socket.send(
            JSON.stringify({
              type: 'stream_start',
              run_id: runId,
              metadata: {
                schema_version: '2.0',
                decimation: {
                  algorithm: 'mean',
                  mode: 'mean',
                  source_rate_hz: null,
                  output_rate_hz: 30,
                  fixed_step: null,
                },
                vars: ['bus_v'],
                var_columns: ['Bus_1_v'],
              },
            }),
          );
          socket.send(
            JSON.stringify({
              type: 'done',
              run_id: runId,
              converged: true,
              final_t: 5,
              callpert_count: 0,
            }),
          );
          socket.close({ code: 1000 });
        });
      });
    }

    beforeEach(() => {
      useLayoutStore.setState({ ...DEFAULT_LAYOUT });
      fetchSpy.mockImplementation(() => Promise.resolve(jsonResponse({}, 200)));
    });

    afterEach(() => {
      useLayoutStore.setState({ ...DEFAULT_LAYOUT });
    });

    it('opens the Results bar on Plot when a run starts, and leaves the System bar alone', async () => {
      seedReady();
      useLayoutStore.setState({
        activeBottomDrawerTab: 'lines',
        activeResultsTab: 'pf',
        resultsCollapsed: true,
        bottomDrawerCollapsed: true,
      });
      serveRun('run-route');

      const { Wrapper } = makeWrapper();
      render(<RunButton />, { wrapper: Wrapper });
      await userEvent.click(screen.getByTestId('run-mode-tds'));
      await userEvent.click(screen.getByTestId('run-tds-button'));
      await waitFor(() => {
        expect(useRunsStore.getState().runs['run-route']?.state).toBe('done');
      });

      const layout = useLayoutStore.getState();
      expect(layout.activeResultsTab).toBe('plot');
      expect(layout.resultsCollapsed).toBe(false);
      expect(layout.activeBottomDrawerTab).toBe('lines');
      expect(layout.bottomDrawerCollapsed).toBe(true);
    });

    it('does not move the drawer for a run that never started', async () => {
      seedReady({ withDisturbances: true });
      useLayoutStore.setState({ activeBottomDrawerTab: 'buses' });
      fetchSpy.mockImplementation(() =>
        Promise.resolve(jsonResponse({ detail: 'no such bus', title: 'Unprocessable' }, 422)),
      );

      const { Wrapper } = makeWrapper();
      render(<RunButton />, { wrapper: Wrapper });
      await userEvent.click(screen.getByTestId('run-tds-button'));
      await waitFor(() => expect(toastErrorMock).toHaveBeenCalled());

      expect(useLayoutStore.getState().activeBottomDrawerTab).toBe('buses');
    });
  });

  it('disturbance commit 422 surfaces inline error toast and does NOT open WS', async () => {
    seedReady({ withDisturbances: true });
    let wsOpened = false;
    server.on('connection', () => {
      wsOpened = true;
    });
    fetchSpy.mockImplementation((input) => {
      const url = typeof input === 'string' ? input : ((input as Request).url ?? String(input));
      if (url.includes('/disturbances')) {
        return Promise.resolve(
          jsonResponse(
            { title: 'Unprocessable Entity', status: 422, detail: 'unknown bus_idx 99' },
            422,
          ),
        );
      }
      return Promise.resolve(jsonResponse({}, 200));
    });

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-tds-button'));

    await waitFor(() =>
      expect(toastErrorMock).toHaveBeenCalledWith(
        'TDS error',
        expect.objectContaining({
          description: expect.stringMatching(/unknown bus_idx 99/),
        }),
      ),
    );
    await tick(20);
    expect(wsOpened).toBe(false);
  });

  it('takes back what the last run left, with every edit kept, before it posts the disturbances', async () => {
    seedReady({ withDisturbances: true, topologyState: 'committed', edited: true });
    const calls: string[] = [];
    fakeSubstrate(fetchSpy, calls);
    serveShortRun(server, 'run-after-pf');

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-tds-button'));

    await waitFor(() => {
      expect(useRunsStore.getState().runs['run-after-pf']?.state).toBe('done');
    });
    // The operating point is read once the run is over.
    await waitFor(() => {
      expect(calls).toEqual(['reload:keep', 'disturbances:200', 'operating-point']);
    });
    // The case is the one the user sees, so there is nothing to say about it.
    expect(toastInfoMock).not.toHaveBeenCalled();
    expect(toastWarningMock).not.toHaveBeenCalled();
    expect(toastErrorMock).not.toHaveBeenCalled();
    expect(useDisturbanceStore.getState().committed).toBe(true);
    expect(useCaseStore.getState().topology?.state).toBe('pre-setup');
  });

  it('a pre-setup topology commits straight away, with no reload', async () => {
    seedReady({ withDisturbances: true, topologyState: 'pre-setup' });
    const calls: string[] = [];
    // The substrate really is pre-setup here, so the commit goes through.
    fetchSpy.mockImplementation((input) => {
      const url = typeof input === 'string' ? input : ((input as Request).url ?? String(input));
      if (url.includes('/disturbances')) {
        calls.push('disturbances:200');
        return Promise.resolve(
          jsonResponse({ accepted: [{ kind: 'fault', idx: 'Fault_0' }] }, 200),
        );
      }
      if (url.includes('/reload')) calls.push('reload');
      return Promise.resolve(jsonResponse({}, 200));
    });
    serveShortRun(server, 'run-fresh');

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-tds-button'));

    await waitFor(() => {
      expect(useRunsStore.getState().runs['run-fresh']?.state).toBe('done');
    });
    expect(calls).toEqual(['disturbances:200']);
    expect(toastInfoMock).not.toHaveBeenCalled();
  });

  it('starts at 0 s after an earlier run with no disturbance to post either', async () => {
    seedReady({ topologyState: 'committed' });
    const calls: string[] = [];
    fakeSubstrate(fetchSpy, calls);
    serveShortRun(server, 'run-free-committed');

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    await userEvent.click(screen.getByTestId('run-tds-button'));

    await waitFor(() => {
      expect(useRunsStore.getState().runs['run-free-committed']?.state).toBe('done');
    });
    // Without the reload the run would carry on from where the last one ended.
    await waitFor(() => {
      expect(calls).toEqual(['reload:keep', 'operating-point']);
    });
  });

  /**
   * Run TDS with a disturbance on a pre-setup case, with the topology query
   * mounted the way the app mounts it. The substrate commits setup() when a run
   * starts, as the worker does, and returns no topology for the stream, so only
   * the client's refresh at the end of the run can tell the topology about it.
   */
  async function startTdsRun(
    calls: string[],
    substrateOpts: { singleFlight?: boolean; holdOperatingPoint?: boolean } = {},
  ) {
    seedReady({ withDisturbances: true, topologyState: 'pre-setup' });
    const substrate = fakeSubstrate(fetchSpy, calls, {
      ...substrateOpts,
      committed: false,
    });
    let started = 0;
    serveShortRun(
      server,
      () => `run-${(started += 1)}`,
      () => substrate.setCommitted(true),
    );
    const { Wrapper, client } = makeWrapper();
    // Seed the cache as the case load does, so mounting the query is no fetch.
    client.setQueryData(queryKeys.topology(parseSessionId(SESSION_ID)), topologyBody('pre-setup'));
    render(
      <>
        <TopologyMirror />
        <RunButton />
      </>,
      { wrapper: Wrapper },
    );
    await userEvent.click(screen.getByTestId('run-tds-button'));
    await waitFor(() => {
      expect(useRunsStore.getState().runs['run-1']?.state).toBe('done');
    });
    return substrate;
  }

  async function runTdsOnce(calls: string[]) {
    const substrate = await startTdsRun(calls);
    // The topology is read again once the run is over.
    await waitFor(() => {
      expect(useCaseStore.getState().topology?.state).toBe('committed');
    });
    return substrate;
  }

  it('a second run holds the disturbances once and not twice, and keeps the first in the history', async () => {
    const calls: string[] = [];
    useRunsStore.setState({ runCount: 0 });
    const substrate = await runTdsOnce(calls);
    expect(calls).toEqual(['disturbances:200', 'operating-point', 'topology']);

    await userEvent.click(screen.getByTestId('run-tds-button'));
    await waitFor(() => {
      expect(useRunsStore.getState().runs['run-2']?.state).toBe('done');
    });

    // The second run's end reads the topology again.
    await waitFor(() => {
      expect(calls).toEqual([
        'disturbances:200',
        'operating-point',
        'topology',
        'reload:keep',
        'disturbances:200',
        'operating-point',
        'topology',
      ]);
    });
    expect(substrate.held()).toBe(1);
    const { runs, activeRunId } = useRunsStore.getState();
    expect([runs['run-1']?.ordinal, runs['run-2']?.ordinal]).toEqual([1, 2]);
    expect(activeRunId).toBe('run-2');
    expect(toastErrorMock).not.toHaveBeenCalled();
  });

  it('reads the topology after the operating point, not beside it, on a substrate that serves one read at a time', async () => {
    const calls: string[] = [];
    const substrate = await startTdsRun(calls, { singleFlight: true, holdOperatingPoint: true });

    // The operating point is the read in flight. The topology waits for it
    // instead of going out beside it and being refused as busy.
    await waitFor(() => {
      expect(calls).toContain('operating-point');
    });
    await tick(20);
    expect(calls).toEqual(['disturbances:200', 'operating-point']);

    substrate.releaseOperatingPoint();
    await waitFor(() => {
      expect(useCaseStore.getState().topology?.state).toBe('committed');
    });
    expect(calls).toEqual(['disturbances:200', 'operating-point', 'topology']);

    // The next run takes back what this one left, and commits once.
    await userEvent.click(screen.getByTestId('run-tds-button'));
    await waitFor(() => {
      expect(useRunsStore.getState().runs['run-2']?.state).toBe('done');
    });
    await waitFor(() => {
      expect(calls).toEqual([
        'disturbances:200',
        'operating-point',
        'topology',
        'reload:keep',
        'disturbances:200',
        'operating-point',
        'topology',
      ]);
    });
    expect(toastErrorMock).not.toHaveBeenCalled();
  });

  it('a refused commit surfaces the error and does not open the WS', async () => {
    seedReady({ withDisturbances: true, topologyState: 'pre-setup' });
    const calls: string[] = [];
    fetchSpy.mockImplementation((input) => {
      const url = typeof input === 'string' ? input : ((input as Request).url ?? String(input));
      if (url.includes('/reload')) {
        calls.push('reload');
        return Promise.resolve(jsonResponse(topologyBody('pre-setup'), 200));
      }
      if (url.includes('/disturbances')) {
        calls.push('disturbances:409');
        return Promise.resolve(
          jsonResponse(
            {
              title: 'Conflict',
              status: 409,
              detail: 'the worker of this session has died',
              recovery: { kind: 'reload-case', label: 'Reload case' },
            },
            409,
          ),
        );
      }
      return Promise.resolve(jsonResponse({}, 200));
    });
    let wsOpened = false;
    server.on('connection', () => {
      wsOpened = true;
    });

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-tds-button'));

    await waitFor(() =>
      expect(toastErrorMock).toHaveBeenCalledWith(
        'TDS error',
        expect.objectContaining({
          description: expect.stringMatching(
            /Could not commit disturbances: the worker of this session has died/,
          ),
        }),
      ),
    );
    await tick(20);
    expect(calls).toEqual(['disturbances:409']);
    expect(wsOpened).toBe(false);
    expect(toastErrorMock).toHaveBeenCalledTimes(1);
    // The button is usable again for another try.
    expect(screen.getByTestId('run-tds-button')).toBeEnabled();
  });

  it('a failed reload surfaces the error and neither commits nor opens the WS', async () => {
    seedReady({ withDisturbances: true, topologyState: 'committed' });
    const calls: string[] = [];
    fakeSubstrate(fetchSpy, calls, { reloadFails: true });
    let wsOpened = false;
    server.on('connection', () => {
      wsOpened = true;
    });

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-tds-button'));

    await waitFor(() =>
      expect(toastErrorMock).toHaveBeenCalledWith(
        'TDS error',
        expect.objectContaining({
          description: expect.stringMatching(/no case has been loaded/),
        }),
      ),
    );
    await tick(20);
    expect(calls).toEqual(['reload:409']);
    expect(wsOpened).toBe(false);
    // The button is usable again for another try.
    expect(screen.getByTestId('run-tds-button')).toBeEnabled();
  });

  it('WS run_not_found (close 4404) shows a non-modal warning toast', async () => {
    seedReady();
    useDisturbanceStore.setState({
      disturbances: [],
      dirty: false,
      committed: false,
      leftovers: false,
      adopted: false,
    });
    fetchSpy.mockImplementation(() => Promise.resolve(jsonResponse({}, 200)));
    server.on('connection', (socket) => {
      socket.close({ code: 4404, reason: 'session not found' });
    });

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    await userEvent.click(screen.getByTestId('run-tds-button'));

    await waitFor(() =>
      expect(toastWarningMock).toHaveBeenCalledWith(expect.stringMatching(/no longer available/i)),
    );
  });

  /** Run a TDS whose server answers ``start_tds`` with a run that is cut off by ``resync``. */
  async function runCutOffByResync(resync: Record<string, unknown>): Promise<void> {
    seedReady();
    useDisturbanceStore.setState({
      disturbances: [],
      dirty: false,
      committed: false,
      leftovers: false,
      adopted: false,
    });
    fetchSpy.mockImplementation(() => Promise.resolve(jsonResponse({}, 200)));
    server.on('connection', (socket) => {
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        const msg = JSON.parse(String(raw)) as { type: string };
        if (msg.type === 'start_tds') {
          socket.send(
            JSON.stringify({
              type: 'stream_start',
              run_id: 'run-resync',
              metadata: {
                schema_version: '2.0',
                vars: ['bus_v'],
                var_columns: ['Bus_1_v'],
              },
            }),
          );
          socket.send(JSON.stringify({ type: 'resync', run_id: 'run-resync', ...resync }));
          socket.close({ code: 1000 });
        }
      });
    });

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    await userEvent.click(screen.getByTestId('run-tds-button'));
  }

  it('WS resync (buffer evicted) shows a non-modal warning toast', async () => {
    await runCutOffByResync({ current_seq: 50, cause: 'buffer_evicted', reason: 'buffer evicted' });

    await waitFor(() =>
      expect(toastWarningMock).toHaveBeenCalledWith(expect.stringMatching(/connection dropped/i)),
    );
  });

  it('WS resync for a client that fell behind the run says so, not that the connection dropped', async () => {
    await runCutOffByResync({
      current_seq: 9000,
      cause: 'client_lagged',
      reason: 'the client fell too far behind the run and missed frames',
    });

    await waitFor(() =>
      expect(toastWarningMock).toHaveBeenCalledWith(
        expect.stringMatching(/fell too far behind the run and missed frames/i),
      ),
    );
    expect(toastWarningMock).toHaveBeenCalledTimes(1);
    expect(toastWarningMock).not.toHaveBeenCalledWith(expect.stringMatching(/connection dropped/i));
    expect(toastErrorMock).not.toHaveBeenCalled();
  });
});

describe('<RunButton /> — tds_config_overrides wire merge (Unit 14/16)', () => {
  let fetchSpy: MockInstance<typeof fetch>;
  let server: MockServerHandle;

  /**
   * Drive a TDS run to the point the client emits ``start_tds`` and return
   * the payload's ``tds_config_overrides`` field (or ``undefined`` when the
   * key is absent). This is the load-bearing wire decision the store-level
   * tests never exercise: the RunButton merge of the structured QNDF preset
   * with the free-form editor dict + the trapezoidal/empty gating.
   */
  async function captureStartTds(): Promise<Record<string, unknown>> {
    seedReady();
    useDisturbanceStore.setState({
      disturbances: [],
      dirty: false,
      committed: false,
      leftovers: false,
      adopted: false,
    });
    fetchSpy.mockImplementation(() => Promise.resolve(jsonResponse({}, 200)));

    const captured: { value: Record<string, unknown>; seen: boolean } = { value: {}, seen: false };
    server.on('connection', (socket) => {
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        const msg = JSON.parse(String(raw)) as Record<string, unknown>;
        if (msg.type === 'start_tds') {
          captured.value = msg;
          captured.seen = true;
          socket.close({ code: 1000 });
        }
      });
    });

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    await userEvent.click(screen.getByTestId('run-tds-button'));
    await waitFor(() => expect(captured.seen).toBe(true));
    return captured.value;
  }

  async function captureStartTdsOverrides(): Promise<unknown> {
    return (await captureStartTds()).tds_config_overrides;
  }

  beforeEach(async () => {
    installMockWebSocket();
    fetchSpy = vi.spyOn(globalThis as unknown as { fetch: typeof fetch }, 'fetch');
    useRunsStore.setState({
      runs: {},
      activeRunId: null,
      memoryBudgetBytes: DEFAULT_MEMORY_BUDGET_BYTES,
    });
    server = new MockServer(`ws://${WS_HOST}/api/ws/${SESSION_ID}`) as unknown as MockServerHandle;
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsIntegrator('trapezoidal');
    useUiStore.getState().resetTdsToleranceOverrides();
    useUiStore.getState().resetTdsConfigOverrides();
  });

  afterEach(async () => {
    server.stop();
    fetchSpy.mockRestore();
    restoreWebSocket();
    useSessionStore.setState({ sessionId: null });
    useCaseStore.setState({
      selection: null,
      topology: null,
      layoutSidecar: null,
      selectedElement: null,
    });
    useDisturbanceStore.setState({
      disturbances: [],
      dirty: false,
      committed: false,
      leftovers: false,
      adopted: false,
    });
    useRunsStore.setState({
      runs: {},
      activeRunId: null,
      memoryBudgetBytes: DEFAULT_MEMORY_BUDGET_BYTES,
    });
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsIntegrator('trapezoidal');
    useUiStore.getState().resetTdsToleranceOverrides();
    useUiStore.getState().resetTdsConfigOverrides();
  });

  it('trapezoidal + empty editor → no tds_config_overrides key on the wire', async () => {
    // Defaults already trapezoidal + empty editor.
    const overrides = await captureStartTdsOverrides();
    expect(overrides).toBeUndefined();
  });

  it('qndf + empty editor → only the structured rtol/atol/max_step preset', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsIntegrator('qndf-auto');
    const overrides = await captureStartTdsOverrides();
    expect(overrides).toEqual({ rtol: 1e-3, atol: 1e-6, max_step: 0.05 });
  });

  it('qndf + free-form key → editor dict merged on top of the preset', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsIntegrator('qndf-auto');
    useUiStore.getState().setTdsConfigOverrides({ tol: 1e-5 });
    const overrides = await captureStartTdsOverrides();
    expect(overrides).toEqual({ rtol: 1e-3, atol: 1e-6, max_step: 0.05, tol: 1e-5 });
  });

  it('collision: an editor key wins over the structured preset value', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsIntegrator('qndf-auto');
    useUiStore.getState().setTdsConfigOverrides({ rtol: 5e-4 });
    const overrides = await captureStartTdsOverrides();
    expect((overrides as Record<string, number>).rtol).toBe(5e-4);
  });

  it('trapezoidal + free-form key → just the editor dict (no preset)', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsConfigOverrides({ max_iter: 25 });
    const overrides = await captureStartTdsOverrides();
    expect(overrides).toEqual({ max_iter: 25 });
  });

  it('no ANDES variables picked → no dae_vars key on the wire', async () => {
    const start = await captureStartTds();
    expect(start).not.toHaveProperty('dae_vars');
  });

  it('ANDES variables picked → sent as dae_vars, in the order picked, beside the groups', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsConfig({ daeVars: ['vf GENROU 2', 'omega GENROU 1'] });
    try {
      const start = await captureStartTds();
      expect(start.dae_vars).toEqual(['vf GENROU 2', 'omega GENROU 1']);
      expect(start.vars).toEqual(['bus_v', 'gen_state']);
    } finally {
      useUiStore.getState().setTdsConfig({ daeVars: [] });
    }
  });

  const DROOP = {
    type: 'droop' as const,
    model: 'ESD1',
    idx: 1,
    frequency: 'coi' as const,
    period: 0.1,
    t_start: 0,
    ramp: null,
    gain: 50,
    deadband: 0.02,
    p_max: null,
  };
  const DROOP_ENTRY = { spec: DROOP, record: ['Pext ESD1 1', 'Ipout_y ESD1 1', 'pIG_y ESD1 1'] };

  it('no frequency controllers set → no controllers key on the wire', async () => {
    const start = await captureStartTds();
    expect(start).not.toHaveProperty('controllers');
  });

  it('frequency controllers set → sent as controllers, with the variables that show them at work', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore
      .getState()
      .setTdsConfig({ daeVars: ['omega GENROU 1', 'Pext ESD1 1'], controllers: [DROOP_ENTRY] });
    try {
      const start = await captureStartTds();
      // What the substrate is sent is the controller alone, not what the UI keeps beside it.
      expect(start.controllers).toEqual([DROOP]);
      // The user's own picks first, then the controller's, each once.
      expect(start.dae_vars).toEqual([
        'omega GENROU 1',
        'Pext ESD1 1',
        'Ipout_y ESD1 1',
        'pIG_y ESD1 1',
      ]);
    } finally {
      useUiStore.getState().setTdsConfig({ daeVars: [], controllers: [] });
    }
  });

  it('a run with controllers → what each did is kept beside them and said once', async () => {
    const { useUiStore } = await import('@/store/ui');
    seedReady();
    useDisturbanceStore.setState({
      disturbances: [],
      dirty: false,
      committed: false,
      leftovers: false,
      adopted: false,
    });
    fetchSpy.mockImplementation(() => Promise.resolve(jsonResponse({}, 200)));
    useUiStore.getState().setTdsConfig({ controllers: [DROOP_ENTRY] });
    const did = {
      type: 'droop',
      model: 'ESD1',
      idx: 1,
      samples: 50,
      first_action_t: 1.1001,
      released_t: null,
      peak_command: 15.9,
      final_command: 15.5,
    };
    server.on('connection', (socket) => {
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        const msg = JSON.parse(String(raw)) as { type: string };
        if (msg.type !== 'start_tds') return;
        socket.send(
          JSON.stringify({
            type: 'stream_start',
            run_id: 'run-ctl-1',
            metadata: { schema_version: '2.0', vars: ['bus_v'], var_columns: ['Bus_1_v'] },
          }),
        );
        socket.send(
          JSON.stringify({
            type: 'done',
            run_id: 'run-ctl-1',
            converged: true,
            final_t: 5,
            controllers: [did],
          }),
        );
        socket.close({ code: 1000 });
      });
    });

    try {
      const { Wrapper } = makeWrapper();
      render(<RunButton />, { wrapper: Wrapper });
      await userEvent.click(screen.getByTestId('run-mode-tds'));
      await userEvent.click(screen.getByTestId('run-tds-button'));
      await waitFor(() => {
        expect(useRunsStore.getState().runs['run-ctl-1']?.state).toBe('done');
      });

      expect(useUiStore.getState().tdsControllerResults).toEqual([did]);
      const saying = () =>
        toastInfoMock.mock.calls.filter(([title]) => title === 'Frequency control') as [
          string,
          { description: string },
        ][];
      // The words for it are loaded with the first run that needs them.
      await waitFor(() => expect(saying()).toHaveLength(1));
      const said = saying()[0];
      expect(said?.[1].description).toContain(
        'Droop on ESD1 1 acted from t = 1.1 s, peaked at 15.9 MW, 15.5 MW at the end.',
      );
      // It says where to look: the plot's ANDES variables and the Messages tab.
      expect(said?.[1].description).toContain('Pext');
      expect(said?.[1].description).toContain('Messages');
    } finally {
      useUiStore.getState().setTdsConfig({ controllers: [] });
    }
  });

  it('a run whose controllers were changed while it went → its results are dropped', async () => {
    const { useUiStore } = await import('@/store/ui');
    seedReady();
    useDisturbanceStore.setState({
      disturbances: [],
      dirty: false,
      committed: false,
      leftovers: false,
      adopted: false,
    });
    fetchSpy.mockImplementation(() => Promise.resolve(jsonResponse({}, 200)));
    useUiStore.getState().setTdsConfig({ controllers: [DROOP_ENTRY] });
    // The run stays open until the test ends it.
    let endRun: () => void = () => undefined;
    server.on('connection', (socket) => {
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        const msg = JSON.parse(String(raw)) as { type: string };
        if (msg.type !== 'start_tds') return;
        socket.send(
          JSON.stringify({
            type: 'stream_start',
            run_id: 'run-ctl-2',
            metadata: { schema_version: '2.0', vars: ['bus_v'], var_columns: ['Bus_1_v'] },
          }),
        );
        endRun = () => {
          socket.send(
            JSON.stringify({
              type: 'done',
              run_id: 'run-ctl-2',
              converged: true,
              final_t: 5,
              // What the droop the run was started with did.
              controllers: [
                {
                  type: 'droop',
                  model: 'ESD1',
                  idx: 1,
                  samples: 50,
                  first_action_t: 1.1001,
                  released_t: null,
                  peak_command: 15.9,
                  final_command: 15.5,
                },
              ],
            }),
          );
          socket.close({ code: 1000 });
        };
      });
    });

    try {
      const { Wrapper } = makeWrapper();
      render(<RunButton />, { wrapper: Wrapper });
      await userEvent.click(screen.getByTestId('run-mode-tds'));
      await userEvent.click(screen.getByTestId('run-tds-button'));
      await waitFor(() => {
        expect(useRunsStore.getState().runs['run-ctl-2']).toBeDefined();
      });

      // The list is edited while the run goes: it now holds another controller
      // in the place of the one the results are about.
      act(() => {
        useUiStore
          .getState()
          .setTdsConfig({ controllers: [{ ...DROOP_ENTRY, spec: { ...DROOP, gain: 80 } }] });
      });
      endRun();
      await waitFor(() => {
        expect(useRunsStore.getState().runs['run-ctl-2']?.state).toBe('done');
      });

      // Results line up with the list by position, so these belong to nothing in it.
      expect(useUiStore.getState().tdsControllerResults).toBeNull();
      expect(toastInfoMock).not.toHaveBeenCalledWith('Frequency control', expect.anything());
    } finally {
      useUiStore.getState().setTdsConfig({ controllers: [] });
    }
  });

  it('a run without controllers says nothing about frequency control', async () => {
    const { useUiStore } = await import('@/store/ui');
    seedReady();
    useDisturbanceStore.setState({
      disturbances: [],
      dirty: false,
      committed: false,
      leftovers: false,
      adopted: false,
    });
    fetchSpy.mockImplementation(() => Promise.resolve(jsonResponse({}, 200)));
    server.on('connection', (socket) => {
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        const msg = JSON.parse(String(raw)) as { type: string };
        if (msg.type !== 'start_tds') return;
        socket.send(
          JSON.stringify({
            type: 'stream_start',
            run_id: 'run-plain-1',
            metadata: { schema_version: '2.0', vars: ['bus_v'], var_columns: ['Bus_1_v'] },
          }),
        );
        socket.send(
          JSON.stringify({ type: 'done', run_id: 'run-plain-1', converged: true, final_t: 5 }),
        );
        socket.close({ code: 1000 });
      });
    });

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    await userEvent.click(screen.getByTestId('run-tds-button'));
    await waitFor(() => {
      expect(useRunsStore.getState().runs['run-plain-1']?.state).toBe('done');
    });

    expect(useUiStore.getState().tdsControllerResults).toBeNull();
    expect(toastInfoMock).not.toHaveBeenCalledWith('Frequency control', expect.anything());
  });
});

describe('<RunButton /> — integrator wire mapping (Unit 17)', () => {
  let fetchSpy: MockInstance<typeof fetch>;
  let server: MockServerHandle;

  /**
   * Drive a TDS run to the point the client emits ``start_tds`` and return
   * the whole payload, so each test can assert the ``integrator`` value and
   * exactly which override keys the frame carries.
   */
  async function captureStartTds(): Promise<Record<string, unknown>> {
    seedReady();
    useDisturbanceStore.setState({
      disturbances: [],
      dirty: false,
      committed: false,
      leftovers: false,
      adopted: false,
    });
    fetchSpy.mockImplementation(() => Promise.resolve(jsonResponse({}, 200)));

    const captured: { value: Record<string, unknown>; seen: boolean } = { value: {}, seen: false };
    server.on('connection', (socket) => {
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        const msg = JSON.parse(String(raw)) as Record<string, unknown>;
        if (msg.type === 'start_tds') {
          captured.value = msg;
          captured.seen = true;
          socket.close({ code: 1000 });
        }
      });
    });

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    await userEvent.click(screen.getByTestId('run-tds-button'));
    await waitFor(() => expect(captured.seen).toBe(true));
    return captured.value;
  }

  beforeEach(async () => {
    installMockWebSocket();
    fetchSpy = vi.spyOn(globalThis as unknown as { fetch: typeof fetch }, 'fetch');
    useRunsStore.setState({
      runs: {},
      activeRunId: null,
      memoryBudgetBytes: DEFAULT_MEMORY_BUDGET_BYTES,
    });
    server = new MockServer(`ws://${WS_HOST}/api/ws/${SESSION_ID}`) as unknown as MockServerHandle;
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsIntegrator('trapezoidal');
    useUiStore.getState().resetTdsToleranceOverrides();
    useUiStore.getState().resetTdsConfigOverrides();
  });

  afterEach(async () => {
    server.stop();
    fetchSpy.mockRestore();
    restoreWebSocket();
    useSessionStore.setState({ sessionId: null });
    useCaseStore.setState({
      selection: null,
      topology: null,
      layoutSidecar: null,
      selectedElement: null,
    });
    useDisturbanceStore.setState({
      disturbances: [],
      dirty: false,
      committed: false,
      leftovers: false,
      adopted: false,
    });
    useRunsStore.setState({
      runs: {},
      activeRunId: null,
      memoryBudgetBytes: DEFAULT_MEMORY_BUDGET_BYTES,
    });
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsIntegrator('trapezoidal');
    useUiStore.getState().resetTdsToleranceOverrides();
    useUiStore.getState().resetTdsConfigOverrides();
  });

  it('trapezoidal sends its own name and no tds_config_overrides key', async () => {
    const start = await captureStartTds();
    expect(start.integrator).toBe('trapezoidal');
    expect(start).not.toHaveProperty('tds_config_overrides');
  });

  it('backeuler sends its own name and no tolerance keys', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsIntegrator('backeuler');
    const start = await captureStartTds();
    expect(start.integrator).toBe('backeuler');
    expect(start).not.toHaveProperty('tds_config_overrides');
  });

  it('trap_adapt-auto sends trap_adapt with the Auto preset and no min_step', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsIntegrator('trap_adapt-auto');
    const start = await captureStartTds();
    expect(start.integrator).toBe('trap_adapt');
    expect(start.tds_config_overrides).toEqual({ rtol: 1e-3, atol: 1e-6, max_step: 0.05 });
  });

  it('an Auto choice never sends min_step, whatever the Manual draft holds', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsToleranceOverrides({ minStep: 0.0001 });
    useUiStore.getState().setTdsIntegrator('trap_adapt-auto');
    const start = await captureStartTds();
    expect(start.integrator).toBe('trap_adapt');
    expect(start.tds_config_overrides).toEqual({ rtol: 1e-3, atol: 1e-6, max_step: 0.05 });
  });

  it('qndf-auto never sends min_step either', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsToleranceOverrides({ minStep: 0.0001 });
    useUiStore.getState().setTdsIntegrator('qndf-auto');
    const start = await captureStartTds();
    expect(start.integrator).toBe('qndf');
    expect(start.tds_config_overrides).toEqual({ rtol: 1e-3, atol: 1e-6, max_step: 0.05 });
  });

  it('backeuler sends no tolerance keys even with a Manual draft in the store', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsToleranceOverrides({ rtol: 5e-4, minStep: 0.0001 });
    useUiStore.getState().setTdsIntegrator('backeuler');
    const start = await captureStartTds();
    expect(start.integrator).toBe('backeuler');
    expect(start).not.toHaveProperty('tds_config_overrides');
  });

  it('backeuler sends h as trapezoidal does', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsConfig({ h: 0.01 });
    useUiStore.getState().setTdsIntegrator('backeuler');
    try {
      const start = await captureStartTds();
      expect(start.integrator).toBe('backeuler');
      expect(start.h).toBe(0.01);
    } finally {
      useUiStore.getState().setTdsConfig({ h: null });
    }
  });

  it('a variable-step choice still sends h, as QNDF did before (the server ignores it)', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsConfig({ h: 0.01 });
    useUiStore.getState().setTdsIntegrator('trap_adapt-auto');
    try {
      const start = await captureStartTds();
      expect(start.integrator).toBe('trap_adapt');
      expect(start.h).toBe(0.01);
    } finally {
      useUiStore.getState().setTdsConfig({ h: null });
    }
  });

  it('the advanced editor still wins over a Manual min_step of the same key', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsIntegrator('trap_adapt-manual');
    useUiStore.getState().setTdsToleranceOverrides({ minStep: 0.0001 });
    useUiStore.getState().setTdsConfigOverrides({ min_step: 0.002, max_step: 0.01 });
    const start = await captureStartTds();
    expect(start.integrator).toBe('trap_adapt');
    expect(start.tds_config_overrides).toEqual({
      rtol: 1e-3,
      atol: 1e-6,
      max_step: 0.01,
      min_step: 0.002,
    });
  });

  it('trap_adapt-manual sends trap_adapt with the user values and min_step only above 0', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsIntegrator('trap_adapt-manual');
    useUiStore
      .getState()
      .setTdsToleranceOverrides({ rtol: 5e-4, atol: 2e-6, maxStep: 0.02, minStep: 0.0001 });
    const start = await captureStartTds();
    expect(start.integrator).toBe('trap_adapt');
    expect(start.tds_config_overrides).toEqual({
      rtol: 5e-4,
      atol: 2e-6,
      max_step: 0.02,
      min_step: 0.0001,
    });
  });

  it('a Manual min_step of 0 means not set and is never sent', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsIntegrator('qndf-manual');
    // The store default is minStep 0.
    const start = await captureStartTds();
    expect(start.integrator).toBe('qndf');
    expect(start.tds_config_overrides).toEqual({ rtol: 1e-3, atol: 1e-6, max_step: 0.05 });
  });

  it('qndf-auto sends qndf with the Auto preset, unchanged from before', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsIntegrator('qndf-auto');
    const start = await captureStartTds();
    expect(start.integrator).toBe('qndf');
    expect(start.tds_config_overrides).toEqual({ rtol: 1e-3, atol: 1e-6, max_step: 0.05 });
  });

  it('qndf-manual sends qndf with the user values and min_step when set', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsIntegrator('qndf-manual');
    useUiStore
      .getState()
      .setTdsToleranceOverrides({ rtol: 5e-4, atol: 2e-6, maxStep: 0.02, minStep: 1e-5 });
    const start = await captureStartTds();
    expect(start.integrator).toBe('qndf');
    expect(start.tds_config_overrides).toEqual({
      rtol: 5e-4,
      atol: 2e-6,
      max_step: 0.02,
      min_step: 1e-5,
    });
  });

  it('a load model left at its default sends no load_model key', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsLoadModel(null);
    const start = await captureStartTds();
    expect(start).not.toHaveProperty('load_model');
  });

  it('a load model the user picked is sent as load_model', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsLoadModel('power');
    try {
      const start = await captureStartTds();
      expect(start.load_model).toBe('power');
    } finally {
      useUiStore.getState().setTdsLoadModel(null);
    }
  });

  it('names the engine chosen for the run, and sends nothing it was not asked for', async () => {
    const { useUiStore } = await import('@/store/ui');
    useUiStore.getState().setTdsLoadModel(null);
    chooseEngines('tds', ['sienna'], engineEntry('andes'), engineEntry('sienna'));
    try {
      const start = await captureStartTds();
      expect(start.engine).toBe('sienna');
      expect(start).not.toHaveProperty('load_model');
      expect(start).not.toHaveProperty('dae_vars');
      expect(start).not.toHaveProperty('controllers');
      expect(start).not.toHaveProperty('tds_config_overrides');
    } finally {
      forgetEngines();
    }
  });
});

describe('<RunButton /> v0.2 — abort + reset', () => {
  let fetchSpy: MockInstance<typeof fetch>;
  let server: MockServerHandle;

  beforeEach(() => {
    installMockWebSocket();
    fetchSpy = vi.spyOn(globalThis as unknown as { fetch: typeof fetch }, 'fetch');
    useRunsStore.setState({
      runs: {},
      activeRunId: null,
      memoryBudgetBytes: DEFAULT_MEMORY_BUDGET_BYTES,
    });
    server = new MockServer(`ws://${WS_HOST}/api/ws/${SESSION_ID}`) as unknown as MockServerHandle;
  });

  afterEach(() => {
    server.stop();
    fetchSpy.mockRestore();
    restoreWebSocket();
    useSessionStore.setState({ sessionId: null });
    useCaseStore.setState({
      selection: null,
      topology: null,
      layoutSidecar: null,
      selectedElement: null,
    });
    useDisturbanceStore.setState({
      disturbances: [],
      dirty: false,
      committed: false,
      leftovers: false,
      adopted: false,
    });
    useRunsStore.setState({
      runs: {},
      activeRunId: null,
      memoryBudgetBytes: DEFAULT_MEMORY_BUDGET_BYTES,
    });
  });

  it('abort: click Stop run during streaming → POST /abort + abortedLocally flips', async () => {
    seedReady();
    useDisturbanceStore.setState({
      disturbances: [],
      dirty: false,
      committed: false,
      leftovers: false,
      adopted: false,
    });

    let abortPosted = false;
    fetchSpy.mockImplementation((input) => {
      const url = typeof input === 'string' ? input : ((input as Request).url ?? String(input));
      if (url.includes('/abort')) {
        abortPosted = true;
        return Promise.resolve(jsonResponse({ aborted: true }, 200));
      }
      return Promise.resolve(jsonResponse({}, 200));
    });

    const serverSocketRef: { current: ServerSocket | null } = { current: null };
    server.on('connection', (socket) => {
      serverSocketRef.current = socket;
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        const msg = JSON.parse(String(raw)) as { type: string };
        if (msg.type === 'start_tds') {
          socket.send(
            JSON.stringify({
              type: 'stream_start',
              run_id: 'run-abort',
              metadata: {
                schema_version: '2.0',
                vars: ['bus_v'],
                var_columns: ['Bus_1_v'],
              },
            }),
          );
          socket.send(arrowBatch([0.0, 0.01], { Bus_1_v: [1.0, 0.999] }));
          // Don't send done yet; wait for the abort signal.
        }
      });
    });

    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    await userEvent.click(screen.getByTestId('run-tds-button'));

    await waitFor(() => {
      expect(useRunsStore.getState().runs['run-abort']?.state).toBe('streaming');
    });
    // Button should now read "Stop run".
    expect(screen.getByTestId('run-tds-button')).toHaveTextContent(/stop run/i);

    await userEvent.click(screen.getByTestId('run-tds-button'));
    await waitFor(() => expect(abortPosted).toBe(true));
    await waitFor(() => {
      expect(useRunsStore.getState().runs['run-abort']?.abortedLocally).toBe(true);
    });

    // Substrate finishes the run with final_t < tf.
    serverSocketRef.current?.send(
      JSON.stringify({
        type: 'done',
        run_id: 'run-abort',
        converged: true,
        final_t: 0.01,
        callpert_count: 0,
      }),
    );
    serverSocketRef.current?.close({ code: 1000 });

    await waitFor(() => {
      expect(useRunsStore.getState().runs['run-abort']?.state).toBe('aborted');
    });
    // The button offers the next run.
    await waitFor(() => {
      expect(screen.getByTestId('run-tds-button')).toHaveTextContent('Run TDS');
    });
  });

  it('says "Stopping…" and cannot be pressed again once the run was asked to stop from elsewhere (Esc)', async () => {
    seedReady();
    // A disturbance makes TDS the mode (the mode switch is locked during a run).
    useDisturbanceStore.setState({
      disturbances: [
        { id: 'd1', spec: { kind: 'fault', bus_idx: '4', tf: 1, tc: 1.1, xf: 0.05, rf: 0 } },
      ],
      dirty: false,
      committed: true,
    });
    useRunsStore.setState({
      runs: {
        'run-esc': {
          runId: 'run-esc',
          startedAt: 1,
          tf: 5,
          tCurrent: 1,
          seqCount: 10,
          t: new Float64Array(0),
          columns: {},
          columnNames: [],
          state: 'streaming',
          connection: 'connected',
          // The Esc command's request succeeded; the run has not ended yet.
          abortedLocally: true,
          errorReason: null,
        },
      },
      activeRunId: 'run-esc',
      memoryBudgetBytes: DEFAULT_MEMORY_BUDGET_BYTES,
    });
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    const button = screen.getByTestId('run-tds-button');
    expect(button).toHaveTextContent(/stopping/i);
    expect(button).toBeDisabled();
  });
});

describe('<RunButton /> — Check initialisation (TDS-INIT)', () => {
  let fetchSpy: MockInstance<typeof fetch>;

  beforeEach(() => {
    fetchSpy = vi.spyOn(globalThis as unknown as { fetch: typeof fetch }, 'fetch');
    fetchSpy.mockImplementation(() => Promise.resolve(jsonResponse({}, 200)));
    tdsInitMutateMock.mockReset();
    tdsInitHandlers = {};
    tdsInitPending = false;
  });

  afterEach(() => {
    fetchSpy.mockRestore();
    tdsInitPending = false;
    tdsInitHandlers = {};
    useSessionStore.setState({ sessionId: null });
    useCaseStore.setState({
      selection: null,
      topology: null,
      layoutSidecar: null,
      selectedElement: null,
    });
    usePflowStore.setState({ lastRun: null, isRunning: false, error: null });
    useDisturbanceStore.setState({
      disturbances: [],
      dirty: false,
      committed: false,
      leftovers: false,
      adopted: false,
    });
    useRunsStore.setState({
      runs: {},
      activeRunId: null,
      memoryBudgetBytes: DEFAULT_MEMORY_BUDGET_BYTES,
    });
  });

  // Check initialisation is an entry of the run actions menu beside the Run
  // button, so each test opens the menu first. An entry that cannot be used is
  // marked `aria-disabled` (it stays focusable, with its reason under it), not
  // `disabled`.

  /** Open the run actions menu and give its Check initialisation entry. */
  async function openCheck(): Promise<HTMLElement> {
    await userEvent.click(screen.getByTestId('run-actions-trigger'));
    return screen.findByTestId('tds-init-check');
  }

  it('TDS mode, ready: the check is offered in the run actions menu', async () => {
    seedReady();
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    const button = await openCheck();
    expect(button).not.toHaveAttribute('aria-disabled');
    expect(button).toHaveTextContent('Check initialisation');
  });

  it('PF mode: neither the menu nor the check is rendered', () => {
    seedReady();
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    expect(screen.queryByTestId('run-actions-trigger')).not.toBeInTheDocument();
    expect(screen.queryByTestId('tds-init-check')).not.toBeInTheDocument();
  });

  it('no case loaded: the check is refused with the run button’s reason', async () => {
    // A disturbance puts the button in TDS mode even with no case behind it.
    useDisturbanceStore.setState({
      disturbances: [
        { id: 'd1', spec: { kind: 'fault', bus_idx: '4', tf: 1, tc: 1.1, xf: 0.05, rf: 0 } },
      ],
      dirty: false,
      committed: false,
    });
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    const button = await openCheck();
    expect(button).toHaveAttribute('aria-disabled', 'true');
    expect(button).toHaveAccessibleDescription(/No case loaded\./);
    expect(screen.getByTestId('tds-init-check-reason')).toHaveTextContent(/No case loaded/i);
    // A click on a refused entry does nothing.
    await userEvent.click(button);
    expect(tdsInitMutateMock).not.toHaveBeenCalled();
  });

  it('while the check is pending it says Checking…, and both are refused', async () => {
    seedReady();
    tdsInitPending = true;
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    // The menu's trigger says so too, as the menu is closed while the check runs.
    expect(screen.getByTestId('run-actions-trigger')).toHaveAccessibleName(
      'More run actions: checking the initialisation',
    );
    const check = await openCheck();
    expect(check).toHaveTextContent(/checking/i);
    expect(check).toHaveAttribute('aria-disabled', 'true');
    expect(screen.getByTestId('run-tds-button')).toBeDisabled();
  });

  it('while a TDS run streams, the check is refused and the run button still offers Stop run', async () => {
    seedReady();
    useDisturbanceStore.setState({
      disturbances: [
        { id: 'd1', spec: { kind: 'fault', bus_idx: '4', tf: 1, tc: 1.1, xf: 0.05, rf: 0 } },
      ],
      dirty: false,
      committed: true,
    });
    useRunsStore.setState({
      runs: {
        'run-live': {
          runId: 'run-live',
          startedAt: 1,
          tf: 5,
          tCurrent: 1,
          seqCount: 10,
          t: new Float64Array(0),
          columns: {},
          columnNames: [],
          state: 'streaming',
          connection: 'connected',
          abortedLocally: false,
          errorReason: null,
        },
      },
      activeRunId: 'run-live',
      memoryBudgetBytes: DEFAULT_MEMORY_BUDGET_BYTES,
    });
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    const primary = screen.getByTestId('run-tds-button');
    expect(primary).toHaveTextContent(/^stop run$/i);
    expect(primary).toBeEnabled();
    const check = await openCheck();
    expect(check).toHaveAttribute('aria-disabled', 'true');
    expect(check).toHaveAccessibleDescription(
      /Wait for the time-domain run to finish, or stop it\./,
    );
  });

  it('a finished run leaves the check offered', async () => {
    seedReady();
    useDisturbanceStore.setState({
      disturbances: [
        { id: 'd1', spec: { kind: 'fault', bus_idx: '4', tf: 1, tc: 1.1, xf: 0.05, rf: 0 } },
      ],
      dirty: false,
      committed: true,
    });
    useRunsStore.setState({
      runs: {
        'run-done': {
          runId: 'run-done',
          startedAt: 1,
          tf: 5,
          tCurrent: 5,
          seqCount: 100,
          t: new Float64Array(0),
          columns: {},
          columnNames: [],
          state: 'done',
          connection: 'connected',
          abortedLocally: false,
          errorReason: null,
        },
      },
      activeRunId: 'run-done',
      memoryBudgetBytes: DEFAULT_MEMORY_BUDGET_BYTES,
    });
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    const check = await openCheck();
    expect(check).not.toHaveAttribute('aria-disabled');
  });

  it('click sends no testInit key, so the default request is unchanged', async () => {
    seedReady();
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    await userEvent.click(await openCheck());
    expect(tdsInitMutateMock).toHaveBeenCalledTimes(1);
    const [vars] = tdsInitMutateMock.mock.calls[0] as [Record<string, unknown>, unknown];
    expect(vars).toEqual({ sessionId: SESSION_ID, leaveOutUnsupported: false });
    expect(vars).not.toHaveProperty('testInit');
  });

  it('the check can be asked for from the keyboard', async () => {
    seedReady();
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    screen.getByTestId('run-actions-trigger').focus();
    await userEvent.keyboard('{Enter}');
    const check = await screen.findByTestId('tds-init-check');
    await waitFor(() => expect(check).toHaveFocus());
    await userEvent.keyboard('{Enter}');
    expect(tdsInitMutateMock).toHaveBeenCalledTimes(1);
  });

  it('the result dialog loads on first open: nothing of it is mounted until a check answers', async () => {
    seedReady();
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    expect(screen.queryByTestId('tds-init-dialog')).not.toBeInTheDocument();
    await userEvent.click(await openCheck());
    expect(screen.queryByTestId('tds-init-dialog')).not.toBeInTheDocument();
    act(() => {
      tdsInitHandlers.onSuccess?.(TDS_INIT_OK);
    });
    expect(await screen.findByTestId('tds-init-dialog')).toBeInTheDocument();
  });

  it('a successful check opens the dialog with the result and leaves Run TDS enabled', async () => {
    seedReady();
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    await userEvent.click(await openCheck());
    act(() => {
      tdsInitHandlers.onSuccess?.(TDS_INIT_OK);
    });
    expect(await screen.findByTestId('tds-init-dialog')).toBeInTheDocument();
    expect(screen.getByTestId('tds-init-verdict')).toHaveTextContent(
      'Every dynamic model starts at a steady state.',
    );
    expect(screen.getByTestId('run-tds-button')).toBeEnabled();
  });

  it('a 422 opens the dialog with the server’s detail and fires no toast', async () => {
    seedReady();
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    await userEvent.click(await openCheck());
    const error = new ProblemDetailsError({
      type: 'about:blank',
      title: 'Unprocessable Entity',
      status: 422,
      detail: 'the system is already initialised',
      instance: null,
    });
    act(() => {
      tdsInitHandlers.onError?.(error);
    });
    expect(await screen.findByTestId('tds-init-dialog')).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByTestId('tds-init-error')).toHaveTextContent(
        'The initialisation could not be checked: the system is already initialised',
      ),
    );
    expect(toastErrorMock).not.toHaveBeenCalled();
  });

  it('a non-ProblemDetails failure opens the dialog with the generic line and toasts it', async () => {
    seedReady();
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    await userEvent.click(await openCheck());
    act(() => {
      tdsInitHandlers.onError?.(new Error('socket hang up'));
    });
    expect(await screen.findByTestId('tds-init-dialog')).toBeInTheDocument();
    expect(screen.getByTestId('tds-init-error')).toHaveTextContent(
      'The initialisation could not be checked:',
    );
    expect(toastErrorMock).toHaveBeenCalledWith(
      'Initialisation check failed',
      expect.objectContaining({ description: expect.stringContaining('socket hang up') }),
    );
  });

  it('after a successful check, another can be asked for', async () => {
    seedReady();
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    await userEvent.click(await openCheck());
    act(() => {
      tdsInitHandlers.onSuccess?.(TDS_INIT_OK);
    });
    await screen.findByTestId('tds-init-dialog');
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByTestId('tds-init-dialog')).not.toBeInTheDocument());
    const check = await openCheck();
    expect(check).not.toHaveAttribute('aria-disabled');
    expect(screen.getByTestId('run-tds-button')).toBeEnabled();
    await userEvent.click(check);
    expect(tdsInitMutateMock).toHaveBeenCalledTimes(2);
  });

  it('the dialog gives the focus back to the menu’s trigger when it closes', async () => {
    seedReady();
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    await userEvent.click(await openCheck());
    act(() => {
      tdsInitHandlers.onSuccess?.(TDS_INIT_OK);
    });
    await userEvent.click(await screen.findByTestId('tds-init-close'));
    await waitFor(() => expect(screen.queryByTestId('tds-init-dialog')).not.toBeInTheDocument());
    // The entry is in a menu that closed, so its trigger, beside the Run button, has
    // the focus, and the entry is one key away.
    expect(screen.getByTestId('run-actions-trigger')).toHaveFocus();
  });

  it('a refused check (422) leaves the check offered and marks nothing as set up', async () => {
    seedReady();
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    await userEvent.click(screen.getByTestId('run-mode-tds'));
    await userEvent.click(await openCheck());
    act(() => {
      tdsInitHandlers.onError?.(
        new ProblemDetailsError({
          type: 'about:blank',
          title: 'Unprocessable Entity',
          status: 422,
          detail: 'power flow did not converge; TDS cannot begin',
          instance: null,
        }),
      );
    });
    await screen.findByTestId('tds-init-dialog');
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByTestId('tds-init-dialog')).not.toBeInTheDocument());
    expect(await openCheck()).not.toHaveAttribute('aria-disabled');
    expect(useCaseStore.getState().topology?.state).toBe('pre-setup');
  });

  it('a run asked for by a command while the check runs is held back', async () => {
    seedReady({ withDisturbances: true });
    tdsInitPending = true;
    useRunModeStore.setState({ runRequest: null });
    const { Wrapper } = makeWrapper();
    render(<RunButton />, { wrapper: Wrapper });
    act(() => useRunModeStore.getState().requestRun('tds'));
    await waitFor(() =>
      expect(toastInfoMock).toHaveBeenCalledWith('A run is already in progress', expect.anything()),
    );
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});
