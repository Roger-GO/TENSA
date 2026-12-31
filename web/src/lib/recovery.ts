/**
 * Shared recovery-action descriptor (v3.1 Phase 3, Unit 7).
 *
 * The server attaches a typed `{kind, label}` descriptor to every 4xx/5xx ProblemDetails
 * body (`ProblemDetailsError.recovery`), so the client can offer the exact way out
 * (`server/src/tensa/api/schemas/errors.py::RecoveryDescriptor`). One primitive
 * (`<ProblemDetailsErrorSurface>` / `<RecoveryActionButton>`) routes them all.
 *
 * `RecoveryKind` mirrors the substrate's `RecoveryKind` Literal 1:1. The
 * union is closed for exhaustiveness checks, but the client treats any
 * value it does not recognise (forward-compat: the server adds a kind the
 * web build predates) as "render the label as plain text, no side effect" —
 * see `RecoveryActionButton`.
 */

/**
 * Machine-readable discriminator for a recovery call-to-action. Mirrors
 * `tensa.api.schemas.RecoveryKind` exactly.
 *
 * - `load-case` — no case loaded; focus the case picker.
 * - `reload-case` — the worker of the session died; read the case again in a new one.
 * - `run-pflow` — the routine needs a converged operating point first;
 *   select the PF run mode.
 * - `retry` — re-run the failed mutation (variables come from the
 *   `JobRecord.request_summary`, Unit 6).
 * - `add-measurements` — SE needs measurements; open the SE affordance.
 * - `none` — considered but no canonical action; render NO CTA.
 * - `wait-for-job` — an op is already in flight; focus the Activity panel.
 * - `wait-for-sweep` — a sweep holds the session lock; focus the Activity
 *   panel.
 *
 * The kinds mirror `tensa.api.schemas.RecoveryKind` 1:1 (the wire shape attached
 * to post-error ProblemDetails bodies).
 */
export type RecoveryKind =
  | 'load-case'
  | 'reload-case'
  | 'run-pflow'
  | 'retry'
  | 'add-measurements'
  | 'none'
  | 'wait-for-job'
  | 'wait-for-sweep';

/**
 * A recovery call-to-action. `kind` is the stable discriminator the UI keys
 * off; `label` is the human-facing button copy.
 *
 * Forward-compat: the wire may carry a `kind` this build doesn't know. We
 * keep the field typed as the closed union for ergonomic switches, but the
 * runtime guard `isKnownRecoveryKind` lets the router fall back to plain
 * text for an unrecognised value rather than crashing the exhaustive switch.
 */
export interface RecoveryDescriptor {
  kind: RecoveryKind;
  label: string;
}

/** The closed set of kinds this client build knows how to route. */
const KNOWN_RECOVERY_KINDS: ReadonlySet<string> = new Set<RecoveryKind>([
  'load-case',
  'reload-case',
  'run-pflow',
  'retry',
  'add-measurements',
  'none',
  'wait-for-job',
  'wait-for-sweep',
]);

/**
 * Narrow an arbitrary string to a known `RecoveryKind`. Returns false for a
 * forward-compat kind the server emits that this build predates — callers
 * render the descriptor's `label` as plain text with no side effect.
 */
export function isKnownRecoveryKind(kind: string): kind is RecoveryKind {
  return KNOWN_RECOVERY_KINDS.has(kind);
}

/**
 * Runtime guard: coerce an unknown value (e.g. the `recovery` field read off
 * a raw ProblemDetails body or a `JobProblem`) into a `RecoveryDescriptor`,
 * or `null` when it isn't one. Accepts ANY string `kind` (forward-compat) so
 * the router can decide whether to route or render-as-text; rejects shapes
 * missing a string `kind` or `label`.
 */
export function parseRecoveryDescriptor(value: unknown): RecoveryDescriptor | null {
  if (value === null || typeof value !== 'object') return null;
  const obj = value as Record<string, unknown>;
  if (typeof obj.kind !== 'string' || typeof obj.label !== 'string') return null;
  return { kind: obj.kind as RecoveryKind, label: obj.label };
}
