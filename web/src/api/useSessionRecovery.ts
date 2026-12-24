/**
 * Top-level session lifecycle driver. Mounted once from ``App.tsx`` so the
 * "I need a session" cycle is owned by exactly one place — including the
 * common case where the user has already loaded a case and the
 * ``WorkspaceFilePicker`` is no longer mounted (and therefore can't run
 * its own version of this effect).
 *
 * Single source of truth: this hook is the ONLY caller of
 * ``useCreateSession.mutate()`` in the app. Every other consumer reads
 * ``sessionId`` from the session store and waits. The picker, the case
 * nav's "Change case" flow, and the global 404-recovery handler all rely
 * on this hook to fire the create.
 *
 * Bug history:
 *
 * - v0.1.y Unit 5 originally placed the recovery effect inside
 *   ``WorkspaceFilePicker.useEnsureSession``. That worked for the
 *   "stale-session-on-first-paint" path but the picker unmounts once a
 *   case is loaded — so a 404 raised mid-session left the badge pinned on
 *   "Reconnecting..." forever with no effect to drive the cycle. The fix
 *   was to mount the recovery driver from the App root.
 *
 * - v0.2 polish Unit 1: the picker still owned its own initial-create
 *   cycle (a separate ``useCreateSession`` instance from the one fired by
 *   ``CaseNav.onConfirmChangeCase``). The two instances would race during
 *   the change-case flow — both would fire ``POST /sessions``, the
 *   substrate would mint two sessions, and only one ``setSessionId`` call
 *   won. The picker frequently rendered against the loser, so the next
 *   ``loadCase.mutate`` posted to a 404'd session id and the Load click
 *   silently failed (recovered by the global 404 handler, which restarted
 *   the whole cycle). Phase-1-smoke Issue 2 reproduced this every time.
 *
 *   The fix consolidates ALL ``useCreateSession`` calls into this single
 *   App-level driver. The picker no longer creates; it just reads
 *   ``sessionId`` from the store. CaseNav's change-case flow no longer
 *   calls ``createSession.mutate()`` after delete; it just relies on
 *   sessionId becoming null and the auto-create branch below noticing.
 *
 * Responsibilities (post-v0.2-Unit-1):
 *
 * 1. **Auto-create** when ``sessionId === null`` and we are NOT
 *    currently in a recovery cycle. This covers (a) first paint, and
 *    (b) the post-change-case window where CaseNav has fired DELETE
 *    and the session has been cleared.
 * 2. **Recovery edge:** on the ``recoveryInProgress`` ``false → true``
 *    edge, clear any in-flight ``createSession`` error and fire a fresh
 *    ``createSession.mutate()``. (Same code path as #1, but the recovery
 *    flag tracks the bridge from "had a session, lost it to 404" to
 *    "got a fresh one and need to re-load the case".)
 * 3. **Re-load:** after the new session id lands AND a previously-loaded
 *    case path is still in the case slice, re-fire ``loadCase`` against
 *    the new id so the workspace returns to its pre-recovery state. A
 *    system built from scratch is recreated blank instead.
 * 3b. **Replay edits:** when the edit journal (``store/editJournal.ts``) holds
 *    the user's edits, replay them into the fresh case or blank system
 *    (``restoreEdits.ts``), so what was built or changed since the file was
 *    loaded comes back. A refused edit ends the replay and the user is told how
 *    much returned. When the journal cannot rebuild the session (a PMU placement,
 *    a snapshot restore), the old behaviour applies: the file is reloaded and
 *    the user is told what was lost.
 * 4. **Clear flag:** clear ``recoveryInProgress`` once the re-load and the
 *    replay settle (success OR error). A re-load the server refuses closes the
 *    case and says why; one that got no answer, or only "busy" for a minute,
 *    keeps the case and its edits, and the notice has a Try again.
 *
 * Per-instance debounce: prevent rapid-fire create attempts from
 * re-render loops. Allows at most one mutate() call per second from this
 * hook. The recovery handler in queries/queryClient.ts has its own module-level
 * debounce for the 404→reset path.
 *
 * v2.0 polish Unit 2 — stuck-detection + transition telemetry:
 *
 * 5. **Stuck timer:** on the ``connecting`` entry edge, schedule a 10s
 *    timeout that flips the state to ``failed`` if the new sessionId
 *    hasn't arrived. Cancelled on a clean exit (live or already failed).
 * 6. **Transition toasts (per Unit 3 toast policy):**
 *      - ``failed → connecting → live`` ⇒ ``toast.success("Reconnected")``.
 *        The user just saw the failed badge; surface the recovery so
 *        they know the app is usable again.
 *      - ``connecting → failed`` ⇒ ``toast.error("Cannot reach
 *        substrate", { action: { label: "Reload", ... } })``. The
 *        Reload action calls the store's ``hardReset`` (sessionStorage
 *        clear + tab reload) so the user has one click to recover.
 *      - The initial ``idle → connecting → live`` cold-start is silent.
 *        The user expects an app to start; toasting "Connected" for
 *        every session boot is noise.
 * 7. **Transition logger:** every state transition is forwarded to
 *    ``console.info`` (overridable via ``setRecoveryLogger`` for tests
 *    + future telemetry sinks). The logger gives us a paper trail for
 *    "the badge said failed but I never saw a toast" diagnosis and is
 *    where a future analytics integration would tap in.
 *
 * 8. **Engine switch** (multi-engine): the engine picker creates no session
 *    either. ``startSessionOver`` closes the live session on the server
 *    (``DELETE /sessions/{id}``) and only then, in one store change, clears
 *    the id, sets the new engine and records the old one
 *    (``startEngineSwitch``). The cleared id closes the case through the
 *    store cascade, as Change case does, and the auto-create branch asks for
 *    the new engine. When that create fails (a 409 when the engine went away
 *    between the listing and the create), the settle effect below puts the
 *    old engine back, says why, and starts a session of it through the
 *    recovery path, which shows its progress and gives up with a Reload.
 */
