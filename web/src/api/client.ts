/**
 * Fetch wrapper for the substrate HTTP API.
 *
 * Responsibilities:
 *
 * - Resolve all paths against `/api/*` so the Vite dev proxy (or the
 *   production wheel-bundled FastAPI mount) can route to the substrate's
 *   root paths uniformly.
 * - Canonicalize non-2xx responses into typed `Error` subclasses
 *   (`ProblemDetailsError`, `RateLimitedError`, `NetworkError`, etc.) so
 *   call sites pattern-match on `instanceof` rather than re-parsing
 *   ad-hoc objects.
 * - Per-call timeouts via `AbortController`. Each endpoint passes its own
 *   timeout (10s default for lifecycle calls; 60s for case load + PF).
 */
import type { ProblemDetails } from './types';
import { parseRecoveryDescriptor, type RecoveryDescriptor } from '@/lib/recovery';

// ---- error taxonomy --------------------------------------------------------

/**
 * A non-2xx response whose body parsed as RFC 7807 ProblemDetails. Carries
 * the status code so callers can pattern-match `err.status === 401`.
 */
export class ProblemDetailsError extends Error {
  readonly type: string;
  readonly title: string;
  readonly status: number;
  readonly detail: string | undefined;
  readonly instance: string | undefined;
  readonly raw: ProblemDetails;
  /**
   * The unparsed JSON body of the response, preserved verbatim. Some
   * non-2xx endpoints (notably ``DELETE /api/sessions/{id}/elements/...``)
   * ship a typed body shape (``DeleteBlockedResponse``) that does NOT
   * conform to RFC 7807 ProblemDetails; callers that need the typed
   * fields read them off ``rawBody`` and narrow with a runtime guard.
   */
  readonly rawBody: unknown;
  /**
   * The full request URL the error was thrown for (e.g.,
   * ``/api/sessions/sess-123/topology``). Used by the global error
   * recovery handler (Unit 5) to detect 404s on session-scoped paths
   * versus genuine "missing resource" 404s on workspace paths. May be
   * undefined if a non-client code path constructs the error directly.
   */
  readonly requestPath: string | undefined;

  constructor(problem: ProblemDetails, rawBody?: unknown, requestPath?: string) {
    // Title + detail compose the message. Either may be missing; fall back
    // sensibly so logs / DevTools at least surface the status.
    const message = problem.detail
      ? `${problem.title}: ${problem.detail}`
      : (problem.title ?? `HTTP ${problem.status}`);
    super(message);
    this.name = 'ProblemDetailsError';
    this.type = problem.type ?? 'about:blank';
    this.title = problem.title ?? `HTTP ${problem.status}`;
    this.status = problem.status;
    this.detail = problem.detail ?? undefined;
    this.instance = problem.instance ?? undefined;
    this.raw = problem;
    this.rawBody = rawBody ?? problem;
    this.requestPath = requestPath;
  }

  /**
   * The typed recovery descriptor the substrate attaches to every 4xx/5xx
   * ProblemDetails body (Unit 4 substrate; ``schemas.RecoveryDescriptor``).
   * Read off ``rawBody`` (the verbatim parsed body), which the client
   * already preserves for both RFC-7807 and non-RFC-7807 shapes.
   *
   * Returns ``null`` when the body carries no ``recovery`` field, an
   * explicit ``null`` recovery, or a malformed shape. The error UI primitive
   * (``<ProblemDetailsErrorSurface>`` / ``<RecoveryActionButton>``) consumes
   * this to render the right recovery CTA. A forward-compat ``kind`` the web
   * build predates still parses here (any string ``kind`` is accepted); the
   * router decides whether to route it or render its label as plain text.
   */
  get recovery(): RecoveryDescriptor | null {
    const body = this.rawBody;
    if (body === null || typeof body !== 'object') return null;
    return parseRecoveryDescriptor((body as Record<string, unknown>)['recovery']);
  }
}

