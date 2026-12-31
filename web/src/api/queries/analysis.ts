/**
 * The analysis routines on a solved power flow: eigenvalues, continuation power flow
 * (the nose curve and the QV curve), state estimation, and island detection.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { UseMutationResult, UseQueryResult } from '@tanstack/react-query';
import { andesClient, TIMEOUTS } from '@/api/client';
import type {
  ConnectivityResult,
  CpfQvRunRequest,
  CpfResult,
  EigParticipationResponse,
  EigResult,
  EigSweepResponse,
  SeMeasurementsGeneratedResponse,
  SeResult,
  SessionId,
} from '@/api/types';
import { useAnalyzeStore } from '@/store/analyze';
import { useConnectivityStore } from '@/store/connectivity';
import { startingPowerFlow } from '@/lib/startingPowerFlow';
import { usePflowOptionsStore } from '@/store/pflowOptions';
import { useSessionStore } from '@/store/session';
import { engineField, engineForOpNow, runEngineNow } from '@/lib/chosenEngines';
import { cpfRequestBody, type CpfRunOptions } from '@/lib/cpfOptions';
import { queryKeys } from './keys';
import { useReadableSession } from './caseReady';
import { failJob, reconcileJobSuccess, registerJob } from './jobGlue';

/**
 * ``POST /api/sessions/{id}/eig`` — runs eigenvalue analysis.
 *
 * On success: writes through to ``useAnalyzeStore.setEigResult`` so
 * EIGScatter / EIGParticipationTable / EIGDampingChart can read
 * synchronously, and seeds the TanStack Query cache so hooks reading
 * via ``queryKeys.eig`` see the same value.
 *
 * Errors:
 *
 * - 409 ``EigPrerequisiteError`` — the engine has no operating point to start
 *   from. The AnalyzePanel shows what the server says, with its way out.
 * - 422 ``UnsupportedModelsError`` — the case has dynamic models the engine does
 *   not have, and the run was not told to go without them.
 * - 422 ``EigComputationError`` — the routine raised (singular
 *   Jacobian after regularization, etc.); surfaced as a banner.
 */
/**
 * What an eigenvalue run is started with: the session, the load model where one is asked
 * for (left out, the server's choice), and whether the run goes without the dynamic models
 * its engine does not have. A bare session id is the run with no choice.
 */
export interface EigRunVars {
  sessionId: SessionId;
  loadModel?: string;
  leaveOutUnsupported?: boolean;
}

function eigRunVars(vars: SessionId | EigRunVars): EigRunVars {
  return typeof vars === 'string' ? { sessionId: vars } : vars;
}

export function useEigRun(): UseMutationResult<EigResult, Error, SessionId | EigRunVars> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (vars: SessionId | EigRunVars) => {
      const { sessionId, loadModel, leaveOutUnsupported } = eigRunVars(vars);
      const engine = runEngineNow('eig');
      return await andesClient.post<EigResult>(`/sessions/${encodeURIComponent(sessionId)}/eig`, {
        body: {
          ...engineField(engine),
          ...startingPowerFlow('eig', engine),
          ...(loadModel === undefined ? {} : { load_model: loadModel }),
          ...(leaveOutUnsupported === true ? { leave_out_unsupported: true } : {}),
        },
        timeoutMs: TIMEOUTS.pflowRun,
      });
    },
    onMutate: () => ({ jobId: registerJob('eig', engineField(runEngineNow('eig'))) }),
    onSuccess: (data, vars, ctx) => {
      useAnalyzeStore.getState().setEigResult(data);
      queryClient.setQueryData(queryKeys.eig(eigRunVars(vars).sessionId), data);
      if (ctx) reconcileJobSuccess(ctx.jobId, data);
    },
    onError: (err, _vars, ctx) => {
      if (ctx) failJob(ctx.jobId, err);
    },
  });
}

/**
 * Request body of ``POST /api/sessions/{id}/eig/sweep``, with the session it
 * goes to. All four fields are required by the server.
 */
export interface EigSweepVars {
  sessionId: SessionId;
  /** ANDES model name, e.g. 'GENROU'. */
  model: string;
  /**
   * idx of the device within the model, as text, e.g. '1'. The server types
   * it as a string and matches it to a numeric idx by its text.
   */
  idx: string;
  /** Parameter name as ANDES names it, e.g. 'M'. */
  param: string;
  /** The values to take the eigenvalues at, in order: 1 to 200 finite numbers. */
  values: number[];
}

