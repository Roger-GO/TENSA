/**
 * `RunStream` tests — drive the WS state machine end-to-end via
 * ``mock-socket``. We never inject a fake WebSocket constructor at the
 * Node global level (other tests would see the change); instead, the
 * production ``WebSocket`` ctor is swapped into ``RunStream.deps`` per
 * test.
 */
// mock-socket doesn't ship type declarations; ``allowJs`` resolution
// gives the imports an ``any`` shape that we narrow at the use sites.
import { Server as MockServer, WebSocket as MockWebSocket } from 'mock-socket';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Mock } from 'vitest';
import { RunStream, loadArrowDecoder } from '@/streaming/RunStream';
import { useRunsStore, DEFAULT_MEMORY_BUDGET_BYTES } from '@/store/runs';
import * as outOfStep from '@/lib/outOfStep';
import * as runAbout from '@/lib/runAbout';
import { arrowFrame } from '../helpers/frames';

// The decoder is a lazily loaded chunk that a run waits for before it sends its
// command. Load it once up front so the tick-based waits below measure the
// protocol and not the first import (RunStreamArrowLoad.test.ts covers the wait).
beforeAll(async () => {
  await loadArrowDecoder();
});

const WS_URL = 'ws://localhost:1234';
const SESSION_ID = 'sess-abc';
const FULL_URL = `${WS_URL}/api/ws/${SESSION_ID}`;

