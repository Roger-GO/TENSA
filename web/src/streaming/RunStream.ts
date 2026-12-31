/**
 * `RunStream` — owns the WebSocket lifecycle for a single TDS run.
 *
 * Responsibilities:
 *
 * 1. Open WS to ``/api/ws/{sessionId}`` (``binaryType = "arraybuffer"``).
 * 2. Wait for ``{type: "ready"}`` (the server sends it unprompted on connect).
 * 3. Send ``{type: "start_tds", tf, h, decimation: "mean", max_rate_hz: 30, vars, dae_vars, controllers}``
 *    OR (on resume) ``{type: "resume", run_id, last_seq}``.
 * 4. Wait for ``{type: "stream_start", run_id, metadata}`` — capture
 *    ``run_id`` and ``metadata.var_columns`` from the substrate. The column
 *    names are sent only here; binary frames carry the values alone.
 * 5. For each WS binary message: decode the Arrow batch (its values matched to
 *    ``var_columns`` by position), append to the runs store, emit ``onFrame``.
 * 6. On ``{type: "done", ...}``: emit ``onDone``, mark store, close cleanly.
 * 7. On ``{type: "resync", ...}``: emit ``onError`` with code
 *    ``buffer_evicted`` or ``client_lagged`` (the message's ``cause``), tear
 *    down. **Terminal — does NOT auto-reconnect.**
 * 8. On ``WebSocket.onclose`` (code != 1000) mid-stream: schedule a
 *    reconnect attempt with exponential backoff, then send ``resume``.
 *
 * **`last_seq` accounting** (per the v0.2 plan): the WS wire format does
 * NOT expose a per-frame ``seq`` field. The client tracks ``last_seq`` as
 * the count of **rows** decoded since ``stream_start``. The substrate's
 * internal ``frame_seq`` matches this count because TCP guarantees
 * ordering within one WS connection. Future maintainers: do NOT search
 * the wire format for a ``seq`` field — there isn't one.
 *
 * **Run-not-found** (close 4404 after resume): the server may have
 * restarted, or the retention window elapsed. Emits
 * ``onError({code: "run_not_found"})``.
 *
 * **Resync** (server sends ``{type: "resync", cause, reason, ...}`` then
 * closes): the client missed frames it cannot be given again. ``cause`` says
 * why, and ``onError`` carries it as the code:
 *
 * - ``buffer_evicted``: after a reconnect, the client's ``last_seq`` had fallen
 *   out of the substrate's ring buffer (it was away for too long).
 * - ``client_lagged``: the connection stayed up, but the client read more
 *   slowly than the run produced frames until its inbox on the server
 *   overflowed.
 *
 * Neither auto-reconnects (reconnecting would reopen the same gap), and the
 * run itself carries on without this client, so the whole stream needs a
 * re-run. ``reason`` is the server's wording of the cause; it becomes the
 * run's ``errorReason``.
 *
 * **Frame buffer cap**: lives in the runs slice, not here. ``RunStream``
 * just calls ``appendFrame`` and lets the slice handle cap-eviction.
 */
import type { decodeArrowBatch, DecodedFrame } from './arrow';
import {
  DEFAULT_MAX_RECONNECT_ATTEMPTS,
  DEFAULT_RECONNECT_DELAYS_MS,
  delayForAttempt,
  shouldGiveUp,
} from './reconnect';
import { useRunsStore } from '@/store/runs';
import { fetchKeyListing } from '@/api/queries/compare';
import type { TdsControllerResult } from '@/api/types';
import type { TdsControllerSpec } from '@/lib/tdsControllers';
import type { UnitBases } from '@/lib/units';

const log = console;

/**
 * The Arrow decoder is its own chunk: ``apache-arrow`` is the largest
 * dependency of the page, and nothing needs it until a run streams its first
 * frame. ``start()`` begins fetching it while the socket connects, and the
 * ``start_tds`` / ``resume`` command is not sent until it has arrived (see
 * ``handleReady``). The server sends no frame before that command, so a frame
 * never reaches a stream that cannot decode it.
 */
