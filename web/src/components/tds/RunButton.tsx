import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Button } from '@/components/ui/button';
import {
  Tooltip,
  TooltipContent,
  TooltipPortal,
  TooltipProvider,
  TooltipTrigger,
} from '@/components/ui/tooltip';
import {
  useAbortRun,
  useCommitDisturbances,
  useRefreshTopology,
  useStartAfresh,
  useTdsInit,
  loadOperatingPointIntoStore,
} from '@/api/queries';
import type { TdsInitResult } from '@/api/types';
import { TopBarMenu, TopBarMenuItem } from '@/components/shell/TopBarMenu';
import { LazyMount } from '@/components/ui/Lazy';
import { lazyNamed } from '@/lib/lazyNamed';
import { ProblemDetailsError } from '@/api/client';
import { usePflowRunAction } from '@/lib/usePflowRunAction';
import { useCaseStore } from '@/store/case';
import { useRunSlotStore } from '@/store/runSlot';
import { useSessionStore } from '@/store/session';
import { usePflowStore } from '@/store/pflow';
import { disturbanceTime, useDisturbanceStore } from '@/store/disturbance';
import { useLayoutStore } from '@/store/layout';
import { useRunsStore } from '@/store/runs';
import { MAX_TDS_DAE_VARS, useUiStore } from '@/store/ui';
import { RunStream } from '@/streaming/RunStream';
import type { RunStreamError, TdsIntegratorWire, VarGroup } from '@/streaming/RunStream';
import { buildRunStreamWsUrl } from '@/streaming/wsUrl';
import { useRunReadiness, type RunRoutine } from '@/lib/useRunReadiness';
import { PFLOW_UNDER_WAY, TDS_UNDER_WAY } from '@/lib/runUnderWay';
import { useRequestedRun } from '@/lib/useRequestedRun';
import { reportAbortError } from '@/lib/abortRun';
import { describeError } from '@/lib/describeError';
import { toast } from '@/lib/toast';
import { unitBasesOf } from '@/lib/units';
import { describeScenario } from '@/lib/runLabel';
import { runDaeVars } from '@/lib/runDaeVars';
import { stemOf } from '@/lib/paths';
import { cn } from '@/lib/cn';

// The answer of Check initialisation is its own chunk, fetched the first time
// a check answers: the run button is on the first screen, the dialog is not.
const TdsInitResultDialog = lazyNamed(
  () => import('@/components/tds/TdsInitResultDialog'),
  'TdsInitResultDialog',
  'overlay',
);