/**
 * ``POST /api/sessions/{id}/eig/sweep``: the eigenvalues at each of a list of
 * values of one parameter of one device (root locus data). Synchronous, like
 * ``POST /eig``. Each value costs a read, a setup, a power flow and an
 * eigenvalue analysis of the case, so the time grows with the number of
 * values and so does the timeout (``TIMEOUTS.eigSweepPoint`` for each value).
 *
 * ``points[i]`` of the answer is at ``values[i]`` of the request. No mode is
 * followed through the sweep, so a client drawing root loci matches the modes
 * itself. ``tds_initialized`` is not changed by the sweep, and a sweep whose
 * points differ in ``mode_count`` is refused (422), not answered with lists of
 * different lengths. The server runs it as a job of kind ``eig``, as it does
 * the single run, and so does the client's mirror of it.
 *
 * On success: writes through to ``useAnalyzeStore.setEigSweepResult`` so the
 * sweep panel reads it synchronously, and seeds the TanStack Query cache at
 * ``queryKeys.eigSweep(sessionId)``.
 *
 * Errors:
 *
 * - 404: session not found or already closed, OR the case has no such model,
 *   device or parameter.
 * - 409: no case loaded OR the power flow of the case, solved first with the settings of
 *   the power flow form, does not converge.
 * - 422: the values are not 1 to 200 finite numbers, OR a point failed: its
 *   system did not set up, its power flow did not converge, the eigenvalue
 *   routine failed, or it has another number of eigenvalues than the first
 *   point. The detail names the value. A failed point fails the whole sweep:
 *   no answer carries a point without its eigenvalues.
 */
export function useEigSweepRun(): UseMutationResult<EigSweepResponse, Error, EigSweepVars> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ sessionId, model, idx, param, values }: EigSweepVars) => {
      const engine = engineForOpNow('eig', 'run_eig_sweep');
      return await andesClient.post<EigSweepResponse>(
        `/sessions/${encodeURIComponent(sessionId)}/eig/sweep`,
        {
          body: {
            model,
            idx,
            param,
            values,
            ...engineField(engine),
            ...startingPowerFlow('eig', engine),
          },
          // A power flow's time, and a point's for each value.
          timeoutMs: TIMEOUTS.pflowRun + values.length * TIMEOUTS.eigSweepPoint,
        },
      );
    },
    // The job keeps the body it was sent, under the server's names, as the
    // server's own record of the job does (kind "eig", like the single run).
    onMutate: ({ model, idx, param, values }) => ({
      jobId: registerJob('eig', { model, idx, param, values }),
    }),
    onSuccess: (data, { sessionId }, ctx) => {
      useAnalyzeStore.getState().setEigSweepResult(data);
      queryClient.setQueryData(queryKeys.eigSweep(sessionId), data);
      if (ctx) reconcileJobSuccess(ctx.jobId, data);
    },
    onError: (err, _vars, ctx) => {
      if (ctx) failJob(ctx.jobId, err);
    },
  });
}

/**
 * ``GET /api/sessions/{id}/eig/modes/{modeIdx}/participation`` —
 * per-mode participation factor row.
 *
 * Gating: enabled only when (a) a session is active AND (b) the
 * caller has selected a non-null mode. The store's ``selectedModeId``
 * provides the trigger; consumers pass it through.
 *
 * Cache key includes ``modeIdx`` so switching modes triggers a fresh
 * fetch; the result is cached per-mode so re-clicking the same
 * eigenvalue is instant.
 */
export function useEigParticipation(
  modeIdx: number | null,
): UseQueryResult<EigParticipationResponse, Error> {
  const sessionId = useReadableSession();
  // The modes on screen are of the run of one engine, whose participation this is.
  const engine = useAnalyzeStore((s) => s.eigResult?.engine ?? null);
  const enabled = sessionId !== null && modeIdx !== null;
  return useQuery({
    queryKey:
      enabled && sessionId !== null && modeIdx !== null
        ? [...queryKeys.eigParticipation(sessionId, modeIdx), engine]
        : ['eig-participation', 'noop'],
    enabled,
    staleTime: 60_000,
    queryFn: async () => {
      if (!sessionId || modeIdx === null) {
        throw new Error('useEigParticipation enabled without session/mode');
      }
      return await andesClient.get<EigParticipationResponse>(
        `/sessions/${encodeURIComponent(sessionId)}/eig/modes/${modeIdx}/participation`,
        { query: engineField(engine), timeoutMs: TIMEOUTS.workspace },
      );
    },
  });
}