/**
 * 429 with a `Retry-After` header. Carries the parsed retry-after seconds
 * so the UI can show a countdown without re-parsing the header.
 */
export class RateLimitedError extends ProblemDetailsError {
  readonly retryAfterSeconds: number | undefined;

  constructor(
    problem: ProblemDetails,
    retryAfterSeconds: number | undefined,
    rawBody?: unknown,
    requestPath?: string,
  ) {
    super(problem, rawBody, requestPath);
    this.name = 'RateLimitedError';
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

/** A 5xx response. Routed by the UI to the runtime-crash modal (R8). */
export class ServerError extends ProblemDetailsError {
  constructor(problem: ProblemDetails, rawBody?: unknown, requestPath?: string) {
    super(problem, rawBody, requestPath);
    this.name = 'ServerError';
  }
}

/**
 * The fetch itself failed (DNS, network drop, AbortController fired before
 * a response arrived, response body wasn't valid JSON, etc.). Distinct
 * from a server-returned error.
 */
export class NetworkError extends Error {
  override readonly cause: unknown;

  constructor(message: string, cause: unknown) {
    super(message);
    this.name = 'NetworkError';
    this.cause = cause;
  }
}

// ---- client core ----------------------------------------------------------

export interface RequestOptions {
  /** Optional JSON body. Will be `JSON.stringify`ed and `Content-Type` set. */
  body?: unknown;
  /**
   * A file sent as the request body, byte for byte, as `application/octet-stream`
   * (an upload route takes the file itself, not a form). Used instead of `body`.
   */
  file?: Blob;
  /** Per-call timeout in ms. Defaults to 10s. */
  timeoutMs?: number;
  /** External AbortSignal — combined with the per-call timeout. */
  signal?: AbortSignal;
  /**
   * Let the request go on when the page is left or reloaded: for a write of what is on
   * screen. A browser takes no more than 64 KiB of such requests, so a larger one is sent
   * like any other.
   */
  keepalive?: boolean;
  /** Optional URL search-params (object form). */
  query?: Record<string, string | undefined>;
}

/** The longest body, in bytes, that is sent to outlive the page. */
const KEEPALIVE_MOST = 60_000;
const DEFAULT_TIMEOUT_MS = 10_000;
const API_PREFIX = '/api';

/**
 * Combine an optional caller-provided `AbortSignal` with a timeout-driven
 * one so either source can abort the request. Returns the AbortController
 * we own (so we can cancel its setTimeout) plus a cleanup function.
 */
function makeAbortController(
  timeoutMs: number,
  externalSignal?: AbortSignal,
): {
  controller: AbortController;
  cleanup: () => void;
  timedOut: () => boolean;
} {
  const controller = new AbortController();
  let timedOutFlag = false;
  const timeoutId: ReturnType<typeof setTimeout> = setTimeout(() => {
    timedOutFlag = true;
    controller.abort();
  }, timeoutMs);
  let externalListener: (() => void) | undefined;
  if (externalSignal) {
    if (externalSignal.aborted) {
      controller.abort();
    } else {
      externalListener = () => controller.abort();
      externalSignal.addEventListener('abort', externalListener);
    }
  }
  return {
    controller,
    cleanup: () => {
      clearTimeout(timeoutId);
      if (externalListener && externalSignal) {
        externalSignal.removeEventListener('abort', externalListener);
      }
    },
    timedOut: () => timedOutFlag,
  };
}

function buildUrl(path: string, query?: Record<string, string | undefined>): string {
  const base = path.startsWith('/') ? `${API_PREFIX}${path}` : `${API_PREFIX}/${path}`;
  if (!query) return base;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined) params.set(key, value);
  }
  const qs = params.toString();
  return qs ? `${base}?${qs}` : base;
}

/**
 * Parse a `Retry-After` header. The substrate emits seconds-as-integer; we
 * also accept HTTP-date format defensively (returns `undefined` on parse
 * failure rather than throwing — the UI has a sane default).
 */