type ArrowDecoder = typeof decodeArrowBatch;
let arrowDecoder: ArrowDecoder | null = null;
let arrowDecoderLoad: Promise<ArrowDecoder> | null = null;

/**
 * Fetch the Arrow decoder chunk (once; later calls reuse the result). A failed
 * fetch is not cached, so the next run tries again.
 */
export function loadArrowDecoder(): Promise<ArrowDecoder> {
  if (arrowDecoder !== null) return Promise.resolve(arrowDecoder);
  arrowDecoderLoad ??= import('./arrow').then(
    (mod) => {
      arrowDecoder = mod.decodeArrowBatch;
      return arrowDecoder;
    },
    (err: unknown) => {
      arrowDecoderLoad = null;
      throw err;
    },
  );
  return arrowDecoderLoad;
}

/** Variable group selector forwarded to ``start_tds``. */
export type VarGroup = 'bus_v' | 'gen_state' | 'gen_power' | 'line_flow' | 'load_pq';

/** Wire-side integrator value forwarded to the substrate. */
export type TdsIntegratorWire = 'trapezoidal' | 'backeuler' | 'trap_adapt' | 'qndf';

/** Args for the ``start_tds`` message; the UI clamps ``max_rate_hz`` to 30. */
export interface TdsArgs {
  /** The engine that runs. Left out, the server takes the first it has. */
  engine?: string;
  /** Final sim time in seconds. Required. */
  tf: number;
  /** Optional fixed step (seconds). Substrate default if omitted. */
  h?: number;
  /** Variable groups to stream. Defaults to ``["bus_v", "gen_state"]`` (voltage + frequency). */
  vars?: readonly VarGroup[];
  /**
   * ANDES variables to stream as columns of their own, by the names
   * ``dae.x_name`` / ``dae.y_name`` give them (``omega GENROU 1``). Each column
   * is named exactly so in ``var_columns``. Left out when empty.
   */
  daeVars?: readonly string[];
  /**
   * Frequency controllers the run closes a loop with (a droop or a fast
   * frequency response on a device), forwarded as ``controllers``. Left out
   * when empty.
   */
  controllers?: readonly TdsControllerSpec[];
  /**
   * Unit 16 integrator selection. Optional — defaults to ``trapezoidal``
   * on the substrate. ``trapezoidal`` and ``backeuler`` step at ``h``;
   * ``trap_adapt`` and ``qndf`` choose their own steps and ignore it.
   */
  integrator?: TdsIntegratorWire;
  /**
   * Unit 16 adaptive tolerance / max-step overrides, plus the Unit 14
   * free-form ``tds_config_overrides`` keyspace. Forwarded verbatim as
   * ``tds_config_overrides`` on the wire. The wrapper-canonical
   * ``rtol`` / ``atol`` / ``max_step`` / ``min_step`` keys map to ANDES's
   * ``reltol`` / ``abstol`` / ``dtmax`` / ``dtmin_adapt``; any additional keys the user
   * supplies in the TDS Advanced editor pass through to ANDES's TDS
   * config namespace (unknown keys are rejected substrate-side).
   */
  tdsConfigOverrides?: Record<string, number>;
  /**
   * The load model a dynamic run applies (`load_model` on the wire), for an
   * engine that takes one. Left out when unset, which leaves the choice to
   * the server.
   */
  loadModel?: string;
  /** Whether the run goes without the dynamic models the engine does not have. */
  leaveOutUnsupported?: boolean;
}

/** Connection-status events surfaced to the UI status badge. */
export interface ConnectionStatusEvent {
  state: 'connected' | 'reconnecting' | 'disconnected' | 'lagged';
  /** Optional human-facing reason. ``"max_retries"`` after backoff exhaustion. */
  reason?: string;
  /** 0-indexed reconnect attempt count when state === "reconnecting". */
  attempt?: number;
}

/**
 * Why the server sent ``resync`` (the message's ``cause``): the frames a
 * resuming client asked for had left the run buffer, or the client fell behind
 * a live run and missed frames.
 */
export type ResyncCause = 'buffer_evicted' | 'client_lagged';