/**
 * What one run of the nose curve is asked for: the session, and the settings
 * of ``CpfRunOptions`` (``lib/cpfOptions``). ``direction`` defaults to
 * ``'load'``. Q limits follow the switch of the power-flow options: the
 * continuation starts from the power flow, so the two run under one setting. ``maxIter`` maps onto ANDES's ``CPF.config.max_steps`` (which
 * controls truncation; the ANDES ``max_iter`` config is corrector iterations
 * per step, not total steps).
 */
export interface CpfRunVars extends Partial<Omit<CpfRunOptions, 'enforceQLimits'>> {
  sessionId: SessionId;
}

/** Request body shape for ``POST /api/sessions/{id}/cpf/qv``. */
export interface CpfQvRunVars {
  sessionId: SessionId;
  /** Bus idx to draw the QV-curve at (must have a PQ device). */
  busIdx: string;
  /** Optional reactive-power range; ANDES default is 5.0. */
  qRange?: number;
}

/** The Q-limit switch of the power-flow options, which a continuation shares. */
function sharedEnforceQLimits(): boolean | null {
  return usePflowOptionsStore.getState().options.enforceQLimits;
}

/**
 * ``POST /api/sessions/{id}/cpf`` — runs continuation power flow
 * (PV-curve / nose-curve) on the session.
 *
 * On success: writes through to ``useAnalyzeStore.setCpfResult`` so
 * ``CPFCurveChart`` can read synchronously; seeds the TanStack Query
 * cache so hooks reading via ``queryKeys.cpf`` see the same value.
 *
 * Errors:
 *
 * - 409 ``CpfPrerequisiteError`` — Q limits are to be enforced and the solved
 *   power flow leaves a generator past one. The AnalyzePanel shows what the
 *   server says, with a button that runs the power flow with the shared switch on.
 * - 422 ``CpfRequestError`` — a custom direction the case cannot take.
 * - 422 ``CpfDivergedError`` — the routine raised; surfaced as a
 *   banner.
 *
 * Note: a clean ``False`` return from ``ss.CPF.run`` (e.g., hit
 * ``max_steps`` before nose) does NOT raise — the response carries
 * ``truncated=true`` and ``nose_idx=-1`` so the UI can render the
 * truncation note inline rather than as an error.
 */
export function useCpfRun(): UseMutationResult<CpfResult, Error, CpfRunVars> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ sessionId, ...options }: CpfRunVars) => {
      const body = cpfRequestBody({
        ...options,
        direction: options.direction ?? 'load',
        enforceQLimits: sharedEnforceQLimits(),
      });
      const engine = runEngineNow('cpf');
      return await andesClient.post<CpfResult>(`/sessions/${encodeURIComponent(sessionId)}/cpf`, {
        body: { ...body, ...engineField(engine), ...startingPowerFlow('cpf', engine) },
        timeoutMs: TIMEOUTS.cpfRun,
      });
    },
    onMutate: ({ direction }) => ({
      jobId: registerJob('cpf', { direction: direction ?? 'load' }),
    }),
    onSuccess: (data, { sessionId }, ctx) => {
      useAnalyzeStore.getState().setCpfResult(data);
      queryClient.setQueryData(queryKeys.cpf(sessionId), data);
      if (ctx) reconcileJobSuccess(ctx.jobId, data);
    },
    onError: (err, _vars, ctx) => {
      if (ctx) failJob(ctx.jobId, err);
    },
  });
}

/**
 * ``POST /api/sessions/{id}/cpf/qv`` — runs a single-bus QV-curve
 * continuation. Same wire-shape response as ``useCpfRun``; the
 * ``mode`` discriminator on the result is ``"qv"`` so the chart
 * labels the X-axis "Q (pu)" instead of "lambda". Q limits follow the
 * switch of the power-flow options, as the nose curve's do.
 */