function parseRetryAfter(headerValue: string | null): number | undefined {
  if (!headerValue) return undefined;
  const asNumber = Number(headerValue);
  if (Number.isFinite(asNumber) && asNumber >= 0) return asNumber;
  const asDate = Date.parse(headerValue);
  if (Number.isFinite(asDate)) {
    const seconds = Math.max(0, Math.round((asDate - Date.now()) / 1000));
    return seconds;
  }
  return undefined;
}

/**
 * Coerce an arbitrary parsed JSON body into a `ProblemDetails`. The substrate
 * emits well-formed bodies, but RFC 7807 leaves several fields optional and
 * a misbehaving proxy in front could strip fields, so we defend against
 * partial shapes.
 */
function coerceProblemDetails(status: number, body: unknown): ProblemDetails {
  const obj = (body && typeof body === 'object' ? body : {}) as Record<string, unknown>;
  return {
    type: typeof obj.type === 'string' ? obj.type : 'about:blank',
    title: typeof obj.title === 'string' ? obj.title : `HTTP ${status}`,
    status: typeof obj.status === 'number' ? obj.status : status,
    detail: typeof obj.detail === 'string' ? obj.detail : null,
    instance: typeof obj.instance === 'string' ? obj.instance : null,
  };
}

async function readJson(response: Response): Promise<unknown> {
  const text = await response.text();
  if (!text) return undefined;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return text;
  }
}

type Method = 'GET' | 'POST' | 'PUT' | 'DELETE';

/**
 * Send the request and hand back the response, whatever its status. A fetch
 * that fails or times out is a `NetworkError`.
 */
async function send(
  method: Method,
  path: string,
  options: RequestOptions,
): Promise<{ response: Response; url: string }> {
  const { body, file, timeoutMs = DEFAULT_TIMEOUT_MS, signal, query } = options;
  const url = buildUrl(path, query);
  const text = body === undefined ? undefined : JSON.stringify(body);
  const headers = new Headers();
  if (file !== undefined) headers.set('Content-Type', 'application/octet-stream');
  else if (body !== undefined) headers.set('Content-Type', 'application/json');

  const { controller, cleanup, timedOut } = makeAbortController(timeoutMs, signal);

  let response: Response;
  try {
    response = await fetch(url, {
      method,
      headers,
      body: file ?? text,
      ...(options.keepalive === true && new TextEncoder().encode(text).length <= KEEPALIVE_MOST
        ? { keepalive: true }
        : {}),
      signal: controller.signal,
    });
  } catch (err) {
    cleanup();
    if (timedOut()) {
      throw new NetworkError(`Request to ${method} ${url} timed out after ${timeoutMs}ms`, err);
    }
    throw new NetworkError(`Network error on ${method} ${url}`, err);
  }
  cleanup();
  return { response, url };
}

/** The typed error for a non-2xx `response` whose body read as `parsed`. */
function problemError(response: Response, parsed: unknown, url: string): ProblemDetailsError {
  const problem = coerceProblemDetails(response.status, parsed);

  if (response.status === 429) {
    return new RateLimitedError(
      problem,
      parseRetryAfter(response.headers.get('Retry-After')),
      parsed,
      url,
    );
  }
  if (response.status >= 500) {
    return new ServerError(problem, parsed, url);
  }
  return new ProblemDetailsError(problem, parsed, url);
}

/**
 * A session answers one request at a time and refuses a read (409) while it opens a case,
 * changes it or runs a routine. The page knows of what it has asked for itself, so its reads
 * of a session wait for that and are then sent, and none is sent to be refused. What is
 * answered beside a run (the jobs and their messages, the stop of a run, the answers of an
 * analysis so far) holds nothing up and waits for nothing, and neither does an analysis of
 * the Analysis tab, whose engines calculate beside the session.
 */
const holding = new Map<string, Set<Promise<unknown>>>();
const BESIDE_A_RUN = /^(jobs|messages|abort|analyses\/[^?]*so-far)/;