import { useEffect, useRef } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useCreateSession, useLoadCase } from './queries';
import { andesClient, ProblemDetailsError, TIMEOUTS } from './client';
import { isBusyRefusal, RELOAD_RETRY_DELAYS_MS, retryWhileBusy } from './replayJournal';
import { recreateBlankSystem, replayEditsInto, reportReplay } from './restoreEdits';
import { useSessionStore, writeKeptEngine, RECOVERY_STUCK_TIMEOUT_MS } from '@/store/session';
import { useCaseStore } from '@/store/case';
import { usePflowStore } from '@/store/pflow';
import { hasUnsavedEdits, useEditJournalStore } from '@/store/editJournal';
import { isOnFile, useReloadedCaseStore } from '@/store/reloadedCase';
import { describeError } from '@/lib/describeError';
import { DEFAULT_ENGINE, engineLabel } from '@/lib/engines';
import { baseName } from '@/lib/paths';
import { pageIsLeaving } from '@/lib/pageLeaving';
import { toast } from '@/lib/toast';
import { RELOADED } from './useReopenAfterReload';

const CREATE_DEBOUNCE_MS = 1_000;

/**
 * Recovery state surfaced to the UI / logger. Derived from the session
 * store: 'idle' when nothing is going on, 'connecting' during recovery
 * (or initial cold-start before sessionId arrives), 'live' once a session
 * id is present, 'failed' when the recovery state machine has given up.
 */
export type RecoveryState = 'idle' | 'connecting' | 'live' | 'failed';

/**
 * Pure reducer for the surface state. Keeps the derivation logic next to
 * the documented state-machine diagram in ``session.ts`` and makes the
 * transitions trivially unit-testable.
 */
export function deriveRecoveryState(args: {
  sessionId: unknown;
  recoveryInProgress: boolean;
  recoveryFailed: boolean;
}): RecoveryState {
  if (args.recoveryFailed) return 'failed';
  if (args.recoveryInProgress) return 'connecting';
  if (args.sessionId !== null) return 'live';
  return 'idle';
}