/**
 * RunButton (v0.2). The top-bar primary action that consolidates v0.1's
 * PF-only ``Run`` into a PF-or-TDS controller.
 *
 * Mode selection (auto + manual):
 *
 * - Default mode is ``"tds"`` when the local disturbance editor has at
 *   least one disturbance (the user has expressed intent to run a
 *   transient simulation); ``"pf"`` otherwise.
 * - A small segmented control to the right of the button lets the user
 *   override the auto pick. Manual selection sticks until a state change
 *   (case load / reset) wipes it.
 * - In TDS mode, a menu on a chevron beside the button holds the secondary
 *   actions of the run: Check initialisation (with the reason it cannot be
 *   used now under it). The top bar has no room for a button of each at a laptop's width
 *   (`topBarLayout.ts`).
 *
 * State machine:
 *
 * - **Idle**: button enabled, label is "Run TDS" / "Run PF". Disabled if
 *   no case is loaded or no session is active (mirrors v0.1's behaviour
 *   so the same disabled-tooltip cause story applies).
 * - **Running (TDS)**: label is "Streaming…" with a spinner; the button
 *   becomes a single-shot abort affordance — clicking ``POST /abort``
 *   asks the substrate to halt, and the WS keeps streaming until the
 *   terminal ``done`` arrives. After the click the label becomes
 *   "Aborting…" + disabled until ``done``.
 * - **Running (PF)**: label is "Running PF…" + disabled (the PF wrapper
 *   has no abort path; mirrors v0.1).
 * - **Done / Error / Aborted (TDS)**: back to Idle. The next run starts at
 *   0 s from the case as it stands, and the one that ended stays in History as
 *   an earlier run, so the two can be compared.
 *
 * Error routing (per the v0.2 plan's R8 taxonomy):
 *
 * - WS ``run_not_found`` (close 4404) → non-modal warning toast inviting
 *   the user to run it again.
 * - WS ``buffer_evicted`` (a resume past the server's buffer) and
 *   ``client_lagged`` (this tab fell behind a live run): both are a resync
 *   that closes the stream, and each gets a non-modal warning toast worded for
 *   its cause, since only one of them is a dropped connection.
 * - WS ``protocol_error`` / ``worker_error`` → handled via the runs
 *   slice's ``markRunError`` path (already wired by ``RunStream``); the
 *   runtime-crash modal opens via the existing PF surface when the call
 *   came through the HTTP path.
 * - TDS ``done`` with ``converged === false`` AND ``abortedLocally !==
 *   true`` → ``NumericalErrorBanner`` (mounted in ``App.tsx``'s
 *   ``dockOverlay`` slot); this component does nothing extra here.
 * - TDS ``done`` with ``abortedLocally === true`` → run state flips to
 *   ``"aborted"`` (handled below) so the badge shows "Aborted at t=X".
 * - HTTP commit-disturbances 422 → routed via ``DisturbancePanel`` per-row
 *   error (the disturbance slice carries the error keyed by index); the
 *   button surfaces a compact toast pointing the user at the panel.
 * - A run always starts at 0 s. What an earlier run left in the session (its
 *   disturbances, which posting the list again would double, and the state it
 *   ended in, which the next would carry on from) is taken back first with a
 *   reload that keeps the edits (``useStartAfresh``), and nothing is said of
 *   it: the case is the one the user sees.
 *
 * The component is intentionally chunky — it owns the start-flow
 * orchestration (commit → open WS → wire callbacks → cleanup on unmount)
 * because there's no useful smaller boundary that doesn't either leak
 * mutation handles or fragment the lifecycle across components.
 */

export type RunMode = 'pf' | 'tds';

export interface RunButtonProps {
  /**
   * Draw the control in the setup of the analysis it runs (`store/runSlot.ts`)
   * and not where the component is mounted.
   */
  slotted?: boolean;
  className?: string;
  /**
   * Override the default ``vars`` set forwarded to ``start_tds``. When
   * unset, the value comes from ``useUiStore.tdsConfig.vars`` (the
   * TdsConfigPanel form — Unit 8). Tests pass an explicit value to
   * bypass the store coupling.
   */
  defaultVars?: readonly VarGroup[];
  /** Override the default final sim time. When unset, uses TdsConfigPanel's value. */
  defaultTf?: number;
  /**
   * Override the default fixed step (seconds). When unset, uses
   * TdsConfigPanel's value (which itself defaults to ``null`` →
   * substrate-adaptive).
   */
  defaultH?: number;
}

function Spinner() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 16 16"
      width="14"
      height="14"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      className="animate-spin"
    >
      <path d="M8 1.5 A6.5 6.5 0 1 1 1.5 8" />
    </svg>
  );
}

/** The spinner, sized by the class the run actions trigger gives its glyph. */
function SpinnerGlyph({ className }: { className?: string }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      className={cn('animate-spin', className)}
    >
      <path d="M8 1.5 A6.5 6.5 0 1 1 1.5 8" />
    </svg>
  );
}

/** A chevron pointing down: the trigger of the run actions menu, as on a split button. */
function RunActionsGlyph({ className }: { className?: string }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
    >
      <path d="M4 6.5 8 10.5 12 6.5" />
    </svg>
  );
}