/** Build one frame (= one WS binary message): ``t`` plus the values, by position. */
function batch(t: number[], cols: Record<string, number[]>): ArrayBuffer {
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

function freshServer(url: string = FULL_URL): MockServerHandle {
  // ``mock-socket``'s ``Server`` records every URL globally; clean
  // shutdown via ``stop()`` between tests prevents bleed.
  const server = new MockServer(url) as unknown as MockServerHandle;
  return server;
}

function resetStore(): void {
  useRunsStore.setState({
    runs: {},
    activeRunId: null,
    memoryBudgetBytes: DEFAULT_MEMORY_BUDGET_BYTES,
  });
}

/** Wait for a macrotask + ``mock-socket``'s 4 ms internal delay. */
function tick(ms = 10): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

describe('RunStream — happy path', () => {
  let server: MockServerHandle;

  beforeEach(() => {
    resetStore();
    server = freshServer();
  });

  afterEach(() => {
    server.stop();
  });

  it('runs the ready → start_tds → stream_start → frames → done flow', async () => {
    const onStart = vi.fn();
    const onFrame = vi.fn();
    const onDone = vi.fn();
    const onError = vi.fn();

    const messages: string[] = [];
    let serverSocket: ServerSocket | null = null;

    server.on('connection', (socket) => {
      serverSocket = socket;
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        const text = String(raw);
        messages.push(text);
        const msg = JSON.parse(text);
        if (msg.type === 'start_tds') {
          socket.send(
            JSON.stringify({
              type: 'stream_start',
              run_id: 'run-xyz',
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
          // 3 binary frames, 2 rows each = 6 rows total.
          socket.send(batch([0.0, 0.01], { Bus_1_v: [1.0, 0.999] }));
          socket.send(batch([0.02, 0.03], { Bus_1_v: [0.998, 0.997] }));
          socket.send(batch([0.04, 0.05], { Bus_1_v: [0.996, 0.995] }));
          socket.send(
            JSON.stringify({
              type: 'done',
              run_id: 'run-xyz',
              converged: true,
              final_t: 0.05,
              callpert_count: 0,
            }),
          );
          socket.close({ code: 1000 });
        }
      });
    });

    const stream = new RunStream(
      {
        sessionId: SESSION_ID,
        wsUrl: WS_URL,
        tdsArgs: { tf: 0.05, vars: ['bus_v'] },
        onStart,
        onFrame,
        onDone,
        onError,
      },
      { webSocketCtor: MockWebSocket as unknown as typeof WebSocket },
    );
    stream.start();

    // Wait for the full exchange. mock-socket runs in microtasks; a few
    // ticks suffice.
    for (let i = 0; i < 10 && onDone.mock.calls.length === 0; i += 1) await tick();

    expect(onStart).toHaveBeenCalledTimes(1);
    expect(onStart.mock.calls[0]![0]).toMatchObject({ runId: 'run-xyz' });
    expect(onFrame).toHaveBeenCalledTimes(3);
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(onDone.mock.calls[0]![0]).toMatchObject({
      runId: 'run-xyz',
      converged: true,
      finalT: 0.05,
    });
    expect(onError).not.toHaveBeenCalled();

    // Runs store: 6 rows of t + Bus_1_v in arrival order.
    const r = useRunsStore.getState().runs['run-xyz']!;
    expect(r.seqCount).toBe(6);
    expect(r.state).toBe('done');
    expect(Array.from(r.t.subarray(0, 6))).toEqual([0.0, 0.01, 0.02, 0.03, 0.04, 0.05]);
    expect(Array.from(r.columns.Bus_1_v!.subarray(0, 6))).toEqual([
      1.0, 0.999, 0.998, 0.997, 0.996, 0.995,
    ]);

    // The client's FIRST frame is ``start_tds`` — no auth frame, ever.
    expect(JSON.parse(messages[0]!).type).toBe('start_tds');
    expect(JSON.parse(messages[0]!)).toMatchObject({
      tf: 0.05,
      decimation: 'mean',
      max_rate_hz: 30,
      vars: ['bus_v'],
    });

    // Reference serverSocket so ESLint doesn't flag the unused
    // assignment from the connection handler.
    expect(serverSocket).not.toBeNull();
  });
});

describe('RunStream — frames name no columns', () => {
  let server: MockServerHandle;

  beforeEach(() => {
    resetStore();
    server = freshServer();
  });

  afterEach(() => {
    server.stop();
  });

  /** Serve one run: ``stream_start`` naming ``columns``, then ``frames``, then done. */
  function serveRun(columns: string[], frames: ArrayBuffer[], message?: string): void {
    server.on('connection', (socket) => {
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        if (JSON.parse(String(raw)).type !== 'start_tds') return;
        socket.send(
          JSON.stringify({
            type: 'stream_start',
            run_id: 'r1',
            metadata: { schema_version: '2.0', vars: ['bus_v'], var_columns: columns },
          }),
        );
        for (const frame of frames) socket.send(frame);
        socket.send(JSON.stringify({ type: 'done', converged: true, final_t: 0.2, message }));
        socket.close({ code: 1000 });
      });
    });
  }

  it('reads each frame against the var_columns stream_start announced', async () => {
    const onDone = vi.fn();
    const onError = vi.fn();
    // The values of a frame sit in the order var_columns lists them. Frames
    // of one row and of several rows both land under the right names.
    serveRun(
      ['Bus_1_v', 'Bus_1_a', 'Gen_1_omega'],
      [
        batch([0.0], { Bus_1_v: [1.0], Bus_1_a: [0.0], Gen_1_omega: [1.0] }),
        batch([0.1, 0.2], {
          Bus_1_v: [0.99, 0.98],
          Bus_1_a: [-0.1, -0.2],
          Gen_1_omega: [1.001, 1.002],
        }),
      ],
      'The machines fell out of step.',
    );
    const read = vi.spyOn(outOfStep, 'readInStep').mockResolvedValue();
    const states: (string | undefined)[] = [];
    vi.spyOn(runAbout, 'recordKeys').mockImplementation((_, runId) => {
      states.push(useRunsStore.getState().runs[runId]?.state);
    });

    const stream = new RunStream(
      { sessionId: SESSION_ID, wsUrl: WS_URL, tdsArgs: { tf: 0.2 }, onDone, onError },
      { webSocketCtor: MockWebSocket as unknown as typeof WebSocket },
    );
    stream.start();
    for (let i = 0; i < 10 && onDone.mock.calls.length === 0; i += 1) await tick();

    expect(onError).not.toHaveBeenCalled();
    const r = useRunsStore.getState().runs.r1!;
    expect(r.seqCount).toBe(3);
    expect(Array.from(r.t.subarray(0, 3))).toEqual([0.0, 0.1, 0.2]);
    expect(Array.from(r.columns.Bus_1_v!.subarray(0, 3))).toEqual([1.0, 0.99, 0.98]);
    expect(Array.from(r.columns.Bus_1_a!.subarray(0, 3))).toEqual([0.0, -0.1, -0.2]);
    expect(Array.from(r.columns.Gen_1_omega!.subarray(0, 3))).toEqual([1.0, 1.001, 1.002]);
    // What the engine says of the end of the run is kept with it.
    expect(useRunsStore.getState().runs['r1']?.endMessage).toBe('The machines fell out of step.');
    expect(read).toHaveBeenCalledWith(SESSION_ID, 'r1');
    // The session is asked for its keys once it is free to answer.
    expect(states).toEqual(['done']);
  });

  it('asks for ANDES variables by name and files their columns under those names', async () => {
    const onDone = vi.fn();
    const sent: Record<string, unknown>[] = [];
    server.on('connection', (socket) => {
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        const msg = JSON.parse(String(raw)) as Record<string, unknown>;
        sent.push(msg);
        if (msg.type !== 'start_tds') return;
        socket.send(
          JSON.stringify({
            type: 'stream_start',
            run_id: 'r1',
            metadata: {
              schema_version: '2.0',
              vars: ['bus_v'],
              dae_vars: ['omega GENROU 1', 'vf GENROU 2'],
              var_columns: ['Bus_1_v', 'Bus_1_a', 'omega GENROU 1', 'vf GENROU 2'],
            },
          }),
        );
        socket.send(
          batch([0.0, 0.1], {
            Bus_1_v: [1.0, 0.99],
            Bus_1_a: [0, -0.1],
            'omega GENROU 1': [1.0, 1.001],
            'vf GENROU 2': [2.5, 2.6],
          }),
        );
        socket.send(JSON.stringify({ type: 'done', converged: true, final_t: 0.1 }));
        socket.close({ code: 1000 });
      });
    });

    const stream = new RunStream(
      {
        sessionId: SESSION_ID,
        wsUrl: WS_URL,
        tdsArgs: { tf: 0.1, vars: ['bus_v'], daeVars: ['omega GENROU 1', 'vf GENROU 2'] },
        onDone,
      },
      { webSocketCtor: MockWebSocket as unknown as typeof WebSocket },
    );
    stream.start();
    for (let i = 0; i < 10 && onDone.mock.calls.length === 0; i += 1) await tick();

    expect(sent[0]).toMatchObject({
      type: 'start_tds',
      vars: ['bus_v'],
      dae_vars: ['omega GENROU 1', 'vf GENROU 2'],
    });
    const r = useRunsStore.getState().runs.r1!;
    expect(r.columnNames).toEqual(['Bus_1_v', 'Bus_1_a', 'omega GENROU 1', 'vf GENROU 2']);
    expect(Array.from(r.columns['omega GENROU 1']!.subarray(0, 2))).toEqual([1.0, 1.001]);
    expect(Array.from(r.columns['vf GENROU 2']!.subarray(0, 2))).toEqual([2.5, 2.6]);
  });

  it('leaves dae_vars off the wire when there are none to ask for', async () => {
    const onDone = vi.fn();
    const sent: Record<string, unknown>[] = [];
    server.on('connection', (socket) => {
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        const msg = JSON.parse(String(raw)) as Record<string, unknown>;
        sent.push(msg);
        if (msg.type !== 'start_tds') return;
        socket.send(
          JSON.stringify({
            type: 'stream_start',
            run_id: 'r1',
            metadata: { schema_version: '2.0', vars: ['bus_v'], var_columns: ['Bus_1_v'] },
          }),
        );
        socket.send(JSON.stringify({ type: 'done', converged: true, final_t: 0.1 }));
        socket.close({ code: 1000 });
      });
    });

    const stream = new RunStream(
      { sessionId: SESSION_ID, wsUrl: WS_URL, tdsArgs: { tf: 0.1, daeVars: [] }, onDone },
      { webSocketCtor: MockWebSocket as unknown as typeof WebSocket },
    );
    stream.start();
    for (let i = 0; i < 10 && onDone.mock.calls.length === 0; i += 1) await tick();

    expect(sent[0]).not.toHaveProperty('dae_vars');
  });

  it('sends the frequency controllers with the start and hands back what each did', async () => {
    const onDone = vi.fn();
    const sent: Record<string, unknown>[] = [];
    const droop = {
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
    const did = {
      type: 'droop',
      model: 'ESD1',
      idx: 1,
      samples: 1,
      first_action_t: 0.1,
      released_t: null,
      peak_command: 5,
      final_command: 4,
    };
    server.on('connection', (socket) => {
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        const msg = JSON.parse(String(raw)) as Record<string, unknown>;
        sent.push(msg);
        if (msg.type !== 'start_tds') return;
        socket.send(
          JSON.stringify({
            type: 'stream_start',
            run_id: 'r1',
            metadata: { schema_version: '2.0', vars: ['bus_v'], var_columns: ['Bus_1_v'] },
          }),
        );
        socket.send(
          JSON.stringify({ type: 'done', converged: true, final_t: 0.1, controllers: [did] }),
        );
        socket.close({ code: 1000 });
      });
    });

    const stream = new RunStream(
      { sessionId: SESSION_ID, wsUrl: WS_URL, tdsArgs: { tf: 0.1, controllers: [droop] }, onDone },
      { webSocketCtor: MockWebSocket as unknown as typeof WebSocket },
    );
    stream.start();
    for (let i = 0; i < 10 && onDone.mock.calls.length === 0; i += 1) await tick();

    expect(sent[0]).toMatchObject({ type: 'start_tds', controllers: [droop] });
    expect(onDone).toHaveBeenCalledWith(expect.objectContaining({ controllers: [did] }));
  });

  it('leaves controllers off the wire, and off the done event, for a run without any', async () => {
    const onDone = vi.fn();
    const sent: Record<string, unknown>[] = [];
    server.on('connection', (socket) => {
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        const msg = JSON.parse(String(raw)) as Record<string, unknown>;
        sent.push(msg);
        if (msg.type !== 'start_tds') return;
        socket.send(
          JSON.stringify({
            type: 'stream_start',
            run_id: 'r1',
            metadata: { schema_version: '2.0', vars: ['bus_v'], var_columns: ['Bus_1_v'] },
          }),
        );
        socket.send(JSON.stringify({ type: 'done', converged: true, final_t: 0.1 }));
        socket.close({ code: 1000 });
      });
    });

    const stream = new RunStream(
      { sessionId: SESSION_ID, wsUrl: WS_URL, tdsArgs: { tf: 0.1, controllers: [] }, onDone },
      { webSocketCtor: MockWebSocket as unknown as typeof WebSocket },
    );
    stream.start();
    for (let i = 0; i < 10 && onDone.mock.calls.length === 0; i += 1) await tick();

    expect(sent[0]).not.toHaveProperty('controllers');
    expect(onDone.mock.calls[0]?.[0]).not.toHaveProperty('controllers');
  });

  it('records the unit bases the run was launched with on the run', async () => {
    const onDone = vi.fn();
    serveRun(['Bus_1_v'], [batch([0.0], { Bus_1_v: [1.0] })]);
    const bases = { busKv: { '1': 230 }, freqHz: 50 };

    const stream = new RunStream(
      { sessionId: SESSION_ID, wsUrl: WS_URL, tdsArgs: { tf: 0.2 }, about: { bases }, onDone },
      { webSocketCtor: MockWebSocket as unknown as typeof WebSocket },
    );
    stream.start();
    for (let i = 0; i < 10 && onDone.mock.calls.length === 0; i += 1) await tick();

    expect(useRunsStore.getState().runs.r1?.bases).toEqual(bases);
  });

  it('leaves the bases off a run launched without any', async () => {
    const onDone = vi.fn();
    serveRun(['Bus_1_v'], [batch([0.0], { Bus_1_v: [1.0] })]);

    const stream = new RunStream(
      { sessionId: SESSION_ID, wsUrl: WS_URL, tdsArgs: { tf: 0.2 }, onDone },
      { webSocketCtor: MockWebSocket as unknown as typeof WebSocket },
    );
    stream.start();
    for (let i = 0; i < 10 && onDone.mock.calls.length === 0; i += 1) await tick();

    expect(useRunsStore.getState().runs.r1).toBeDefined();
    expect(useRunsStore.getState().runs.r1).not.toHaveProperty('bases');
  });

  it('records what the run does to the system, to name it in the legend', async () => {
    const onDone = vi.fn();
    serveRun(['Bus_1_v'], [batch([0.0], { Bus_1_v: [1.0] })]);

    const stream = new RunStream(
      {
        sessionId: SESSION_ID,
        wsUrl: WS_URL,
        tdsArgs: { tf: 0.2 },
        about: { scenario: 'fault bus 7' },
        onDone,
      },
      { webSocketCtor: MockWebSocket as unknown as typeof WebSocket },
    );
    stream.start();
    for (let i = 0; i < 10 && onDone.mock.calls.length === 0; i += 1) await tick();

    expect(useRunsStore.getState().runs.r1?.scenario).toBe('fault bus 7');
  });

  it('leaves the scenario off a run that scheduled nothing', async () => {
    const onDone = vi.fn();
    serveRun(['Bus_1_v'], [batch([0.0], { Bus_1_v: [1.0] })]);

    const stream = new RunStream(
      { sessionId: SESSION_ID, wsUrl: WS_URL, tdsArgs: { tf: 0.2 }, onDone },
      { webSocketCtor: MockWebSocket as unknown as typeof WebSocket },
    );
    stream.start();
    for (let i = 0; i < 10 && onDone.mock.calls.length === 0; i += 1) await tick();

    expect(useRunsStore.getState().runs.r1).toBeDefined();
    expect(useRunsStore.getState().runs.r1).not.toHaveProperty('scenario');
  });

  it('records the case the run is computed on, so an export of it can name it', async () => {
    const onDone = vi.fn();
    serveRun(['Bus_1_v'], [batch([0.0], { Bus_1_v: [1.0] })]);

    const stream = new RunStream(
      {
        sessionId: SESSION_ID,
        wsUrl: WS_URL,
        tdsArgs: { tf: 0.2 },
        about: { caseName: 'ieee14' },
        onDone,
      },
      { webSocketCtor: MockWebSocket as unknown as typeof WebSocket },
    );
    stream.start();
    for (let i = 0; i < 10 && onDone.mock.calls.length === 0; i += 1) await tick();

    expect(useRunsStore.getState().runs.r1?.caseName).toBe('ieee14');
  });

  it('leaves the case name off a run of a system with no file behind it', async () => {
    const onDone = vi.fn();
    serveRun(['Bus_1_v'], [batch([0.0], { Bus_1_v: [1.0] })]);

    const stream = new RunStream(
      { sessionId: SESSION_ID, wsUrl: WS_URL, tdsArgs: { tf: 0.2 }, onDone },
      { webSocketCtor: MockWebSocket as unknown as typeof WebSocket },
    );
    stream.start();
    for (let i = 0; i < 10 && onDone.mock.calls.length === 0; i += 1) await tick();

    expect(useRunsStore.getState().runs.r1).toBeDefined();
    expect(useRunsStore.getState().runs.r1).not.toHaveProperty('caseName');
  });

  it('reports a protocol error for a frame that is not as wide as var_columns', async () => {
    const onError = vi.fn();
    // stream_start names one column; the frame carries two values per row, so
    // the second would land under the wrong name if it were accepted.
    serveRun(['Bus_1_v'], [batch([0.0], { Bus_1_v: [1.0], Bus_2_v: [1.01] })]);

    const stream = new RunStream(
      { sessionId: SESSION_ID, wsUrl: WS_URL, tdsArgs: { tf: 0.2 }, onError },
      { webSocketCtor: MockWebSocket as unknown as typeof WebSocket },
    );
    stream.start();
    for (let i = 0; i < 10 && onError.mock.calls.length === 0; i += 1) await tick();

    expect(onError).toHaveBeenCalledWith(
      expect.objectContaining({
        code: 'protocol_error',
        reason: expect.stringMatching(/arrow decode failed: .*2 values per row.*named 1 columns/),
      }),
    );
    const r = useRunsStore.getState().runs.r1!;
    expect(r.errorReason).toMatch(/arrow decode failed/);
    expect(r.seqCount).toBe(0);
  });
});