/**
 * Logger sink for recovery transitions. Defaults to ``console.info``
 * with a stable prefix; tests override it via ``setRecoveryLogger`` to
 * assert on the emitted transitions without parsing console output. A
 * future telemetry integration (Sentry / structured analytics) would
 * also plug in here.
 */
export type RecoveryLogger = (transition: {
  from: RecoveryState;
  to: RecoveryState;
  at: number;
}) => void;

let recoveryLogger: RecoveryLogger = ({ from, to, at }) => {
  // eslint-disable-next-line no-console
  console.info(`[session-recovery] ${from} → ${to} at ${new Date(at).toISOString()}`);
};

export function setRecoveryLogger(logger: RecoveryLogger): void {
  recoveryLogger = logger;
}

export function resetRecoveryLogger(): void {
  recoveryLogger = ({ from, to, at }) => {
    // eslint-disable-next-line no-console
    console.info(`[session-recovery] ${from} → ${to} at ${new Date(at).toISOString()}`);
  };
}

const NOT_STARTED_TOAST_ID = 'session-not-started';

/**
 * The server gave the page no session. Without this the page looked ready, and
 * every click on a case did nothing. The notice stays until a session is there.
 */
function sessionNotStarted(err: unknown): void {
  const full = err instanceof ProblemDetailsError && err.status === 429;
  const reason = full
    ? 'The server has as many sessions open as it takes.'
    : err instanceof ProblemDetailsError
      ? describeError(err)
      : 'The server did not answer.';
  useSessionStore.getState().setStartFailed(reason);
  toast.error('TENSA could not start a session', {
    id: NOT_STARTED_TOAST_ID,
    description: full
      ? `${reason} Close another TENSA tab, then try again. The --max-sessions option of tensa serve allows more.`
      : `${reason} No case can be opened until it does.`,
    duration: Infinity,
    action: {
      label: 'Try again',
      onClick: () => useSessionStore.getState().setStartFailed(null),
    },
  });
}

const NOT_REOPENED_TOAST_ID = 'case-not-reopened';

/**
 * The new session is there and the case did not get into it. The page still has the
 * case and its edits, so the notice stays until they are asked for again: raising
 * the flag runs the restore against the session there is.
 */
function caseNotReopened(name: string, err: unknown): void {
  toast.error(`Could not reopen ${name}`, {
    id: NOT_REOPENED_TOAST_ID,
    description: `The session was lost, and the case is not in the new one yet: ${describeError(err)}. The edits made to it are kept.`,
    duration: Infinity,
    action: {
      label: 'Try again',
      onClick: () => {
        if (useSessionStore.getState().sessionId !== null)
          useSessionStore.setState({ recoveryInProgress: true });
      },
    },
  });
}

/** True from the first step of a switch until its release has an answer. */
let releaseInFlight = false;

/**
 * What became of a request to switch engine: `switched` when the old session
 * is closed and a session of the new engine is on its way, `kept` when the
 * user stays on the session and the case they had (a toast says why), and
 * `ignored` when there was nothing to do (the engine is the current one, or a
 * switch is already under way).
 */
export type EngineSwitchOutcome = 'switched' | 'kept' | 'ignored';

/**
 * Start over with a session of the engine `name`. The engine picker's switch,
 * and the only one: it is what Change case does (close the session on the
 * server, then close the case) with the engine changed in the same step.
 *
 * 1. Nothing happens while another switch is under way, for the engine the
 *    session already has, or with no live session (one is being created or
 *    recovered, and a switch then would race it). While a power flow runs it
 *    is refused, as Change case is.
 * 2. `DELETE /sessions/{id}`, so the server ends the worker and its scratch
 *    directory now rather than leaving them to the idle timeout and the
 *    session cap. Until it answers, the store still holds the old session,
 *    its engine and the open case.
 * 3. A refusal or no answer (other than a 404, the session is gone already)
 *    keeps all of that: the user carries on where they were, and a toast
 *    says why.
 * 4. Otherwise `startEngineSwitch` clears the id and sets the new engine in
 *    one change, and the case is closed as Change case closes it. The store
 *    cascade (`store/index.ts`) takes the case's results and runs, the edit
 *    journal and the layout history start over, and the mark a reload reads
 *    to reopen the case is removed (`reloadedCase.ts`), so neither a reload
 *    nor a session recovery brings the old case back.
 * 5. The auto-create branch of `useSessionRecovery` creates the session of
 *    the new engine; its settle effect handles a refusal.
 */