const DEFAULT_RESYNC_REASON: Record<ResyncCause, string> = {
  buffer_evicted: 'frame fell out of resume buffer',
  client_lagged: 'the client fell behind the run and missed frames',
};

/** Errors emitted via ``onError``. The codes mirror the v0.2 plan's taxonomy. */
export interface RunStreamError {
  code: 'run_not_found' | ResyncCause | 'protocol_error' | 'worker_error' | 'max_retries';
  reason: string;
  /** Server-reported sequence number on ``buffer_evicted`` and ``client_lagged``. */
  currentSeq?: number;
}

/** ``stream_start.metadata`` shape (mirrors ``server/core/worker.py``). */
export interface StreamStartMetadata {
  schema_version: string;
  decimation: {
    algorithm: string;
    mode: string;
    source_rate_hz: number | null;
    output_rate_hz: number | null;
    fixed_step: number | null;
  };
  vars: VarGroup[];
  /** The ANDES variables the run records, in column order (they are the last columns). */
  dae_vars?: string[];
  var_columns: string[];
  bus_idx_values?: string[];
  syngen_idx_values?: string[];
  line_idx_values?: string[];
}

/** ``stream_start`` event surfaced to the UI. */
export interface StreamStartEvent {
  runId: string;
  metadata: StreamStartMetadata;
}

/** ``done`` event surfaced to the UI. */
export interface DoneEvent {
  runId: string;
  converged: boolean;
  finalT: number;
  callpertCount: number;
  /** What each of the run's controllers did, in the order sent; absent for a run without any. */
  controllers?: TdsControllerResult[];
}

export interface RunStreamOptions {
  /** Session id from the substrate (URL-safe). */
  sessionId: string;
  /**
   * Full WS URL prefix (e.g., ``"ws://localhost:43511"``). The session
   * path segment is appended by ``RunStream``. Exposed as a config so
   * tests can point at ``mock-socket``.
   */
  wsUrl: string;
  tdsArgs: TdsArgs;
  /**
   * The case's unit bases as they stand when the run is launched; recorded on
   * the run so its values can be shown in kV and Hz after the case is gone.
   */
  bases?: UnitBases;
  /**
   * What the run does to the system, in words ("fault bus 7"); recorded on the
   * run to name it in the legend and the history. Left off for a run that
   * schedules nothing.
   */
  scenario?: string;
  /** When the run first disturbs the system (s); recorded on the run for the response metrics. */
  disturbedAt?: number;
  /**
   * The name of the case the run is computed on (``ieee14``); recorded on the
   * run so an export of it names its own case after another one is opened.
   * Left off for a system with no file behind it.
   */
  caseName?: string;
  onStart?: (event: StreamStartEvent) => void;
  onFrame?: (frame: DecodedFrame) => void;
  onDone?: (event: DoneEvent) => void;
  onError?: (error: RunStreamError) => void;
  /** Resync is a special-case error; surfaced as a separate hook for the UI banner. */
  onResync?: (event: {
    runId: string;
    currentSeq: number;
    reason: string;
    cause: ResyncCause;
  }) => void;
  onConnectionStatus?: (event: ConnectionStatusEvent) => void;
  /** Override reconnect delay schedule (test-only). */
  reconnectDelaysMs?: readonly number[];
  /** Override reconnect max-attempts (test-only). */
  maxReconnectAttempts?: number;
  /**
   * Output-rate clamp forwarded to the substrate. Defaults to 30 Hz per
   * the "Output rate clamp (UI-side contract)" decision in the plan.
   */
  maxRateHz?: number;
  /**
   * Decimation mode forwarded to the substrate. Defaults to ``"mean"``
   * per the same plan rule. Override only for tests.
   */
  decimation?: 'mean' | 'none';
}

/**
 * Phase of the WS state machine. ``"idle"`` before ``start()``;
 * ``"closed"`` after ``dispose()`` or terminal failure.
 */
type Phase =
  | 'idle'
  | 'connecting'
  | 'awaiting-ready'
  | 'awaiting-stream-start'
  | 'streaming'
  | 'reconnecting'
  | 'closed';