describe('RunStream — edge cases', () => {
  let server: MockServerHandle;

  beforeEach(() => {
    resetStore();
    server = freshServer();
  });

  afterEach(() => {
    server.stop();
  });

  it('drops binary frames received before stream_start (defensive)', async () => {
    const onFrame = vi.fn();
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});

    server.on('connection', (socket) => {
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        const msg = JSON.parse(String(raw));
        if (msg.type === 'start_tds') {
          // Send a binary frame BEFORE stream_start.
          socket.send(batch([0.0], { Bus_1_v: [1.0] }));
          socket.send(
            JSON.stringify({
              type: 'stream_start',
              run_id: 'r1',
              metadata: { schema_version: '2.0', vars: ['bus_v'], var_columns: ['Bus_1_v'] },
            }),
          );
          socket.send(batch([0.01], { Bus_1_v: [0.999] }));
          socket.send(JSON.stringify({ type: 'done', converged: true, final_t: 0.01 }));
          socket.close({ code: 1000 });
        }
      });
    });

    const stream = new RunStream(
      {
        sessionId: SESSION_ID,
        wsUrl: WS_URL,
        tdsArgs: { tf: 0.01 },
        onFrame,
      },
      { webSocketCtor: MockWebSocket as unknown as typeof WebSocket },
    );
    stream.start();

    for (let i = 0; i < 10 && onFrame.mock.calls.length < 1; i += 1) await tick();
    await tick();

    // Only the post-stream_start frame counted.
    expect(onFrame).toHaveBeenCalledTimes(1);
    expect(warn).toHaveBeenCalledWith(
      expect.stringContaining('dropping binary frame received before stream_start'),
    );
    warn.mockRestore();
  });

  /**
   * Run a stream whose server answers ``start_tds`` with ``stream_start`` and
   * then the given ``resync`` message, and wait for the stream to report it.
   */
  async function runUntilResync(resync: Record<string, unknown>) {
    const onError = vi.fn();
    const onResync = vi.fn();
    const onConn = vi.fn();

    server.on('connection', (socket) => {
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        const msg = JSON.parse(String(raw));
        if (msg.type === 'start_tds') {
          socket.send(
            JSON.stringify({
              type: 'stream_start',
              run_id: 'r1',
              metadata: { schema_version: '2.0', vars: ['bus_v'], var_columns: [] },
            }),
          );
          socket.send(JSON.stringify({ type: 'resync', run_id: 'r1', ...resync }));
          socket.close({ code: 1000 });
        }
      });
    });

    const stream = new RunStream(
      {
        sessionId: SESSION_ID,
        wsUrl: WS_URL,
        tdsArgs: { tf: 1 },
        onError,
        onResync,
        onConnectionStatus: onConn,
      },
      { webSocketCtor: MockWebSocket as unknown as typeof WebSocket },
    );
    stream.start();

    for (let i = 0; i < 10 && onError.mock.calls.length === 0; i += 1) await tick();

    const reconnects = onConn.mock.calls.filter(
      (c) => (c[0] as { state: string }).state === 'reconnecting',
    );
    return { stream, onError, onResync, reconnects };
  }

  it('treats {type:"resync"} as terminal — no auto-reconnect', async () => {
    const { stream, onError, onResync, reconnects } = await runUntilResync({
      current_seq: 200,
      cause: 'buffer_evicted',
      reason: 'frame fell out of resume buffer',
    });

    expect(onResync).toHaveBeenCalledWith({
      runId: 'r1',
      currentSeq: 200,
      reason: 'frame fell out of resume buffer',
      cause: 'buffer_evicted',
    });
    expect(onError).toHaveBeenCalledWith(
      expect.objectContaining({ code: 'buffer_evicted', currentSeq: 200 }),
    );
    expect(useRunsStore.getState().runs.r1?.errorReason).toBe('frame fell out of resume buffer');
    // No reconnect-status events.
    expect(reconnects).toHaveLength(0);
    expect(stream.isClosed).toBe(true);
  });

  it('reports a resync for a client that fell behind a live run as client_lagged', async () => {
    const reason = 'the client fell too far behind the run and missed frames';
    const { stream, onError, onResync, reconnects } = await runUntilResync({
      current_seq: 9000,
      cause: 'client_lagged',
      reason,
    });

    expect(onResync).toHaveBeenCalledWith({
      runId: 'r1',
      currentSeq: 9000,
      reason,
      cause: 'client_lagged',
    });
    expect(onError).toHaveBeenCalledWith({ code: 'client_lagged', reason, currentSeq: 9000 });
    // The connection never dropped, so the run's error text must not say a
    // buffer was evicted.
    expect(useRunsStore.getState().runs.r1?.errorReason).toBe(reason);
    expect(useRunsStore.getState().runs.r1?.state).toBe('error');
    expect(reconnects).toHaveLength(0);
    expect(stream.isClosed).toBe(true);
  });

  it('takes a resync that names no cause for the resume-buffer one', async () => {
    const { onError, onResync } = await runUntilResync({ current_seq: 5 });

    expect(onError).toHaveBeenCalledWith({
      code: 'buffer_evicted',
      reason: 'frame fell out of resume buffer',
      currentSeq: 5,
    });
    expect(onResync).toHaveBeenCalledWith(expect.objectContaining({ cause: 'buffer_evicted' }));
  });

  it('gives a lagged resync without a reason the lag wording', async () => {
    const { onError } = await runUntilResync({ current_seq: 5, cause: 'client_lagged' });

    expect(onError).toHaveBeenCalledWith({
      code: 'client_lagged',
      reason: 'the client fell behind the run and missed frames',
      currentSeq: 5,
    });
  });

  it('emits onError({code:"run_not_found"}) on close 4404 after resume', async () => {
    // Two sequential connections to the same URL: the first completes
    // stream_start (so RunStream has a runId) then closes abnormally; the
    // second is a resume attempt that gets rejected with 4404.
    const onError = vi.fn();
    let connectionCount = 0;

    server.on('connection', (socket) => {
      connectionCount += 1;
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        const msg = JSON.parse(String(raw));
        if (msg.type === 'start_tds' && connectionCount === 1) {
          socket.send(
            JSON.stringify({
              type: 'stream_start',
              run_id: 'r1',
              metadata: { schema_version: '2.0', vars: ['bus_v'], var_columns: [] },
            }),
          );
          // Abnormal close to trigger reconnect.
          socket.close({ code: 1006, reason: 'abnormal' });
        } else if (msg.type === 'resume') {
          socket.close({ code: 4404, reason: 'run not found' });
        }
      });
    });

    const stream = new RunStream(
      {
        sessionId: SESSION_ID,
        wsUrl: WS_URL,
        tdsArgs: { tf: 1 },
        onError,
        // Use immediate-fire fake setTimeout to skip the backoff delay.
        reconnectDelaysMs: [0],
        maxReconnectAttempts: 5,
      },
      {
        webSocketCtor: MockWebSocket as unknown as typeof WebSocket,
        setTimeout: ((cb: () => void) => {
          // Fire on the next macrotask so mock-socket has a chance to
          // settle the close event before we re-open.
          return globalThis.setTimeout(cb, 0);
        }) as typeof globalThis.setTimeout,
        clearTimeout: (h: unknown) => globalThis.clearTimeout(h as number),
      },
    );
    stream.start();

    for (let i = 0; i < 30 && onError.mock.calls.length === 0; i += 1) await tick();

    expect(onError).toHaveBeenCalledWith(expect.objectContaining({ code: 'run_not_found' }));
  });

  describe('a refused run (close 4500)', () => {
    const FULL_REASON =
      'SetupFailedError: ANDES setup() failed: QNDF cannot replace the trapezoidal integrator ' +
      'of a System that has already taken time-domain steps, in a run or in a snapshot taken ' +
      `after one; reload the case to recover (POST /api/sessions/${SESSION_ID}/reload, or Reload from file in the Edit menu)`;

    function startRefused(onError: Mock, sendErrorFrame: boolean): { done: () => Promise<void> } {
      server.on('connection', (socket) => {
        socket.send(JSON.stringify({ type: 'ready' }));
        socket.on('message', (raw: unknown) => {
          if (JSON.parse(String(raw)).type !== 'start_tds') return;
          if (sendErrorFrame) {
            socket.send(JSON.stringify({ type: 'error', code: 4500, reason: FULL_REASON }));
          }
          // A close frame carries at most 123 bytes of the reason.
          socket.close({ code: 4500, reason: FULL_REASON.slice(0, 120) });
        });
      });
      const stream = new RunStream(
        { sessionId: SESSION_ID, wsUrl: WS_URL, tdsArgs: { tf: 1 }, onError },
        { webSocketCtor: MockWebSocket as unknown as typeof WebSocket },
      );
      stream.start();
      return {
        done: async () => {
          for (let i = 0; i < 30 && onError.mock.calls.length === 0; i += 1) await tick();
        },
      };
    }

    it('reports the whole message of the error frame, not the close frame cut of it', async () => {
      const onError = vi.fn();
      await startRefused(onError, true).done();

      expect(onError).toHaveBeenCalledTimes(1);
      expect(onError).toHaveBeenCalledWith({ code: 'worker_error', reason: FULL_REASON });
    });

    it('falls back to the close reason when no error frame came first', async () => {
      const onError = vi.fn();
      await startRefused(onError, false).done();

      expect(onError).toHaveBeenCalledWith({
        code: 'worker_error',
        reason: FULL_REASON.slice(0, 120),
      });
    });
  });

  it('reconnects with resume on abnormal close mid-stream and continues frame numbering', async () => {
    // First connection: stream_start + 2 frames (seq 1, 2), then 1006.
    // Second connection: resume with last_seq=2, stream_start (re-emit),
    // 2 more frames + done.
    const onFrame = vi.fn();
    const onDone = vi.fn();
    let connectionCount = 0;
    let resumeMsg: { last_seq?: number } | null = null;

    server.on('connection', (socket) => {
      connectionCount += 1;
      const myConnId = connectionCount;
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        const msg = JSON.parse(String(raw));
        if (msg.type === 'start_tds') {
          socket.send(
            JSON.stringify({
              type: 'stream_start',
              run_id: 'r1',
              metadata: {
                schema_version: '2.0',
                vars: ['bus_v'],
                var_columns: ['Bus_1_v'],
              },
            }),
          );
          socket.send(batch([0.0], { Bus_1_v: [1.0] }));
          socket.send(batch([0.01], { Bus_1_v: [0.999] }));
          socket.close({ code: 1006, reason: 'abnormal' });
        } else if (msg.type === 'resume') {
          resumeMsg = msg as { last_seq?: number };
          // Re-emit stream_start so the JS Arrow decoder can rebuild.
          socket.send(
            JSON.stringify({
              type: 'stream_start',
              run_id: 'r1',
              metadata: {
                schema_version: '2.0',
                vars: ['bus_v'],
                var_columns: ['Bus_1_v'],
              },
            }),
          );
          // Replay frames 3 and 4 (post-last_seq=2).
          socket.send(batch([0.02], { Bus_1_v: [0.998] }));
          socket.send(batch([0.03], { Bus_1_v: [0.997] }));
          socket.send(JSON.stringify({ type: 'done', converged: true, final_t: 0.03 }));
          socket.close({ code: 1000 });
        }
        // Touch myConnId to satisfy lint that doesn't see the closure use.
        void myConnId;
      });
    });

    const stream = new RunStream(
      {
        sessionId: SESSION_ID,
        wsUrl: WS_URL,
        tdsArgs: { tf: 0.03 },
        onFrame,
        onDone,
        reconnectDelaysMs: [0],
      },
      {
        webSocketCtor: MockWebSocket as unknown as typeof WebSocket,
        setTimeout: ((cb: () => void) =>
          globalThis.setTimeout(cb, 0)) as typeof globalThis.setTimeout,
        clearTimeout: (h: unknown) => globalThis.clearTimeout(h as number),
      },
    );
    stream.start();

    for (let i = 0; i < 30 && onDone.mock.calls.length === 0; i += 1) await tick();

    expect(resumeMsg).not.toBeNull();
    expect(resumeMsg!.last_seq).toBe(2);
    // 4 frames total — no duplication.
    expect(onFrame).toHaveBeenCalledTimes(4);
    expect(onDone).toHaveBeenCalledTimes(1);
    const r = useRunsStore.getState().runs.r1!;
    expect(r.seqCount).toBe(4);
    expect(Array.from(r.t.subarray(0, 4))).toEqual([0.0, 0.01, 0.02, 0.03]);
  });

  it('emits disconnected({reason:"max_retries"}) after exhausting retries', async () => {
    const onConn = vi.fn();
    const onError = vi.fn();
    let connectionCount = 0;

    server.on('connection', (socket) => {
      connectionCount += 1;
      const isFirst = connectionCount === 1;
      socket.send(JSON.stringify({ type: 'ready' }));
      socket.on('message', (raw: unknown) => {
        const msg = JSON.parse(String(raw));
        if (msg.type === 'start_tds' && isFirst) {
          socket.send(
            JSON.stringify({
              type: 'stream_start',
              run_id: 'r1',
              metadata: { schema_version: '2.0', vars: ['bus_v'], var_columns: [] },
            }),
          );
          socket.close({ code: 1006 });
        } else if (msg.type === 'resume') {
          // Fail every resume with abnormal close.
          socket.close({ code: 1006 });
        }
      });
    });

    const stream = new RunStream(
      {
        sessionId: SESSION_ID,
        wsUrl: WS_URL,
        tdsArgs: { tf: 1 },
        onError,
        onConnectionStatus: onConn,
        reconnectDelaysMs: [0, 0, 0, 0, 0],
        maxReconnectAttempts: 3,
      },
      {
        webSocketCtor: MockWebSocket as unknown as typeof WebSocket,
        setTimeout: ((cb: () => void) =>
          globalThis.setTimeout(cb, 0)) as typeof globalThis.setTimeout,
        clearTimeout: (h: unknown) => globalThis.clearTimeout(h as number),
      },
    );
    stream.start();

    for (let i = 0; i < 50 && onError.mock.calls.length === 0; i += 1) await tick();

    const disconnects = onConn.mock.calls.filter(
      (c) => (c[0] as { state: string; reason?: string }).state === 'disconnected',
    );
    expect(disconnects).toHaveLength(1);
    expect(disconnects[0]![0]).toMatchObject({
      state: 'disconnected',
      reason: 'max_retries',
    });
    expect(onError).toHaveBeenCalledWith(expect.objectContaining({ code: 'max_retries' }));
    // Connection attempts: 1 initial + 3 reconnects = 4.
    expect(connectionCount).toBe(4);
  });

  it('start() then immediate dispose() before WS open: no leaks, no errors', async () => {
    const onError = vi.fn();
    const onStart = vi.fn();

    server.on('connection', (socket) => {
      // Even if we connect, dispose should have stripped handlers.
      socket.send(JSON.stringify({ type: 'ready' }));
    });

    const stream = new RunStream(
      {
        sessionId: SESSION_ID,
        wsUrl: WS_URL,
        tdsArgs: { tf: 1 },
        onError,
        onStart,
      },
      { webSocketCtor: MockWebSocket as unknown as typeof WebSocket },
    );
    stream.start();
    stream.dispose();

    // Let mock-socket finish opening the underlying socket.
    for (let i = 0; i < 10; i += 1) await tick();

    expect(stream.isClosed).toBe(true);
    expect(onError).not.toHaveBeenCalled();
    expect(onStart).not.toHaveBeenCalled();
  });
});