export function useCpfQvRun(): UseMutationResult<CpfResult, Error, CpfQvRunVars> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ sessionId, busIdx, qRange }: CpfQvRunVars) => {
      const engine = engineForOpNow('cpf', 'run_cpf_qv');
      const body: Partial<CpfQvRunRequest> = {
        bus_idx: busIdx,
        ...engineField(engine),
        ...startingPowerFlow('cpf', engine),
      };
      if (qRange !== undefined) body.q_range = qRange;
      const enforceQLimits = sharedEnforceQLimits();
      if (enforceQLimits !== null) body.enforce_q_limits = enforceQLimits;
      return await andesClient.post<CpfResult>(
        `/sessions/${encodeURIComponent(sessionId)}/cpf/qv`,
        { body, timeoutMs: TIMEOUTS.cpfRun },
      );
    },
    onMutate: ({ busIdx }) => ({ jobId: registerJob('cpf-qv', { bus_idx: busIdx }) }),
    onSuccess: (data, { sessionId }, ctx) => {
      useAnalyzeStore.getState().setCpfResult(data);
      queryClient.setQueryData(queryKeys.cpf(sessionId), data);
      if (ctx) reconcileJobSuccess(ctx.jobId, data);
    },
    onError: (err, _vars, ctx) => {
      if (ctx) failJob(ctx.jobId, err);
    },
  });
}

/** Request body shape for ``POST /api/sessions/{id}/se/measurements/generate``. */
export interface SeGenerateMeasurementsVars {
  sessionId: SessionId;
  /** Optional integer seed for the Gaussian noise draw. */
  noiseSeed?: number;
}

/**
 * ``POST /api/sessions/{id}/se/measurements/generate`` — builds the
 * default measurement set (bus voltages + bus injections) from the
 * converged PF solution and caches it on the substrate worker.
 *
 * On success: writes the count through to
 * ``useAnalyzeStore.setSeMeasurementsCount`` so the AnalyzePanel can
 * enable the "Run state estimation" button and show the headline count; seeds the
 * TanStack Query cache so consumers reading via ``queryKeys.seMeasurements``
 * see the same value.
 *
 * Errors:
 *
 * - 422 — measurement-generation failure (rare; usually a model
 *   lookup raised inside ``add_bus_injection``).
 */
export function useSeGenerateMeasurements(): UseMutationResult<
  SeMeasurementsGeneratedResponse,
  Error,
  SeGenerateMeasurementsVars
> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ sessionId, noiseSeed }: SeGenerateMeasurementsVars) => {
      const engine = engineForOpNow('se', 'generate_measurements_from_pflow');
      const body: Record<string, unknown> = {
        ...engineField(engine),
        ...startingPowerFlow('se', engine),
      };
      if (noiseSeed !== undefined) body.noise_seed = noiseSeed;
      return await andesClient.post<SeMeasurementsGeneratedResponse>(
        `/sessions/${encodeURIComponent(sessionId)}/se/measurements/generate`,
        { body, timeoutMs: TIMEOUTS.pflowRun },
      );
    },
    onMutate: () => ({ jobId: registerJob('se-measurements') }),
    onSuccess: (data, { sessionId }, ctx) => {
      useAnalyzeStore.getState().setSeMeasurementsCount(data.count);
      // Generating fresh measurements invalidates any prior SE result —
      // the residuals would be measured against the old z values.
      useAnalyzeStore.getState().setSeResult(null);
      queryClient.setQueryData(queryKeys.seMeasurements(sessionId), data);
      if (ctx) reconcileJobSuccess(ctx.jobId, data);
    },
    onError: (err, _vars, ctx) => {
      if (ctx) failJob(ctx.jobId, err);
    },
  });
}

/** Request body shape for ``POST /api/sessions/{id}/se``. */
export interface SeRunVars {
  sessionId: SessionId;
  /** The estimator; omitted → the server runs WLS. */
  algorithm?: 'wls' | 'lav';
  /** Convergence tolerance for this run only; omitted → the case's SE.config.tol. */
  tol?: number;
  /** Iteration limit for this run only; omitted → the case's SE.config.max_iter. */
  maxIter?: number;
  /** Seed for this run's measurement noise only; omitted → the cached values are used. */
  noiseSeed?: number;
}

/** The body of one SE run: only the options that were given, under the server's names. */
function seRunBody({ algorithm, tol, maxIter, noiseSeed }: SeRunVars): Record<string, unknown> {
  const body: Record<string, unknown> = engineField(runEngineNow('se'));
  if (algorithm !== undefined) body.algorithm = algorithm;
  if (tol !== undefined) body.tol = tol;
  if (maxIter !== undefined) body.max_iter = maxIter;
  if (noiseSeed !== undefined) body.noise_seed = noiseSeed;
  return body;
}