/**
 * WebSocket constructor adapter — exposed so ``mock-socket`` can swap in
 * its ``WebSocket`` shim without monkey-patching the global.
 */
export type WebSocketLike = WebSocket;
export type WebSocketCtor = new (url: string) => WebSocketLike;

export interface RunStreamInternalDeps {
  webSocketCtor?: WebSocketCtor;
  /**
   * Scheduler used for reconnect delays — defaults to ``setTimeout``.
   * Tests inject a fake timer that returns synchronously.
   */
  setTimeout?: (cb: () => void, ms: number) => unknown;
  clearTimeout?: (handle: unknown) => void;
}

/** WS protocol close codes (mirrors ``server/api/routes/ws.py``). */
const WS_CLOSE_RUN_NOT_FOUND = 4404;
const WS_CLOSE_WORKER_ERROR = 4500;
const WS_CLOSE_NORMAL = 1000;

export class RunStream {
  private readonly opts: RunStreamOptions;
  private readonly deps: Required<RunStreamInternalDeps>;
  private ws: WebSocketLike | null = null;
  private phase: Phase = 'idle';
  /** Server-assigned run id (captured from ``stream_start``). */
  private runId: string | null = null;
  /** Logical row count appended since ``stream_start``. Used as ``last_seq``. */
  private rowCount = 0;
  /**
   * Column names announced by ``stream_start`` (``metadata.var_columns``). Binary
   * frames name no columns, so every frame is decoded against this list.
   */
  private columnNames: readonly string[] = [];
  /**
   * The ``reason`` of the server's last ``error`` frame. The close frame that
   * follows carries the same text cut to 120 bytes, and it is the frame's text
   * (a refusal's cause and what to do about it) that the user needs.
   */
  private serverErrorReason: string | null = null;
  /** Reconnect attempt counter (0-indexed). Reset on each successful frame. */
  private reconnectAttempt = 0;
  /** Pending reconnect timer handle. */
  private reconnectTimer: unknown = null;
  /** Once true, no more events will fire (dispose called). */
  private disposed = false;

  constructor(opts: RunStreamOptions, deps: RunStreamInternalDeps = {}) {
    this.opts = opts;
    this.deps = {
      webSocketCtor: deps.webSocketCtor ?? (globalThis.WebSocket as unknown as WebSocketCtor),
      setTimeout:
        deps.setTimeout ??
        (globalThis.setTimeout.bind(globalThis) as RunStreamInternalDeps['setTimeout'])!,
      clearTimeout:
        deps.clearTimeout ?? ((handle: unknown) => globalThis.clearTimeout(handle as number)),
    };
  }

  /** True once a terminal event has fired (success or failure). */
  get isClosed(): boolean {
    return this.phase === 'closed';
  }

  /** Server-assigned run id, or null until ``stream_start`` arrives. */
  get currentRunId(): string | null {
    return this.runId;
  }

  /**
   * Open the WebSocket and run the ready → start_tds handshake. Idempotent
   * within a single ``RunStream`` instance — repeated calls after the
   * first are no-ops.
   */
  start(): void {
    if (this.phase !== 'idle') return;
    this.phase = 'connecting';
    // Start fetching the decoder now so it is usually there before the server
    // answers. A failure is reported when ``ready`` arrives, so it is dropped here.
    loadArrowDecoder().catch(() => undefined);
    this.openSocket(/*resume=*/ false);
  }