export function RunButton({
  className,
  defaultVars,
  defaultTf,
  defaultH,
  slotted = false,
}: RunButtonProps) {
  // Drawn in the setup of the analysis it runs, the button does what that setup
  // is for, and there is no mode to choose.
  const slotElement = useRunSlotStore((s) => s.element);
  const slotMode = useRunSlotStore((s) => s.mode);
  const sessionId = useSessionStore((s) => s.sessionId);
  const isPfRunning = usePflowStore((s) => s.isRunning);
  const hasDisturbances = useDisturbanceStore((s) => s.disturbances.length > 0);
  // TDS args are owned by ``TdsConfigPanel`` (Unit 8) and live in
  // ``useUiStore``. Props remain as test-only overrides.
  const tdsConfig = useUiStore((s) => s.tdsConfig);
  // Unit 16/17: integrator preset + adaptive tolerance overrides. The
  // ``-auto`` / ``-manual`` suffix is a UI-side distinction; the wire
  // value is the suffix-stripped name. Manual mode exposes the inputs in
  // TdsConfigPanel; Auto uses the same defaults.
  const tdsIntegrator = useUiStore((s) => s.tdsIntegrator);
  const tdsToleranceOverrides = useUiStore((s) => s.tdsToleranceOverrides);
  // Unit 14: free-form ``tds_config_overrides`` dict from the TDS
  // Advanced key-value editor. Empty by default → no overrides forwarded.
  const tdsConfigOverridesCustom = useUiStore((s) => s.tdsConfigOverrides);
  // The load model an engine that takes one (Sienna) is asked for. Null sends
  // no field, leaving the choice to the server.
  const tdsLoadModel = useUiStore((s) => s.tdsLoadModel);

  // Active-run handle (if any) — drives the Run / Stop label switch.
  const activeRunId = useRunsStore((s) => s.activeRunId);
  const activeRun = useRunsStore((s) =>
    activeRunId === null ? null : (s.runs[activeRunId] ?? null),
  );

  const commitDisturbances = useCommitDisturbances();
  const startAfresh = useStartAfresh();
  const refreshTopology = useRefreshTopology();
  const abortRun = useAbortRun();
  const tdsInit = useTdsInit();

  // Mode = "auto" derived from disturbances + a manual override that
  // sticks until the user changes it again. Using ``null`` to mean
  // "follow the auto rule" lets a user toggle back to "auto" by clicking
  // the same mode they're on (we just clear the override).
  const [manualMode, setManualMode] = useState<RunMode | null>(null);
  const autoMode: RunMode = hasDisturbances ? 'tds' : 'pf';
  const mode: RunMode = (slotted ? slotMode : null) ?? manualMode ?? autoMode;

  // Toasts route through the global surface (Unit 3 of the v2.0 polish
  // plan: see `@/lib/toast` + `<Toaster />` mounted in AppShell). The
  // previous local-state toast slot has been retired — sonner stacks
  // multiple toasts and survives this component's unmount.

  // Active RunStream handle. Lives in a ref so renders don't re-create
  // it; cleaned up on unmount + on terminal events.
  const streamRef = useRef<RunStream | null>(null);
  // Track in-flight TDS attempts so the disabled state is correct between
  // "user clicked Run TDS" and "stream_start landed". Without this, the
  // button would briefly re-enable while the WS is still in handshake.
  const [tdsStarting, setTdsStarting] = useState(false);
  // Once the user clicks Abort we lock the button to "Aborting…" until
  // the WS emits the terminal ``done``. Tracked locally because the runs
  // slice's ``abortedLocally`` flag flips on HTTP success — independent
  // of when the substrate actually exits.
  const [aborting, setAborting] = useState(false);

  // The "Check initialisation" action beside the run control: its dialog's
  // open flag and the payload it shows (the result, or the error). Both are
  // set only in the mutation callbacks and cleared in the click handler, so
  // the render stays pure.
  const [tdsInitOpen, setTdsInitOpen] = useState(false);
  const [tdsInitResult, setTdsInitResult] = useState<TdsInitResult | null>(null);
  const [tdsInitError, setTdsInitError] = useState<Error | null>(null);
  // The box (none of its own on the page) round the run actions menu, through
  // which its dialog finds the menu's trigger to give the focus back to.
  const runActionsAnchor = useRef<HTMLSpanElement>(null);

  // Cleanup the stream on unmount so a navigation-away mid-run doesn't
  // leave a dangling WS. Idempotent — RunStream.dispose() guards against
  // double-call.
  useEffect(() => {
    return () => {
      streamRef.current?.dispose();
      streamRef.current = null;
    };
  }, []);

  const isTdsTerminal =
    activeRun !== null &&
    (activeRun.state === 'done' || activeRun.state === 'error' || activeRun.state === 'aborted');
  const isTdsRunning =
    activeRun !== null &&
    !isTdsTerminal &&
    (activeRun.state === 'starting' || activeRun.state === 'streaming');

  // Reset the local "aborting" flag once the WS has emitted the terminal
  // ``done`` (the run state flips to ``aborted`` / ``done`` / ``error``).
  // Reset while rendering, which React follows at once with a render of the
  // reset flag, so no render with a run that ended says "Aborting…".
  if (isTdsTerminal && aborting) setAborting(false);

  // When the WS done arrives with ``abortedLocally === true``, flip the
  // run state from ``done`` to ``aborted`` so the badge + banner can read
  // the right surface from a single field. RunStream emits ``done`` in
  // both cases (the wire format has no aborted flag).
  useEffect(() => {
    if (activeRun === null) return;
    if (
      activeRun.state === 'done' &&
      activeRun.abortedLocally &&
      activeRun.tCurrent < activeRun.tf
    ) {
      useRunsStore.getState().markRunAborted(activeRun.runId);
    }
  }, [activeRun]);

  // The Run-readiness hook (Unit 4 of the v2.0 polish plan) is the
  // single source of truth for "why is this Run button disabled". The
  // hook subscribes to the case + session stores plus the
  // routine-specific prerequisites (sweep-in-progress for any routine). We pass the active mode so the same
  // button surface reuses the right gate as the user toggles between
  // PF and TDS.
  const readinessRoutine: RunRoutine = mode === 'pf' ? 'pflow' : 'tds';
  const readiness = useRunReadiness(readinessRoutine);
  const disabledReason = readiness.disabledReason;

  // ---- TDS start flow -----------------------------------------------------

  const startTds = async () => {
    if (!sessionId) return;
    setTdsStarting(true);

    // Step 1: take back what an earlier run left in the session, so this one
    // starts at 0 s from the case as it stands.
    try {
      await startAfresh.mutateAsync(sessionId);
    } catch (err) {
      setTdsStarting(false);
      toast.error('TDS error', { description: `The run did not start: ${describeError(err)}` });
      return;
    }

    // Step 2: commit disturbances if non-empty. The substrate's
    // ``AddDisturbancesRequest`` has ``min_length=1`` so an empty list
    // would 422 — skip the call entirely for free-evolution runs. Read now, since
    // a snapshot's own may have been put on the list just above.
    const disturbances = useDisturbanceStore.getState().disturbances;
    if (disturbances.length > 0) {
      try {
        await commitDisturbances.mutateAsync({
          sessionId,
          disturbances: disturbances.map((d) => d.spec),
        });
      } catch (err) {
        setTdsStarting(false);
        const detail = describeError(err);
        toast.error('TDS error', {
          description: !(err instanceof ProblemDetailsError)
            ? detail
            : err.status === 422
              ? `Disturbance rejected: ${detail}. Fix the failing row and retry.`
              : `Could not commit disturbances: ${detail}`,
        });
        return;
      }
    }

    // A run that schedules nothing and whose case defines no event of its own
    // (a line trip in the file, or one a bundle or snapshot replayed) has
    // nothing to disturb it. Say so before the user wonders what is wrong, and
    // where the fault goes. With events from the case the run does move, and
    // the setup lists them, so there is nothing to warn about.
    if (
      disturbances.length === 0 &&
      (useCaseStore.getState().topology?.events ?? []).length === 0
    ) {
      toast.info('No fault is set', {
        description:
          'Neither the list of disturbances nor the case schedules a fault, a trip or a parameter change, so nothing disturbs this run. Add a fault under Disturbances in the time-domain setup (Analysis tab) and run again.',
        duration: 8000,
      });
    }

    // Step 3: open the WebSocket. Cleanly tear down any prior stream
    // first (defensive — a stale handle would race the new one).
    streamRef.current?.dispose();
    streamRef.current = null;

    const tf = defaultTf ?? tdsConfig.tf;
    const vars = defaultVars ?? tdsConfig.vars;
    // ``h`` is special: ``null`` from the store means "use the ANDES
    // default step" → omit from the wire payload entirely. The
    // ``defaultH`` prop overrides only when explicitly set.
    const h = defaultH !== undefined ? defaultH : (tdsConfig.h ?? undefined);
    // Unit 17: derive wire-side integrator + override payload from the
    // UI-side preset. The two fixed-step integrators ship only the
    // integrator key; the variable-step presets (Auto / Manual) ship the
    // overrides too: the user's last-edited Manual values are preserved
    // in the store and re-used in Auto mode (the inputs are hidden but
    // the values stick). Manual mode adds ``min_step`` only when it is
    // above 0: 0 means "not set" and lets the server keep the case's own
    // floor. ``h`` goes as before whatever the integrator; the
    // variable-step ones ignore it on the server.
    const wireIntegrator: TdsIntegratorWire =
      tdsIntegrator === 'trapezoidal' || tdsIntegrator === 'backeuler'
        ? tdsIntegrator
        : tdsIntegrator === 'trap_adapt-auto' || tdsIntegrator === 'trap_adapt-manual'
          ? 'trap_adapt'
          : 'qndf';
    // Base overrides: the structured rtol/atol/max_step preset
    // (variable-step modes only). Unit 14 then merges the free-form
    // editor dict on top (the editor wins on key collisions). An empty
    // editor + a fixed-step integrator → ``undefined`` so the wire stays
    // minimal and behaviour is unchanged for the default path.
    const isFixedStep = tdsIntegrator === 'trapezoidal' || tdsIntegrator === 'backeuler';
    const isManualPreset = tdsIntegrator === 'trap_adapt-manual' || tdsIntegrator === 'qndf-manual';
    const baseOverrides: Record<string, number> | undefined = isFixedStep
      ? undefined
      : {
          rtol: tdsToleranceOverrides.rtol,
          atol: tdsToleranceOverrides.atol,
          max_step: tdsToleranceOverrides.maxStep,
          ...(isManualPreset && tdsToleranceOverrides.minStep > 0
            ? { min_step: tdsToleranceOverrides.minStep }
            : {}),
        };
    const hasCustomOverrides = Object.keys(tdsConfigOverridesCustom).length > 0;
    const tdsConfigOverrides =
      baseOverrides === undefined && !hasCustomOverrides
        ? undefined
        : { ...(baseOverrides ?? {}), ...tdsConfigOverridesCustom };
    // The frequency controllers set in the TDS tab go with the run, and so do
    // the variables that show each one at work on its device (the command it
    // received, its current, its state of charge), after the user's own picks.
    const controllers = tdsConfig.controllers;
    const daeVars = runDaeVars(tdsConfig.daeVars, controllers, MAX_TDS_DAE_VARS);
    const tdsArgs = {
      tf,
      vars,
      ...(daeVars.length === 0 ? {} : { daeVars }),
      ...(controllers.length === 0 ? {} : { controllers: controllers.map((c) => c.spec) }),
      ...(h === undefined ? {} : { h }),
      integrator: wireIntegrator,
      ...(tdsConfigOverrides === undefined ? {} : { tdsConfigOverrides }),
      ...(tdsLoadModel === null ? {} : { loadModel: tdsLoadModel }),
    };

    const scenario = describeScenario(disturbances.map((d) => d.spec));
    // When the system is first disturbed, by what is scheduled here or by an
    // event of the case's own: the response metrics offer to start there.
    const eventTimes = [
      ...disturbances.map((d) => disturbanceTime(d.spec)),
      ...(useCaseStore.getState().topology?.events ?? []).map((e) => e.t),
    ].filter((t) => Number.isFinite(t) && t >= 0);
    const disturbedAt = eventTimes.length === 0 ? undefined : Math.min(...eventTimes);
    const casePath = useCaseStore.getState().selection?.primaryPath ?? null;
    const stream = new RunStream({
      sessionId,
      wsUrl: buildRunStreamWsUrl(),
      tdsArgs,
      // The run keeps the case's bases (rated kV, system frequency) so its
      // values stay readable in kV and Hz after another case is loaded.
      bases: unitBasesOf(useCaseStore.getState().topology),
      // What the run does to the system, so the legend and the history can
      // name it ("TDS #3 - fault bus 7") and not show its id.
      ...(scenario === undefined ? {} : { scenario }),
      ...(disturbedAt === undefined ? {} : { disturbedAt }),
      // Which case the run is of, so an export of it says so after another
      // case is opened. A system with no file behind it has no name to keep.
      ...(casePath === null ? {} : { caseName: stemOf(casePath) }),
      maxRateHz: tdsConfig.maxRateHz,
      onStart: () => {
        // ``RunStream`` already populated the runs slice via
        // ``startRun``. What is left is to show the run where it is plotted,
        // so the user does not have to find the Plot tab while it streams:
        // the user asked for this run, so the Results bar opens on it.
        setTdsStarting(false);
        const layout = useLayoutStore.getState();
        layout.showResultsTab('plot');
      },
      onDone: (event) => {
        // RunStream marked the run done in the slice; cleanup the stream
        // handle so a stale instance doesn't dangle.
        streamRef.current?.dispose();
        streamRef.current = null;
        // What the run's controllers did: kept beside them in the TDS tab,
        // and said once here, since the plot is what is on screen now. Only
        // while the list is still the one the run was started with.
        if (
          event.controllers !== undefined &&
          useUiStore.getState().tdsConfig.controllers === controllers
        ) {
          const acted = event.controllers;
          useUiStore.getState().setTdsControllerResults(acted);
          const say = (outcome: string) =>
            toast.info('Frequency control', {
              description: `${outcome}Under ANDES variables, the plot has each device's Pext (the power it was told to add, per unit) and current. The Messages tab says the same in words.`,
              duration: 10000,
            });
          // Only a run with controllers needs the words for them.
          void import('@/lib/tdsControllers').then(
            ({ summariseResults }) => say(`${summariseResults(acted)} `),
            () => say(''),
          );
        }
        // Surface the post-TDS operating point in the data grid. TDS never
        // writes usePflowStore.lastRun, so without this the Buses grid sits
        // empty after a TDS-only run. Best-effort, read-only.
        //
        // A stream returns no topology, so the cached one is still that of
        // before the run. Read it again, for its state. Not
        // at stream_start: the run holds the session until it ends, and a
        // read in the meantime is refused as busy. Nor beside the operating
        // point: that read holds the session too, so the topology waits for it.
        void loadOperatingPointIntoStore(sessionId).then(() => refreshTopology(sessionId));
      },
      onError: (err: RunStreamError) => {
        setTdsStarting(false);
        // No topology read here, unlike onDone: a dropped connection leaves
        // the run holding the session.
        if (err.code === 'run_not_found') {
          toast.warning(
            'Run no longer available on the server (it may have been restarted). Run it again.',
          );
        } else if (err.code === 'buffer_evicted') {
          toast.warning(
            'Connection dropped too long; part of the run is kept. Run it again for the whole of it.',
          );
        } else if (err.code === 'client_lagged') {
          // The connection never dropped: this tab read the stream more slowly
          // than the run produced it, and the server stopped sending.
          toast.warning(
            'This tab fell too far behind the run and missed frames, so the plot is incomplete. Run it again for the whole of it.',
          );
        } else {
          // protocol_error / worker_error / max_retries — surface as a
          // hard error toast. The runs slice was already marked errored
          // by RunStream, so the NumericalErrorBanner ALSO surfaces.
          toast.error('TDS error', { description: `${err.code}: ${err.reason}` });
        }
        streamRef.current?.dispose();
        streamRef.current = null;
      },
    });
    streamRef.current = stream;
    // From here on the session is in the state this run leaves it in.
    useDisturbanceStore.getState().setLeftovers(true);
    stream.start();
  };

  // ---- check-initialisation flow ------------------------------------------

  const onCheckInit = () => {
    if (!sessionId) return;
    setTdsInitResult(null);
    setTdsInitError(null);
    tdsInit.mutate(
      { sessionId },
      {
        onSuccess: (data) => {
          setTdsInitResult(data);
          setTdsInitOpen(true);
        },
        onError: (err) => {
          // The dialog shows the error either way (a 422 with the server's
          // detail, anything else with its message); only a failure without a
          // server detail is also toasted, as a failed start is.
          setTdsInitError(err);
          setTdsInitOpen(true);
          if (!(err instanceof ProblemDetailsError)) {
            toast.error('Initialisation check failed', { description: describeError(err) });
          }
        },
      },
    );
  };

  // ---- abort flow ---------------------------------------------------------

  const onAbort = () => {
    if (!sessionId) return;
    if (activeRun === null) return;
    setAborting(true);
    abortRun.mutate(sessionId, {
      onError: (err) => {
        setAborting(false);
        reportAbortError(err);
      },
    });
  };

  // ---- PF flow ------------------------------------------------------------

  const onClickPf = usePflowRunAction();

  // ---- click dispatcher ---------------------------------------------------

  const onClickPrimary = () => {
    if (mode === 'pf') {
      onClickPf();
      return;
    }
    // TDS branch.
    if (isTdsRunning) {
      onAbort();
      return;
    }
    void startTds();
  };

  // ---- a run asked for by a command ---------------------------------------

  // "Run power flow (PF)" and "Run time-domain simulation (TDS)" in the Run
  // menu and the palette: the button goes to that mode and the run starts as
  // by a click on it. The command has checked that the routine can run; what
  // only this button knows (a run under way) is said here.
  useRequestedRun(['pflow', 'tds'], (routine) => {
    if (isPfRunning || isTdsRunning || tdsStarting || tdsInit.isPending) {
      toast.info('A run is already in progress', {
        description: 'Wait for it to finish, or stop it with the Run button, and ask again.',
      });
      return;
    }
    if (routine === 'pflow') {
      setManualMode('pf');
      onClickPf();
      return;
    }
    setManualMode('tds');
    void startTds();
  });

  // ---- label + state ------------------------------------------------------

  let primaryLabel: string;
  let primaryDisabled = false;
  let primaryShowSpinner = false;
  let primaryTestId: string;
  let primaryVariant: 'primary' | 'danger' = 'primary';

  if (mode === 'pf') {
    primaryTestId = 'run-pflow-button';
    if (isPfRunning) {
      primaryLabel = 'Running PF…';
      primaryDisabled = true;
      primaryShowSpinner = true;
    } else {
      primaryLabel = 'Run PF';
    }
  } else {
    primaryTestId = 'run-tds-button';
    if (
      aborting ||
      (isTdsRunning && (abortRun.isPending || (activeRun?.abortedLocally ?? false)))
    ) {
      // An abort sent from elsewhere (Esc) sets ``abortedLocally`` too, so the
      // button says so whichever of them asked.
      primaryLabel = 'Stopping…';
      primaryDisabled = true;
      primaryShowSpinner = true;
    } else if (isTdsRunning) {
      primaryLabel = 'Stop run';
      primaryVariant = 'danger';
    } else if (tdsStarting || commitDisturbances.isPending) {
      primaryLabel = 'Streaming…';
      primaryDisabled = true;
      primaryShowSpinner = true;
    } else {
      primaryLabel = 'Run TDS';
    }
  }

  const allDisabled = primaryDisabled || disabledReason !== null || tdsInit.isPending;

  const primaryButton = (
    <Button
      type="button"
      variant={primaryVariant}
      size="md"
      disabled={allDisabled}
      onClick={onClickPrimary}
      data-testid={primaryTestId}
      aria-describedby={disabledReason ? 'run-button-disabled-reason-text' : undefined}
      className={cn('min-w-[120px]', className)}
    >
      {primaryShowSpinner ? (
        <>
          <Spinner />
          <span>{primaryLabel}</span>
        </>
      ) : (
        <span>{primaryLabel}</span>
      )}
    </Button>
  );

  // ---- mode selector ------------------------------------------------------

  const modeSelector = (
    <div
      role="radiogroup"
      aria-label="Run mode"
      data-testid="run-mode-selector"
      className={cn(
        'inline-flex overflow-hidden rounded-[var(--radius-md)]',
        'border-border border text-xs',
      )}
    >
      <button
        type="button"
        role="radio"
        aria-checked={mode === 'pf'}
        data-testid="run-mode-pf"
        title="Power flow: solve the steady state of the case"
        // Disable mode-switching while a run is active so a mid-flight
        // change can't strand the TDS state.
        disabled={isPfRunning || isTdsRunning || tdsStarting}
        onClick={() => setManualMode('pf')}
        className={cn(
          'px-2 py-0.5 transition-colors',
          mode === 'pf'
            ? 'bg-primary/15 text-foreground'
            : 'text-muted-foreground hover:text-foreground',
          'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
          'disabled:cursor-not-allowed disabled:opacity-50',
        )}
      >
        PF
      </button>
      <button
        type="button"
        role="radio"
        aria-checked={mode === 'tds'}
        data-testid="run-mode-tds"
        title="Time-domain simulation: step the case through time, applying the faults set under Disturbances"
        disabled={isPfRunning || isTdsRunning || tdsStarting}
        onClick={() => setManualMode('tds')}
        className={cn(
          'px-2 py-0.5 transition-colors',
          'border-border border-l',
          mode === 'tds'
            ? 'bg-primary/15 text-foreground'
            : 'text-muted-foreground hover:text-foreground',
          'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
          'disabled:cursor-not-allowed disabled:opacity-50',
        )}
      >
        TDS
      </button>
    </div>
  );

  // ---- run actions menu: Check initialisation -----------------------------

  // The check is offered only when a TDS run could start (the readiness of
  // the run button), and not while a run, a power flow or the check itself is
  // under way. The reason is derived during render, like the run button's own
  // disabled reason, and the menu shows it under the entry.
  //
  // The check is a secondary action of the run control, so it is an entry of
  // the menu beside the run button and not a button of its own in the top bar,
  // which has no room for one at a laptop's width (`topBarLayout.ts`).
  const checkReason =
    disabledReason ??
    (tdsInit.isPending
      ? 'The check is under way.'
      : isTdsRunning || tdsStarting
        ? TDS_UNDER_WAY
        : isPfRunning
          ? PFLOW_UNDER_WAY
          : null);

  const runActionsMenu = (
    <span ref={runActionsAnchor} className="contents">
      <TopBarMenu
        label="More run actions"
        triggerAriaLabel={
          tdsInit.isPending ? 'More run actions: checking the initialisation' : undefined
        }
        menuLabel="Run actions"
        icon={tdsInit.isPending ? SpinnerGlyph : RunActionsGlyph}
        iconOnly
        testId="run-actions"
        triggerClassName="border-border border"
      >
        <TopBarMenuItem
          testId="tds-init-check"
          title="Initialise the time-domain run without stepping it, and report whether every dynamic model starts at a steady state"
          unavailableReason={checkReason ?? undefined}
          onClick={onCheckInit}
        >
          {tdsInit.isPending ? 'Checking…' : 'Check initialisation'}
        </TopBarMenuItem>
      </TopBarMenu>
    </span>
  );

  // ---- render -------------------------------------------------------------

  const control = (
    <div className="flex flex-wrap items-center gap-2">
      {disabledReason ? (
        <TooltipProvider delayDuration={150}>
          <Tooltip>
            <TooltipTrigger asChild>
              <span tabIndex={0} className="inline-block">
                {primaryButton}
              </span>
            </TooltipTrigger>
            <TooltipPortal>
              <TooltipContent id="run-button-disabled-reason">{disabledReason}</TooltipContent>
            </TooltipPortal>
          </Tooltip>
        </TooltipProvider>
      ) : (
        primaryButton
      )}
      {/* The tooltip above only exists while it is open, so the reason is also
          kept in the page as text the button's aria-describedby can reach. */}
      {disabledReason ? (
        <span id="run-button-disabled-reason-text" className="sr-only">
          {disabledReason}
        </span>
      ) : null}
      {mode === 'tds' ? runActionsMenu : null}
      {slotted ? null : modeSelector}
    </div>
  );

  return (
    <>
      {!slotted ? control : slotElement === null ? null : createPortal(control, slotElement)}
      {/* The setup can be closed or on another analysis while a run goes on, and the
          way to stop it stays in the top bar. */}
      {slotted && isTdsRunning ? (
        <Button
          type="button"
          variant="danger"
          size="sm"
          data-testid="top-bar-abort"
          disabled={aborting || abortRun.isPending || (activeRun?.abortedLocally ?? false)}
          onClick={onAbort}
        >
          Stop run
        </Button>
      ) : null}
      <LazyMount when={tdsInitOpen} onLoadFailed={() => setTdsInitOpen(false)}>
        <TdsInitResultDialog
          open={tdsInitOpen}
          onOpenChange={setTdsInitOpen}
          result={tdsInitResult}
          error={tdsInitError}
          onCloseAutoFocus={(event) => {
            // The entry the check was asked from is in a menu that closed, so
            // the focus goes back to the menu's trigger, beside the run button.
            const target = runActionsAnchor.current?.querySelector<HTMLButtonElement>(
              'button[aria-haspopup="menu"]',
            );
            if (target !== null && target !== undefined && target.isConnected) {
              event.preventDefault();
              target.focus();
            }
          }}
        />
      </LazyMount>
    </>
  );
}