/**
 * ``POST /api/sessions/{id}/se`` — runs static state estimation
 * against the substrate's cached measurement set.
 *
 * On success: writes through to ``useAnalyzeStore.setSeResult`` so
 * ``SEResidualChart`` can read synchronously; seeds the TanStack
 * Query cache so consumers reading via ``queryKeys.se`` see the same
 * value.
 *
 * Errors:
 *
 * - 409 ``SePrerequisiteError`` — either no converged PF or no cached
 *   measurement set yet. The AnalyzePanel catches both and shows the
 *   appropriate empty-state CTA.
 * - 422 ``SeUnderDeterminedError`` — measurement set has insufficient
 *   redundancy (gain matrix singular).
 * - 422 ``SeNonConvergentError`` — the estimator hit max_iter.
 * - 422 ``SeOptionError`` — an option the route cannot take (an
 *   unknown algorithm, a tol at or under 0, a max_iter under 1, a
 *   negative noise_seed).
 */
export function useSeRun(): UseMutationResult<SeResult, Error, SeRunVars> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (vars: SeRunVars) => {
      return await andesClient.post<SeResult>(
        `/sessions/${encodeURIComponent(vars.sessionId)}/se`,
        // SE iteration cost is comparable to PF; reuse the PF-run timeout.
        { body: seRunBody(vars), timeoutMs: TIMEOUTS.pflowRun },
      );
    },
    // The job keeps the body it was sent, under the server's names, as the
    // server's own record of the job does: the Activity panel's Retry reads
    // the options back from it, so a retried LAV run is a LAV run again.
    onMutate: (vars) => ({ jobId: registerJob('se', seRunBody(vars)) }),
    onSuccess: (data, { sessionId }, ctx) => {
      useAnalyzeStore.getState().setSeResult(data);
      queryClient.setQueryData(queryKeys.se(sessionId), data);
      if (ctx) reconcileJobSuccess(ctx.jobId, data);
    },
    onError: (err, _vars, ctx) => {
      if (ctx) failJob(ctx.jobId, err);
    },
  });
}

/**
 * ``GET /api/sessions/{id}/connectivity`` — runs ANDES's
 * ``ss.connectivity()`` and returns the per-island bus membership.
 *
 * **Manual trigger only.** Per the v2.0 plan's Unit 17 auto-fix, this
 * is post-run only — no auto-refetch on TDS frame, no streaming
 * integration. The user clicks "Recompute connectivity" on the SLD
 * overlay to fire the underlying ``refetch``; in between fires the
 * cached result drives the SLD's grey-out overlay.
 *
 * Gating: ``enabled: false`` so the query never auto-fires; consumers
 * call ``query.refetch()`` from a button click. Gated additionally on
 * ``sessionId !== null`` so an unauthenticated client never even
 * carries a real query key.
 *
 * On success: writes through to ``useConnectivityStore.setResult``
 * (which derives the energised-bus set in one update so BusNode reads
 * stay O(1)). The TanStack Query cache also seeds ``queryKeys.connectivity``
 * for any other consumer that wants the raw payload.
 *
 * Errors:
 *
 * - 409 — no case loaded yet on the session. The SLD overlay catches
 *   this and disables the button before the click; the response is a
 *   defence-in-depth fallback.
 * - 422 — ``SetupFailedError`` from the wrapper; the recovery hint
 *   ("call POST /reload") is in the response body.
 */
export function useConnectivity(): UseQueryResult<ConnectivityResult, Error> {
  const sessionId = useSessionStore((s) => s.sessionId);
  const queryClient = useQueryClient();
  return useQuery({
    queryKey: sessionId ? queryKeys.connectivity(sessionId) : ['connectivity', 'noop'],
    // Manual-trigger only: never auto-fire. The SLD's "Recompute
    // connectivity" button calls ``query.refetch()``.
    enabled: false,
    queryFn: async () => {
      if (!sessionId) {
        throw new Error('useConnectivity refetched without a session');
      }
      const data = await andesClient.get<ConnectivityResult>(
        `/sessions/${encodeURIComponent(sessionId)}/connectivity`,
        { timeoutMs: TIMEOUTS.workspace },
      );
      // Mirror into the Zustand store (the SLD reads from here for
      // O(1) per-bus checks; the query cache stays the source of
      // truth for re-fetches and any downstream consumer).
      useConnectivityStore.getState().setResult(data);
      queryClient.setQueryData(queryKeys.connectivity(sessionId), data);
      return data;
    },
  });
}