  /**
   * Tear down the WebSocket and cancel any pending reconnect. Safe to
   * call from any phase — including before ``start()`` opens the socket
   * (the race the v0.2 plan calls out: ``start()`` then immediate
   * ``dispose()``).
   */
  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.phase = 'closed';
    if (this.reconnectTimer !== null) {
      this.deps.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.ws !== null) {
      const ws = this.ws;
      // Strip handlers FIRST — close events fired during ``ws.close()`` would
      // otherwise re-enter the state machine and (in the pre-open race) try
      // to reconnect.
      ws.onopen = null;
      ws.onmessage = null;
      ws.onclose = null;
      ws.onerror = null;
      try {
        ws.close(WS_CLOSE_NORMAL, 'client disposed');
      } catch {
        // close() can throw if the socket is already closed; not actionable.
      }
      this.ws = null;
    }
  }

  // ---- internal: socket lifecycle -----------------------------------------

  private openSocket(resume: boolean): void {
    // Connect to the real substrate path ``/api/ws/{id}`` (matching JobStream /
    // SweepStream), so the single ``/api`` dev proxy upgrades it — the old
    // ``/ws/{id}`` path relied on a separate rewrite proxy that silently
    // dropped the WS upgrade in dev. Same path in a production bundle (the
    // substrate serves the SPA + the ``/api/ws`` route at one origin).
    const url = `${this.opts.wsUrl.replace(/\/+$/, '')}/api/ws/${this.opts.sessionId}`;
    let ws: WebSocketLike;
    try {
      ws = new this.deps.webSocketCtor(url);
    } catch (err) {
      this.emitError({
        code: 'protocol_error',
        reason: `failed to open WebSocket: ${(err as Error).message}`,
      });
      return;
    }
    ws.binaryType = 'arraybuffer';
    this.ws = ws;
    // The server sends ``{type: "ready"}`` unprompted once the connection
    // is accepted; the client's first frame is the command that follows it.
    this.phase = 'awaiting-ready';

    ws.onmessage = (ev: MessageEvent): void => {
      if (this.disposed) return;
      this.handleMessage(ev, resume);
    };

    ws.onclose = (ev: CloseEvent): void => {
      if (this.disposed) return;
      this.handleClose(ev);
    };

    ws.onerror = (): void => {
      // Don't emit here — onclose fires immediately after onerror with
      // the close code that determines the right error path. Logging
      // only so the maintainer sees something in the console.
      log.warn('[RunStream] WebSocket error event');
    };
  }

  private send(obj: unknown): void {
    if (this.ws === null) return;
    if (this.ws.readyState !== WebSocket.OPEN) return;
    this.ws.send(JSON.stringify(obj));
  }

  private handleMessage(ev: MessageEvent, isResume: boolean): void {
    const data = ev.data;
    if (typeof data === 'string') {
      this.handleTextMessage(data, isResume);
      return;
    }
    if (data instanceof ArrayBuffer) {
      this.handleBinaryMessage(data);
      return;
    }
    // jsdom + mock-socket can hand back a Blob; coerce. Real browsers
    // honor ``binaryType = 'arraybuffer'`` set in ``openSocket``.
    if (data instanceof Blob) {
      data
        .arrayBuffer()
        .then((buf) => {
          if (!this.disposed) this.handleBinaryMessage(buf);
        })
        .catch((err: Error) => {
          this.emitError({
            code: 'protocol_error',
            reason: `failed to read binary frame: ${err.message}`,
          });
        });
      return;
    }
    log.warn('[RunStream] unexpected WS message type', typeof data);
  }

  private handleTextMessage(text: string, isResume: boolean): void {
    let msg: { type?: string; [k: string]: unknown };
    try {
      msg = JSON.parse(text);
    } catch (err) {
      this.emitError({
        code: 'protocol_error',
        reason: `bad JSON from server: ${(err as Error).message}`,
      });
      return;
    }

    switch (msg.type) {
      case 'ready':
        this.handleReady(isResume);
        return;
      case 'stream_start':
        this.handleStreamStart(
          msg as { type: 'stream_start'; run_id?: string; metadata?: unknown },
        );
        return;
      case 'done':
        this.handleDone(
          msg as {
            type: 'done';
            run_id?: string;
            converged?: boolean;
            final_t?: number;
            callpert_count?: number;
            controllers?: unknown;
            message?: unknown;
          },
        );
        return;
      case 'resync':
        this.handleResync(
          msg as {
            type: 'resync';
            run_id?: string;
            current_seq?: number;
            cause?: string;
            reason?: string;
          },
        );
        return;
      case 'error':
        // Server emitted a structured error frame just before close. The
        // close handler will fire next with the right code; we record the
        // reason for the close handler to propagate.
        log.warn('[RunStream] server error frame', msg);
        if (typeof msg.reason === 'string' && msg.reason !== '') {
          this.serverErrorReason = msg.reason;
        }
        return;
      default:
        log.warn('[RunStream] unknown message type', msg.type);
    }
  }

  private handleReady(isResume: boolean): void {
    if (arrowDecoder === null) {
      // The decoder chunk has not arrived. Hold the command until it has: the
      // server answers it with frames, and a frame needs the decoder.
      loadArrowDecoder().then(
        () => {
          if (!this.disposed) this.handleReady(isResume);
        },
        (err: unknown) => {
          if (this.disposed) return;
          this.emitError({
            code: 'protocol_error',
            reason: `could not load the Arrow decoder: ${(err as Error).message}`,
          });
          this.phase = 'closed';
          this.disposed = true;
          this.tearDownSocket();
        },
      );
      return;
    }
    if (isResume) {
      if (this.runId === null) {
        this.emitError({
          code: 'protocol_error',
          reason: 'cannot resume without a run_id',
        });
        return;
      }
      this.send({ type: 'resume', run_id: this.runId, last_seq: this.rowCount });
    } else {
      const {
        engine,
        tf,
        h,
        vars,
        daeVars,
        controllers,
        integrator,
        tdsConfigOverrides,
        loadModel,
        leaveOutUnsupported,
      } = this.opts.tdsArgs;
      const payload: Record<string, unknown> = {
        type: 'start_tds',
        tf,
        decimation: this.opts.decimation ?? 'mean',
        max_rate_hz: this.opts.maxRateHz ?? 30,
      };
      if (engine !== undefined) payload.engine = engine;
      if (leaveOutUnsupported === true) payload.leave_out_unsupported = true;
      if (h !== undefined) payload.h = h;
      if (vars !== undefined) payload.vars = vars;
      if (daeVars !== undefined && daeVars.length > 0) payload.dae_vars = daeVars;
      if (controllers !== undefined && controllers.length > 0) payload.controllers = controllers;
      // Unit 16: integrator + adaptive overrides. Both are optional;
      // omit when undefined so the wire stays minimal for the default
      // trapezoidal-fixed-step path.
      if (integrator !== undefined) payload.integrator = integrator;
      if (tdsConfigOverrides !== undefined) {
        payload.tds_config_overrides = tdsConfigOverrides;
      }
      if (loadModel !== undefined) payload.load_model = loadModel;
      this.send(payload);
    }
    this.phase = 'awaiting-stream-start';
  }

  private handleStreamStart(msg: {
    type: 'stream_start';
    run_id?: string;
    engine?: unknown;
    metadata?: unknown;
  }): void {
    const runId = typeof msg.run_id === 'string' ? msg.run_id : null;
    if (runId === null) {
      this.emitError({
        code: 'protocol_error',
        reason: 'stream_start missing run_id',
      });
      return;
    }
    const metadata = msg.metadata as StreamStartMetadata;

    const isResume = this.runId !== null;
    if (!isResume) {
      // First-run path: register the run in the runs store with the
      // metadata's column list, which is also what every binary frame is
      // decoded against. Resume path: the store and the decoder already have
      // the run and its columns; the re-emitted stream_start repeats them.
      this.runId = runId;
      this.rowCount = 0;
      const columnNames = Array.isArray(metadata?.var_columns) ? metadata.var_columns : [];
      this.columnNames = columnNames;
      useRunsStore.getState().startRun({
        runId,
        tf: this.opts.tdsArgs.tf,
        columnNames,
        bases: this.opts.bases,
        ...(this.opts.scenario === undefined ? {} : { scenario: this.opts.scenario }),
        ...(this.opts.disturbedAt === undefined ? {} : { disturbedAt: this.opts.disturbedAt }),
        ...(this.opts.caseName === undefined ? {} : { caseName: this.opts.caseName }),
      });
      // Record the engine and the session's key listing on the run, so a later
      // comparison can build its results document. A failed fetch leaves both
      // unset and is only logged: the run itself does not depend on it.
      const engine = typeof msg.engine === 'string' ? msg.engine : (this.opts.tdsArgs.engine ?? '');
      fetchKeyListing(this.opts.sessionId).then(
        (keys) => {
          // The record outlives the stream; the store ignores a run it no
          // longer holds.
          useRunsStore.getState().setRunIdentity(runId, engine, keys);
        },
        (err: unknown) => {
          log.warn('[RunStream] could not fetch the key listing for the run', err);
        },
      );
      this.opts.onStart?.({ runId, metadata });
    } else {
      // Resume: clear "reconnecting" status now that we have a fresh
      // stream_start; the next binary frame will be the first replayed
      // one.
      useRunsStore.getState().setRunConnection(this.runId!, 'connected');
      this.opts.onConnectionStatus?.({ state: 'connected' });
    }
    this.phase = 'streaming';
    // Successful handshake resets the reconnect counter — a future
    // disconnect starts the backoff fresh.
    this.reconnectAttempt = 0;
  }

  private handleBinaryMessage(buffer: ArrayBuffer): void {
    if (this.phase !== 'streaming') {
      // Per the v0.2 plan: a binary frame before stream_start is a
      // protocol violation; drop + warn rather than crash.
      log.warn('[RunStream] dropping binary frame received before stream_start');
      return;
    }
    if (this.runId === null) return;
    if (arrowDecoder === null) {
      // Unreachable while ``handleReady`` holds the command back; kept so a
      // frame that did arrive early is dropped, not thrown on.
      log.warn('[RunStream] dropping binary frame received before the Arrow decoder loaded');
      return;
    }
    let decoded: DecodedFrame;
    try {
      decoded = arrowDecoder(buffer, this.columnNames);
    } catch (err) {
      this.emitError({
        code: 'protocol_error',
        reason: `arrow decode failed: ${(err as Error).message}`,
      });
      return;
    }
    if (decoded.numRows === 0) return;

    this.rowCount += decoded.numRows;
    useRunsStore.getState().appendFrame(this.runId, {
      t: decoded.t,
      columns: decoded.columns,
    });
    this.opts.onFrame?.(decoded);
  }

  private handleDone(msg: {
    type: 'done';
    run_id?: string;
    converged?: boolean;
    final_t?: number;
    callpert_count?: number;
    controllers?: unknown;
    message?: unknown;
  }): void {
    if (this.runId === null) return;
    const event: DoneEvent = {
      runId: this.runId,
      converged: Boolean(msg.converged),
      finalT: typeof msg.final_t === 'number' ? msg.final_t : 0,
      callpertCount: typeof msg.callpert_count === 'number' ? msg.callpert_count : 0,
      ...(Array.isArray(msg.controllers)
        ? { controllers: msg.controllers as TdsControllerResult[] }
        : {}),
    };
    useRunsStore
      .getState()
      .markRunDone(
        this.runId,
        event.finalT,
        event.converged,
        typeof msg.message === 'string' && msg.message !== '' ? msg.message : undefined,
      );
    this.opts.onDone?.(event);
    // The server closes the socket cleanly after ``done``; we mark phase
    // here so a subsequent close with code 1000 doesn't try to reconnect.
    this.phase = 'closed';
    this.disposed = true;
  }

  private handleResync(msg: {
    type: 'resync';
    run_id?: string;
    current_seq?: number;
    cause?: string;
    reason?: string;
  }): void {
    const currentSeq = typeof msg.current_seq === 'number' ? msg.current_seq : 0;
    // A resync that names no cause is the resume-buffer one, the only kind the
    // server sent before it said which.
    const cause: ResyncCause = msg.cause === 'client_lagged' ? 'client_lagged' : 'buffer_evicted';
    const reason = typeof msg.reason === 'string' ? msg.reason : DEFAULT_RESYNC_REASON[cause];
    if (this.runId !== null) {
      this.opts.onResync?.({ runId: this.runId, currentSeq, reason, cause });
    }
    // ``emitError`` marks the run errored with ``reason``.
    this.emitError({ code: cause, reason, currentSeq });
    // Resync is terminal — do NOT auto-reconnect (per v0.2 plan).
    this.phase = 'closed';
    this.disposed = true;
    this.tearDownSocket();
  }

  private handleClose(ev: CloseEvent): void {
    if (this.phase === 'closed') return;
    const code = ev.code;

    if (code === WS_CLOSE_RUN_NOT_FOUND) {
      // 4404 BEFORE stream_start = unknown session; AFTER stream_start (so
      // we have a runId and were resuming) = run no longer exists on the
      // server. Both surface as ``run_not_found``; the UI message is
      // identical ("Run it again").
      this.emitError({ code: 'run_not_found', reason: ev.reason || 'session/run not found' });
      this.phase = 'closed';
      this.disposed = true;
      return;
    }
    if (code === WS_CLOSE_WORKER_ERROR) {
      this.emitError({
        code: 'worker_error',
        reason: this.serverErrorReason ?? (ev.reason || 'worker error'),
      });
      this.phase = 'closed';
      this.disposed = true;
      return;
    }
    if (code === WS_CLOSE_NORMAL) {
      // Clean close mid-stream is a no-op; server emits ``done`` and then
      // closes 1000, and ``handleDone`` already moved us to ``closed``.
      this.phase = 'closed';
      this.disposed = true;
      return;
    }

    // All other close codes (1006 abnormal, 1011 server error, ...) are
    // candidates for reconnect-with-resume IF we have a runId. Without
    // a runId (still in handshake), reconnect would just rerun start_tds
    // and the substrate would assign a NEW run_id — that's a fresh run,
    // not a resume. Surface as protocol error instead.
    if (this.runId === null) {
      this.emitError({
        code: 'protocol_error',
        reason: `WebSocket closed (${code}) before stream_start`,
      });
      this.phase = 'closed';
      this.disposed = true;
      return;
    }

    this.scheduleReconnect();
  }

  private scheduleReconnect(): void {
    if (this.disposed) return;
    if (
      shouldGiveUp(this.reconnectAttempt, {
        delays: this.opts.reconnectDelaysMs ?? DEFAULT_RECONNECT_DELAYS_MS,
        maxAttempts: this.opts.maxReconnectAttempts ?? DEFAULT_MAX_RECONNECT_ATTEMPTS,
      })
    ) {
      this.opts.onConnectionStatus?.({ state: 'disconnected', reason: 'max_retries' });
      if (this.runId !== null) {
        useRunsStore.getState().setRunConnection(this.runId, 'disconnected');
      }
      this.emitError({ code: 'max_retries', reason: 'max reconnect attempts exhausted' });
      this.phase = 'closed';
      this.disposed = true;
      return;
    }
    const delay = delayForAttempt(this.reconnectAttempt, {
      delays: this.opts.reconnectDelaysMs ?? DEFAULT_RECONNECT_DELAYS_MS,
      maxAttempts: this.opts.maxReconnectAttempts ?? DEFAULT_MAX_RECONNECT_ATTEMPTS,
    });
    if (delay === null) return; // shouldGiveUp should have caught this; defensive.
    this.opts.onConnectionStatus?.({
      state: 'reconnecting',
      attempt: this.reconnectAttempt,
    });
    if (this.runId !== null) {
      useRunsStore.getState().setRunConnection(this.runId, 'reconnecting');
    }
    this.phase = 'reconnecting';
    this.reconnectAttempt += 1;
    this.reconnectTimer = this.deps.setTimeout(() => {
      this.reconnectTimer = null;
      if (this.disposed) return;
      this.openSocket(/*resume=*/ true);
    }, delay);
  }

  private emitError(err: RunStreamError): void {
    this.opts.onError?.(err);
    if (this.runId !== null) {
      useRunsStore.getState().markRunError(this.runId, err.reason);
    }
  }

  private tearDownSocket(): void {
    if (this.ws !== null) {
      const ws = this.ws;
      ws.onopen = null;
      ws.onmessage = null;
      ws.onclose = null;
      ws.onerror = null;
      try {
        ws.close(WS_CLOSE_NORMAL);
      } catch {
        // Already closed; ignore.
      }
      this.ws = null;
    }
  }
}