export async function startSessionOver(name: string): Promise<EngineSwitchOutcome> {
  const store = useSessionStore.getState();
  const sessionId = store.sessionId;
  const from = store.engine ?? DEFAULT_ENGINE;
  if (releaseInFlight || store.previousEngine !== null || name === from) return 'ignored';
  if (sessionId === null || store.recoveryInProgress || store.recoveryFailed) return 'ignored';
  const label = engineLabel(name);
  if (usePflowStore.getState().isRunning) {
    toast.error(`Could not switch to ${label}`, {
      description: 'Wait for power flow to finish.',
    });
    return 'kept';
  }
  releaseInFlight = true;
  try {
    try {
      await andesClient.delete<void>(`/sessions/${encodeURIComponent(sessionId)}`, {
        timeoutMs: TIMEOUTS.sessionLifecycle,
      });
    } catch (err) {
      const gone = err instanceof ProblemDetailsError && err.status === 404;
      if (!gone) {
        toast.error(`Could not switch to ${label}: ${describeError(err)}`, {
          description: `You are still on ${engineLabel(from)}, with the case as it was.`,
        });
        return 'kept';
      }
    }
    // A recovery may have replaced the session while the request was out:
    // that one is the user's now, and the switch is off.
    if (useSessionStore.getState().sessionId !== sessionId) {
      toast.error(`Could not switch to ${label}`, {
        description: 'The session was replaced while switching. Try again.',
      });
      return 'kept';
    }
    useSessionStore.getState().startEngineSwitch(from, name);
    // As Change case does after its DELETE (the cascade has done the same
    // already; this holds where the cascade is not wired).
    useCaseStore.getState().clearCase();
    usePflowStore.getState().clearPflow();
    return 'switched';
  } finally {
    releaseInFlight = false;
  }
}