async function sendInTurn(
  method: Method,
  path: string,
  options: RequestOptions,
): Promise<{ response: Response; url: string }> {
  const [, session, what] = /^\/sessions\/([^/]+)\/(.+)$/.exec(path) ?? [];
  if (session === undefined || what === undefined || BESIDE_A_RUN.test(what)) {
    return await send(method, path, options);
  }
  if (method === 'GET') {
    for (let held = holding.get(session); held !== undefined; held = holding.get(session)) {
      await Promise.allSettled(held);
    }
    return await send(method, path, options);
  }
  const sent = send(method, path, options);
  if (what.startsWith('analyses')) return await sent;
  const held = holding.get(session) ?? new Set();
  holding.set(session, held.add(sent));
  try {
    return await sent;
  } finally {
    held.delete(sent);
    if (held.size === 0) holding.delete(session);
  }
}

async function request<T>(method: Method, path: string, options: RequestOptions = {}): Promise<T> {
  const { response, url } = await sendInTurn(method, path, options);

  if (response.status === 204) {
    // No body; cast through unknown for the rare endpoint that returns 204.
    return undefined as unknown as T;
  }

  const parsed = await readJson(response);

  if (response.ok) {
    return parsed as T;
  }

  throw problemError(response, parsed, url);
}

/**
 * A request whose answer is a file (a `.zip`), handed back as the `Blob` it is.
 * A non-2xx answer is still JSON ProblemDetails and throws the same typed
 * errors as every other call.
 */
async function requestBlob(
  method: Method,
  path: string,
  options: RequestOptions = {},
): Promise<Blob> {
  const { response, url } = await sendInTurn(method, path, options);
  if (!response.ok) throw problemError(response, await readJson(response), url);
  return await response.blob();
}

/** Public client surface — verb-named methods returning typed bodies. */
export const andesClient = {
  get: <T>(path: string, opts?: RequestOptions) => request<T>('GET', path, opts),
  post: <T>(path: string, opts?: RequestOptions) => request<T>('POST', path, opts),
  put: <T>(path: string, opts?: RequestOptions) => request<T>('PUT', path, opts),
  delete: <T>(path: string, opts?: RequestOptions) => request<T>('DELETE', path, opts),
  /** `POST` a JSON body and take the answer as a file. */
  postBlob: (path: string, opts?: RequestOptions) => requestBlob('POST', path, opts),
};

/** Per-endpoint timeout knobs, exported so the queries layer can pass them. */
export const TIMEOUTS = {
  /** Session create / list / describe / delete. Snappy; 10s is generous. */
  sessionLifecycle: 10_000,
  /**
   * Whatever the session's worker does to the case: a load, a blank system, an
   * edit, a save. The first of them in a session loads the engine, which takes
   * longer than a file lister may on a busy machine.
   */
  caseLoad: 60_000,
  /** PF run on a moderately-sized case can take seconds. */
  pflowRun: 60_000,
  /** Topology read is post-load + cheap. */
  topology: 10_000,
  /** Workspace lister scan. */
  workspace: 10_000,
  /** A case file upload (up to the server's 32 MiB cap) to the local server. */
  upload: 60_000,
  /** A run sent to be written as a COMTRADE record: seconds for a long run of many columns. */
  comtradeExport: 120_000,
  /**
   * A continuation power flow. Seconds for most cases; with Q limits enforced
   * each solve factorises afresh, and a full curve of a 2000-bus case takes
   * most of a minute.
   */
  cpfRun: 180_000,
  /**
   * One point of an EIG parameter sweep: a read, a setup, a power flow and an
   * eigenvalue analysis of the case, which is seconds for the example cases on
   * a busy machine. A sweep is given this much per point on top of
   * ``pflowRun``, so the bound grows with the sweep (200 points, the most the
   * server takes, is a little over an hour and a half).
   */
  eigSweepPoint: 30_000,
} as const;