export function useSessionRecovery(): void {
  const recoveryInProgress = useSessionStore((s) => s.recoveryInProgress);
  const recoveryFailed = useSessionStore((s) => s.recoveryFailed);
  const sessionId = useSessionStore((s) => s.sessionId);
  const clearRecoveryInProgress = useSessionStore((s) => s.clearRecoveryInProgress);
  const markRecoveryFailed = useSessionStore((s) => s.markRecoveryFailed);
  const startFailed = useSessionStore((s) => s.startFailed);
  const hardReset = useSessionStore((s) => s.hardReset);
  const caseSelection = useCaseStore((s) => s.selection);
  const createSession = useCreateSession();
  const loadCase = useLoadCase();
  const queryClient = useQueryClient();

  // Edge tracker for recovery: only act on the false → true transition.
  const recoveryStartedRef = useRef(false);
  const reloadFiredRef = useRef(false);
  // Per-instance debounce timestamp for the auto-create branch — guards
  // against re-render storms firing back-to-back mutate() calls within the
  // same second.
  const lastCreateAttemptRef = useRef<number>(0);

  // ---- v2.0 Unit 2: surface state machine + transition telemetry ----------
  //
  // Track the previous derived state across renders so we can fire the
  // logger + transition-specific toasts on the actual edge (rather than
  // on every render where the inputs happen to match the target). The
  // initial value is 'idle' so the cold-start path emits an
  // ``idle → connecting`` transition rather than a phantom ``unknown →
  // connecting``.
  const prevStateRef = useRef<RecoveryState>(
    deriveRecoveryState({ sessionId, recoveryInProgress, recoveryFailed }),
  );
  // Track whether the most recent ``connecting`` cycle started from the
  // ``failed`` state. We only emit ``toast.success("Reconnected")`` on
  // the ``failed → connecting → live`` arc — not on the initial cold
  // start (no value; the user expects an app to start).
  const wasFailedRef = useRef<boolean>(false);

  // Stuck-detection: 10s after entering ``connecting``, flip the store
  // to ``failed`` so the badge surfaces the Reload CTA. The timeout id
  // lives in a ref so we can cancel it if the state moves away from
  // ``connecting`` before it fires.
  const stuckTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    const next = deriveRecoveryState({ sessionId, recoveryInProgress, recoveryFailed });
    const prev = prevStateRef.current;
    if (next === prev) return;

    // Logger fires on every transition, including transitions the toast
    // policy ignores. Easier to debug "badge says X, why" with a
    // complete trail than a sampled one.
    try {
      recoveryLogger({ from: prev, to: next, at: Date.now() });
    } catch (err) {
      // Logger is fire-and-forget; a thrown logger must not break the
      // recovery state machine.
      console.warn('[session-recovery] logger threw', err);
    }

    // Toast policy. Only the explicit recovery arcs surface a toast; the
    // cold-start path (idle → connecting → live) is silent.
    if (next === 'connecting') {
      // Remember whether we just came from failed; gates the
      // "Reconnected" success toast on the next live transition.
      // (failed → connecting only happens via __resetRecoveryAttempts
      // or a manual store action; the production flow into connecting
      // from failed is rare but supported.)
      wasFailedRef.current = prev === 'failed';
    } else if (next === 'live') {
      if (wasFailedRef.current || prev === 'failed') {
        toast.success('Reconnected');
      }
      wasFailedRef.current = false;
    } else if (next === 'failed') {
      toast.error('Cannot reach the server', {
        description:
          'No session could be started for more than 10 seconds. Reload the tab to start fresh.',
        action: {
          label: 'Reload',
          onClick: () => hardReset(),
        },
      });
      wasFailedRef.current = false;
    }

    prevStateRef.current = next;
    // ``hardReset`` is a store-derived ref; it's stable across renders
    // (Zustand snapshots are referentially stable for actions). Toast
    // helper has no dep.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, recoveryInProgress, recoveryFailed]);

  // Stuck timer. Mounted whenever the surface state is ``connecting``;
  // cleared on any other state. The store's ``markRecoveryFailed`` is
  // idempotent against late firings (it short-circuits if sessionId
  // arrived first) so a benign race with a successful create isn't a
  // problem.
  useEffect(() => {
    const surface = deriveRecoveryState({ sessionId, recoveryInProgress, recoveryFailed });
    if (surface !== 'connecting') {
      if (stuckTimerRef.current !== null) {
        clearTimeout(stuckTimerRef.current);
        stuckTimerRef.current = null;
      }
      return;
    }
    if (stuckTimerRef.current !== null) {
      // Already armed; let it run to completion (the timer measures from
      // the first connecting entry, not the latest re-render). The
      // session store also preserves ``recoveryStuckSince`` across
      // re-entrant ``resetSession`` calls so the wall-clock is consistent
      // with this timer.
      return;
    }
    stuckTimerRef.current = setTimeout(() => {
      stuckTimerRef.current = null;
      markRecoveryFailed();
    }, RECOVERY_STUCK_TIMEOUT_MS);
    return () => {
      if (stuckTimerRef.current !== null) {
        clearTimeout(stuckTimerRef.current);
        stuckTimerRef.current = null;
      }
    };
    // ``markRecoveryFailed`` is a store-derived action; stable across renders.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, recoveryInProgress, recoveryFailed]);

  // ---- Branch (1+2): auto-create + recovery-edge create -------------------
  //
  // The two branches share the same mutate() call but trigger on different
  // edges. Auto-create fires whenever sessionId is null; recovery-edge
  // clears any prior error first so a stuck ``isError`` doesn't pin the
  // cycle.

  useEffect(() => {
    // Recovery edge: false → true. Reset stale error state so the
    // subsequent auto-create branch's gate can re-evaluate cleanly.
    if (recoveryInProgress && !recoveryStartedRef.current) {
      recoveryStartedRef.current = true;
      reloadFiredRef.current = false;
      createSession.reset();
    }
    if (!recoveryInProgress) {
      recoveryStartedRef.current = false;
      reloadFiredRef.current = false;
    }
    // ``createSession`` excluded from deps (TanStack mutation objects are
    // not referentially stable across renders).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [recoveryInProgress]);

  useEffect(() => {
    // Auto-create gate. Fires whenever:
    //
    // - we have no session id
    // - we are not in a permanent recovery-failed state (the badge tells
    //   the user to reload the tab; firing more creates won't help)
    //
    // The 1-second per-instance debounce is the *only* "is a request in
    // flight" guard — we deliberately do NOT gate on
    // ``createSession.isPending``. Reason: in React 19 + TanStack Query
    // v5, the mutation's ``isPending`` flag does not reliably transition
    // ``true → false`` in time for the next render after ``onSuccess``
    // fires. The post-discard render cycle observed in v0.2 polish smoke
    // showed sessionId returning to null while ``isPending`` stayed
    // pinned at true (from the prior cold-start mutation), permanently
    // blocking the gate. The debounce provides equivalent protection
    // against re-render storms without depending on the mutation's
    // transient observer state. ``createSession.mutate()`` itself is
    // safe to call concurrently; TanStack will replace the in-flight
    // observer with the new attempt's result.
    if (sessionId !== null) return;
    if (recoveryFailed) return;
    // The server refused one: the user asks again (`sessionNotStarted`).
    if (startFailed !== null) return;
    const now = Date.now();
    if (now - lastCreateAttemptRef.current < CREATE_DEBOUNCE_MS) return;
    lastCreateAttemptRef.current = now;
    createSession.mutate();
    // ``createSession`` excluded from deps for the same reason as above.
    // The dep array tracks the gate's primitive inputs.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, recoveryFailed, recoveryInProgress, startFailed]);

  // ---- (8) Engine switch: a refused create, and the session that lands -----
  //
  // ``previousEngine`` is set by ``startEngineSwitch`` while the session of
  // the new engine is being created. When that create fails (a 409: the
  // engine went away between the listing and the create; or no answer), the
  // old engine goes back into the store and a toast says why. The session of
  // the old engine is then started through the recovery path, since nothing
  // else would fire the create again (the auto-create gate runs on a change
  // of its inputs, and the debounce would hold back a create this soon after
  // the refused one): the badge shows it connecting, and it gives up with a
  // Reload as any recovery does. The case was closed by the switch, so the
  // recovery has nothing to reopen. Once a session lands the switch is over.
  //
  // The first create after a reload asks for the engine the tab kept
  // (`ENGINE_STORAGE_KEY` in `store/session.ts`). When the server refuses it,
  // the page falls back to the default engine the same way, forgets the kept
  // one, and drops the case the reload interrupted and its edits, which were
  // made under the engine that is gone (`useReopenAfterReload` never sees
  // them).
  const createError = createSession.error;
  const createIsError = createSession.isError;
  /** Whether the notice that there is no session is on screen. */
  const saidNotStartedRef = useRef(false);
  useEffect(() => {
    const store = useSessionStore.getState();
    if (sessionId !== null) {
      if (store.previousEngine !== null) store.setPreviousEngine(null);
      if (saidNotStartedRef.current) toast.dismiss(NOT_STARTED_TOAST_ID);
      saidNotStartedRef.current = false;
      return;
    }
    if (!createIsError || createError === null) return;
    const previousEngine = store.previousEngine;
    if (previousEngine === null) {
      // No switch under way. With no recovery under way either, this is the
      // first create of the page, for the engine a reload kept. Only a
      // refusal of the server says that engine cannot be had: a 409 (not
      // available in this build) or a 422 (a name the server does not know,
      // from a kept value no build of the client writes). A request that got
      // no answer drops nothing the tab keeps: the next reload asks again. A
      // recovery that is refused is left to the recovery's own failure, since
      // the case it holds would be reloaded into the fallback session.
      const refused = store.engine;
      if (store.recoveryInProgress) return;
      const engineRefused =
        refused !== null &&
        refused !== DEFAULT_ENGINE &&
        createError instanceof ProblemDetailsError &&
        (createError.status === 409 || createError.status === 422);
      if (!engineRefused) {
        // A page that goes away ends its own requests, which is no refusal.
        if (pageIsLeaving()) return;
        // Nothing on the page works without a session, so it says that it has none.
        lastCreateAttemptRef.current = 0;
        saidNotStartedRef.current = true;
        sessionNotStarted(createError);
        return;
      }
      // Fall back to the default engine, forget the kept one, and do not
      // reopen the case that was open under it.
      store.setEngine(null);
      writeKeptEngine(null);
      // A 422 names the body's validation errors, which say nothing to a user.
      const reason =
        createError.status === 422
          ? 'the server does not know this engine'
          : describeError(createError).replace(/\.+$/, '');
      toast.error(
        `${engineLabel(refused)} is not available any more: ${reason}. Started an ${engineLabel(DEFAULT_ENGINE)} session instead.`,
      );
      const closed = useReloadedCaseStore.getState().closed;
      if (closed !== null) {
        // What `useReopenAfterReload` says while it waits for the session.
        useCaseStore.getState().setLoadingPath(null);
        // The mark, and the journal the tab kept (the journal's own keeping
        // drops it when the store starts over).
        useReloadedCaseStore.getState().forget();
        useEditJournalStore.getState().reset();
        toast.error(
          `${isOnFile(closed) ? baseName(closed.primaryPath) : 'The system you were building'} was open under ${engineLabel(refused)} and was not reopened: a case opened under one engine is not replayed into another.`,
          { description: RELOADED, duration: 12_000 },
        );
      }
      // The fallback create goes through the recovery path: the badge shows
      // it connecting, the auto-create gate fires (the debounce is reset),
      // and the body is `{}` (the default engine) because `engine` is null.
      createSession.reset();
      lastCreateAttemptRef.current = 0;
      store.resetSession();
      return;
    }
    const refused = store.engine ?? DEFAULT_ENGINE;
    store.setEngine(previousEngine);
    store.setPreviousEngine(null);
    toast.error(`Could not switch to ${engineLabel(refused)}: ${describeError(createError)}`, {
      description: `Starting a new ${engineLabel(previousEngine)} session instead.`,
    });
    createSession.reset();
    lastCreateAttemptRef.current = 0;
    store.resetSession();
    // ``createSession`` excluded for the same stability reason as above.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, createIsError, createError]);

  // ---- Branch (3+4): restore the case and its edits after recovery -------
  useEffect(() => {
    // Once the new session id has been written, restore what we can.
    if (!recoveryInProgress) return;
    if (sessionId === null) return;
    if (reloadFiredRef.current) return;

    reloadFiredRef.current = true;

    if (caseSelection === null) {
      // No case was loaded before recovery; nothing to restore.
      clearRecoveryInProgress();
      return;
    }

    // What the edit journal can rebuild: every recorded edit, replayed in order
    // onto the fresh case (or the fresh blank system). Read it now, before the
    // load below can touch any store.
    const journal = useEditJournalStore.getState();
    const replayEntries = journal.replayable ? [...journal.entries] : [];

    // A blank system lives only in the (now-dead) worker, so there is no file to
    // re-load into the fresh session. With a replayable journal, recreate the empty
    // system and replay the build into it; without one (a PMU was placed, a
    // snapshot restored) tell the user plainly rather than leaving the UI showing
    // stale cached topology over an empty session.
    if (caseSelection.primaryPath === null) {
      void (async () => {
        try {
          let recreated = journal.replayable;
          if (recreated) {
            try {
              await recreateBlankSystem(sessionId, queryClient);
            } catch {
              recreated = false;
            }
          }
          if (!recreated) {
            useEditJournalStore.getState().reset();
            toast.error('Session expired. The blank system is lost.', {
              description:
                'A blank system only lives in the active session and could not be recovered. Start a new blank system or load a case file.',
            });
          } else if (replayEntries.length > 0) {
            const outcome = await replayEditsInto(sessionId, queryClient, replayEntries);
            reportReplay(outcome, replayEntries, 'a new blank system');
          }
        } finally {
          clearRecoveryInProgress();
        }
      })();
      return;
    }

    // File-backed case: re-load the file into the new session. Any
    // clone-on-write state lived in the old session's scratch dir and is gone
    // regardless of whether the re-load succeeds, so capture it now.
    const cloneSnapshot = useCaseStore.getState();
    const cloneWasInitialized = cloneSnapshot.cloneInitialized;
    // "Edits lost" only when there were ACTUAL edits — merely toggling Edit
    // mode initialises a clone (depth 0) with nothing to lose; warning then
    // would be a false alarm.
    const hadPendingEdits =
      cloneSnapshot.cloneUndoDepth > 0 || cloneSnapshot.cloneRedoDepth > 0 || hasUnsavedEdits();
    const primaryPath = caseSelection.primaryPath;
    const addfiles = caseSelection.addfiles;
    void (async () => {
      try {
        let loaded = true;
        let loadError: unknown = null;
        try {
          await retryWhileBusy(
            () =>
              loadCase.mutateAsync({
                sessionId,
                request: {
                  primary_path: primaryPath,
                  addfiles: addfiles.length > 0 ? addfiles : null,
                },
              }),
            RELOAD_RETRY_DELAYS_MS,
          );
          toast.dismiss(NOT_REOPENED_TOAST_ID);
        } catch (err) {
          if (pageIsLeaving()) return;
          if (!(err instanceof ProblemDetailsError) || isBusyRefusal(err)) {
            // That says nothing about the case, so the page keeps it and its edits.
            caseNotReopened(baseName(primaryPath), err);
            return;
          }
          loaded = false;
          loadError = err;
        }
        if (loaded && replayEntries.length > 0) {
          const outcome = await replayEditsInto(sessionId, queryClient, replayEntries);
          reportReplay(outcome, replayEntries, 'a fresh copy of the case');
          return;
        }
        // The old clone is gone whether the re-load succeeded or failed, so
        // drop ALL clone state (incl. depths) here — a stale Undo must not
        // act on a clone that no longer exists. Done whether or not the
        // re-load succeeded so a failed re-load doesn't leave dangling clone state.
        if (cloneWasInitialized) {
          useCaseStore.setState({
            cloneInitialized: false,
            cloneUndoDepth: 0,
            cloneRedoDepth: 0,
          });
        }
        // The journal's edits did not come back with the file (it could not replay
        // them, or the re-load failed), so it starts over.
        useEditJournalStore.getState().reset();
        if (!loaded) {
          // The server will not have the case any more (its file is gone, say): the
          // page would go on showing one that no session holds.
          useCaseStore.getState().clearCase();
          toast.error(`Could not reopen ${baseName(primaryPath)}`, {
            id: NOT_REOPENED_TOAST_ID,
            description: `The session was lost, and the new one refused the case: ${describeError(loadError).replace(/\.+$/, '')}.${hadPendingEdits ? ' The edits made to it are lost.' : ''}`,
            duration: 12_000,
          });
        } else if (hadPendingEdits) {
          toast.info('Unsaved edits lost', {
            description:
              'The session expired while you had pending edits. The case was reloaded from its file; your changes were not saved.',
          });
        }
      } finally {
        // Drop out of the recovery state regardless of success/error.
        clearRecoveryInProgress();
      }
    })();
    // ``loadCase`` excluded for the same stability reason as createSession.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [recoveryInProgress, sessionId, caseSelection, clearRecoveryInProgress]);
}
