/**
 * Project-narrowed API types.
 *
 * Re-exports the codegen-shaped schemas from `generated.ts` under stable,
 * import-friendly names AND adds hand-authored branded types
 * (`SessionId`, `RunId`, `WorkspacePath`) so a string that has flowed
 * through `parseSessionId` is structurally distinct from "any string".
 *
 * The brands are nominal (a phantom field unique per brand). `parseSessionId`
 * is the only sanctioned construction site; everywhere else, accept the
 * branded type so the compiler enforces the boundary check happened.
 *
 * Per Unit 5 plan + key tech decision: openapi-typescript produces
 * structural types only, so brands belong here, not in `generated.ts`.
 */
import type { components } from './generated';

// ---- re-exports ------------------------------------------------------------

export type ProblemDetails = components['schemas']['ProblemDetails'];

export type SessionDescriptor = components['schemas']['SessionDescriptor'];
export type SessionList = components['schemas']['SessionList'];

export type LoadCaseRequest = components['schemas']['LoadCaseRequest'];
export type TopologyEntry = components['schemas']['TopologyEntry'];
export type TopologySummary = components['schemas']['TopologySummary'];
/** The open case in TENSA's own terms, where a value the case does not give is null. */
export type CaseDocument = components['schemas']['CaseDocument'];
export type CaseEvent = components['schemas']['CaseEvent'];

export type PflowRunRequest = components['schemas']['PflowRunRequest'];
export type PflowResult = components['schemas']['PflowResult'];
export type PflowSettings = components['schemas']['PflowSettings'];
export type PflowSummary = components['schemas']['PflowSummary'];
export type LineFlow = components['schemas']['LineFlow'];

export type WorkspaceFile = components['schemas']['WorkspaceFile'];
export type WorkspaceFileList = components['schemas']['WorkspaceFileList'];
export type UploadedWorkspaceFile = components['schemas']['UploadedWorkspaceFile'];
/** The example cases, from `GET /examples`: each with its source, citations and licence. */
export type ExampleList = components['schemas']['ExampleList'];
export type ExampleListEntry = components['schemas']['ExampleListEntry'];
/** What `POST /examples/{id}/add` answers: the files written and what to know about them. */
export type AddedExample = components['schemas']['AddedExample'];
export type SidecarLayout = components['schemas']['SidecarLayout'];
export type BusCoord = components['schemas']['BusCoord'];
/** Where a generator, load or shunt is drawn, with the bus it hangs off. */
export type LayoutDeviceCoord = components['schemas']['LayoutDeviceCoord'];
/** How one line or transformer is drawn, in a layout's `branches`. */
export type LayoutBranchRoute = components['schemas']['LayoutBranchRoute'];
/** A face of a bus or of a device symbol, as a layout names it. */
export type LayoutSide = NonNullable<LayoutBranchRoute['source_face']>;

export type AddElementRequest = components['schemas']['AddElementRequest'];
export type EditElementRequest = components['schemas']['EditElementRequest'];
export type ElementCreated = components['schemas']['ElementCreated'];
export type BlankSystemResponse = components['schemas']['BlankSystemResponse'];
/**
 * Successful body of ``DELETE /sessions/{id}/elements/{model}/{idx}``: the
 * post-delete topology snapshot, so the client can refresh without an extra
 * GET round-trip, with the elements (``deleted``) and the disturbances
 * (``disturbances``) the delete removed.
 */
export type DeleteElementResponse = components['schemas']['DeleteElementResponse'];
/**
 * 422 body of ``DELETE /sessions/{id}/elements/{model}/{idx}`` when the
 * element cannot go alone: other elements depend on it (``dependents``), or
 * disturbances act on it or on one of those (``disturbances``). Each list is
 * capped at 25 entries; ``total`` and ``disturbances_total`` report the full
 * counts for the truncation footer.
 */
export type DeleteBlockedResponse = components['schemas']['DeleteBlockedResponse'];
/** A disturbance a delete removes, or would remove, with the element it acts on. */
export type DeletedDisturbance = components['schemas']['DeletedDisturbance'];
/** One edit of the case, as the topology's ``undo`` and ``redo`` name it. */
export type EditStep = components['schemas']['EditStep'];
export interface TopologySchema {
  models: Record<string, TopologyParamMeta[]>;
  /** The ANDES group of each model and a line on it. */
  kinds?: Record<string, components['schemas']['TopologyModelMeta']>;
  /** The elements of the network in TENSA's own words, by kind (`components/elements/formFields`). */
  fields?: Record<string, ElementFieldMeta[]>;
  /** The ways of giving the impedance of a line and of a transformer. */
  given_as?: Record<string, components['schemas']['GivenAsMeta'][]>;
}
export type VersionInfo = components['schemas']['VersionInfo'];
/** What one engine of `GET /engines` can do: routines, formats, versions. */
export type EngineCapabilities = components['schemas']['EngineCapabilities'];
/** The engines the server can start a session for, from `GET /engines`. */
export type EngineList = components['schemas']['EngineList'];
type ServedParamMeta = components['schemas']['TopologyParamMeta'];
/** `more` is left out for a parameter that is shown from the start. */
export type TopologyParamMeta = Omit<ServedParamMeta, 'more'> &
  Partial<Pick<ServedParamMeta, 'more'>> & {
    /** Only for a field in TENSA's words: the parameter it is kept in, or `null`. */
    param?: string | null;
    /** The ways of giving an impedance the field belongs to; none for one that is always asked. */
    given_as?: string[];
  };
type ServedFieldMeta = components['schemas']['ElementFieldMeta'];
/** One field of an element of the network, in TENSA's words: the same shape, with a label. */
export type ElementFieldMeta = Omit<ServedFieldMeta, 'more'> &
  Partial<Pick<ServedFieldMeta, 'more'>>;
export type SaveCaseRequest = components['schemas']['SaveCaseRequest'];
export type SaveCaseResponse = components['schemas']['SaveCaseResponse'];
export type GeneratorOutput = components['schemas']['GeneratorOutput'];
export type LoadConsumption = components['schemas']['LoadConsumption'];

/** One thing ANDES said while a command ran, from `GET /sessions/{id}/messages`. */
export type SessionMessage = components['schemas']['SessionMessageSchema'];
export type SessionMessages = components['schemas']['SessionMessages'];
export type MessageLevel = SessionMessage['level'];

export type DaeVariableInfo = components['schemas']['DaeVariableInfo'];
export type DaeVariableList = components['schemas']['DaeVariableList'];
/** A frequency droop on a device, one of a TDS run's `controllers`. */
export type DroopController = components['schemas']['DroopController'];
/** A fast frequency response on a device, one of a TDS run's `controllers`. */
export type FfrController = components['schemas']['FfrController'];
/** `GET /sessions/{id}/tds/controllers`: what a run's controllers can command. */
export type TdsControllerCatalogue = components['schemas']['TdsControllerCatalogue'];
export type TdsControllerTarget = components['schemas']['TdsControllerTarget'];
/** What one controller did, from a batch result or a stream's `done` frame. */
export type TdsBatchResult = components['schemas']['TdsBatchResult'];
export type TdsControllerResult = components['schemas']['TdsControllerResult'];
export type MetricsSeries = components['schemas']['MetricsSeries'];
export type ResponseMetricsRequest = components['schemas']['ResponseMetricsRequest'];
export type ResponseMetricsResponse = components['schemas']['ResponseMetricsResponse'];
export type SeriesMetrics = components['schemas']['SeriesMetrics'];
export type MetricExtremum = components['schemas']['MetricExtremum'];
export type ComtradeChannelSeries = components['schemas']['ComtradeChannelSeries'];
export type ComtradeExportRequest = components['schemas']['ComtradeExportRequest'];
/** ANDES param value types in API request/response payloads. */
export type ParamValue = number | string | boolean;

// ---- TDS run lifecycle (Unit 7 — abort + disturbance commit) -----

/**
 * Request body for ``POST /sessions/{id}/disturbances``. Re-export of the
 * codegen type under a stable alias so Unit 7 call sites don't have to
 * dig into the generated tree.
 */
export type AddDisturbancesRequest = components['schemas']['AddDisturbancesRequest'];
/** Response body for ``POST /sessions/{id}/disturbances``. */
export type AddDisturbancesResponse = components['schemas']['AddDisturbancesResponse'];
/** Response body for ``GET /sessions/{id}/disturbances``: every one the session holds. */
export type ListDisturbancesResponse = components['schemas']['ListDisturbancesResponse'];
/** One ack entry returned by the disturbance commit endpoint. */
export type DisturbanceAck = components['schemas']['DisturbanceAck'];

/** Request body for ``POST /sessions/{id}/tds/init``: the check without the run. */
export type TdsInitRequest = components['schemas']['TdsInitRequest'];
/** Response body for ``POST /sessions/{id}/tds/init``. */
export type TdsInitResult = components['schemas']['TdsInitResult'];
/** One variable of ``TdsInitResult.clamped``: clamped at a limit as it initialised. */
export type TdsInitClamp = components['schemas']['TdsInitClamp'];
/** One equation of ``TdsInitResult.residuals``; ``mismatch`` is ``null`` for NaN. */
export type TdsInitResidual = components['schemas']['TdsInitResidual'];

/**
 * Response body for ``POST /sessions/{id}/abort`` (Unit 1b endpoint).
 *
 * The substrate-side ``AbortResponse`` schema is defined in
 * ``server/src/tensa/api/schemas/tds.py`` but the web ``generated.ts`` was
 * regenerated before Unit 7 landed. Hand-authored here so Unit 7 doesn't
 * block on a codegen sweep; the field shape is identical and a one-to-one
 * alias substitution will work when codegen is re-run.
 */
export interface AbortResponse {
  /**
   * Always ``true`` on a successful response. The actual TDS exit happens
   * cooperatively at the next ``callpert`` tick on the worker — the WS
   * stream emits the terminal ``done`` message with ``final_t < tf`` once
   * the integration loop exits.
   */
  aborted: true;
}

// ---- disturbances ---------------------------------------------------------

/** A three-phase fault at a bus, through an impedance per unit of the system base. */
export interface BusFaultSpec {
  kind: 'bus_fault';
  bus: string;
  t_on: number;
  t_clear: number;
  r_pu: number;
  x_pu: number;
}
/** A line or a transformer opens or closes. */
export interface BranchSwitchSpec {
  kind: 'branch_trip' | 'branch_close';
  target: string;
  t: number;
}
/** A generating unit is lost. */
export interface UnitTripSpec {
  kind: 'gen_trip';
  target: string;
  t: number;
}
/** What a load draws from `t` on, in place of what it drew. */
export interface LoadStepSpec {
  kind: 'load_step';
  target: string;
  t: number;
  p_mw: number;
  q_mvar: number;
}
/** A reference of a generating unit changes. A power is per unit of the system base. */
export interface SetpointSpec {
  kind: 'setpoint';
  target: string;
  t: number;
  signal: 'p_ref' | 'v_ref' | 'q_ref' | 'omega_ref';
  value: number;
  method?: '=' | '+' | '-' | '*' | '/';
}
/** A parameter of an element changes. */
export interface ParameterSpec {
  kind: 'set';
  target: string;
  t: number;
  param: string;
  value: number;
  method?: '=' | '+' | '-' | '*' | '/';
}
/**
 * A disturbance of a study document, with the fields its kind takes: the server's
 * ``Disturbance`` told apart by ``kind``. It names its element by key, in every engine.
 */
export type DisturbanceSpec =
  BusFaultSpec | BranchSwitchSpec | UnitTripSpec | LoadStepSpec | SetpointSpec | ParameterSpec;

/**
 * Response body for ``GET /sessions/{id}/topology/models/{model}/alterable_params``
 * (Unit 1b endpoint).
 *
 * The OpenAPI spec on the substrate side already defines this (see
 * ``server/src/tensa/api/schemas/cases.py:AlterableParamsResponse``), but the
 * web ``generated.ts`` is regenerated out-of-band. Defined here as a
 * hand-authored type so Unit 6 can land before the next codegen sweep
 * without blocking on the regen step. When ``generated.ts`` is regenerated
 * the codegen-shaped type can replace this alias one-to-one
 * (the field shape is identical).
 */
export interface AlterableParamsResponse {
  /** ANDES model class name the params belong to (echoed back from the path). */
  model: string;
  /**
   * Ordered list of parameter names that ``ss.<model>.alter(src=...)`` will
   * accept. Order matches ANDES's internal declaration order. Empty when
   * the model has no alterable params.
   */
  params: string[];
}

// ---- EIG result (Unit 6 — eigenvalue analysis) ---------------------------

/**
 * JSON-friendly complex number ``{real, imag}``. Mirrors the substrate's
 * :class:`tensa.core.eig_result.ComplexNumber` 1:1. Each ANDES
 * eigenvalue (``EIG.mu[i]``) is split this way for transport so the
 * JSON payload doesn't need an out-of-band complex encoding.
 */
export interface ComplexNumber {
  real: number;
  imag: number;
}

/**
 * One per-state participation factor row entry, returned by
 * ``GET /sessions/{id}/eig/modes/{mode_idx}/participation``.
 *
 * ``factor`` is a real-valued participation magnitude by ANDES
 * convention (see ``calc_pfactor`` in ``routines/eig.py``).
 */
export interface ParticipationFactor {
  state_name: string;
  factor: number;
}

/**
 * EIG (eigenvalue analysis) result returned by ``POST /sessions/{id}/eig``.
 *
 * The state matrix itself (``As``) is intentionally omitted — for NPCC
 * 140-bus it would be ~110k entries. UI fetches it on demand via
 * ``GET /eig/state-matrix.mat``.
 *
 * Per Unit 1a spike: ``mode_count`` is the *reduced* state count
 * (post fold/elimination), not ``dae.n``. Stock IEEE 14 → 0; full
 * IEEE 14 + dyr → 62; kundur_full → 52.
 *
 * ``tds_initialized`` is always ``true`` after a successful EIG.run —
 * the UI surfaces an info banner per Unit 6's Approach addendum so
 * users know the dynamic state has been initialised as a side effect.
 */
export interface EigResult {
  /** The engine that ran. */
  engine: string;
  eigenvalues: ComplexNumber[];
  damping_ratios: number[];
  frequencies_hz: number[];
  mode_count: number;
  state_count: number;
  state_names: string[];
  tds_initialized: boolean;
}

/**
 * Wire shape of ``GET /sessions/{id}/eig/modes/{mode_idx}/participation``.
 */
export interface EigParticipationResponse {
  mode_idx: number;
  participation: ParticipationFactor[];
}

/**
 * The eigenvalues at one value of a parameter sweep
 * (``POST /sessions/{id}/eig/sweep``). An eigenvalue ANDES counts as zero is
 * exactly ``{0, 0}`` with a damping ratio of 1, as in ``EigResult``.
 */
export type EigSweepPoint = components['schemas']['EigSweepPointModel'];
/**
 * Wire shape of ``POST /sessions/{id}/eig/sweep``: one point per requested
 * value, in the request's order, every point with ``mode_count`` eigenvalues.
 */
export type EigSweepResponse = components['schemas']['EigSweepResponse'];

// ---- CPF result (Unit 12 — continuation power flow) ----------------------

/**
 * CPF (continuation power flow) result returned by
 * ``POST /sessions/{id}/cpf`` and ``POST /sessions/{id}/cpf/qv``.
 *
 * Mirrors :class:`tensa.core.cpf_result.CpfResult` 1:1.
 *
 * Field semantics (per Unit 1a spike):
 *
 * - ``lambdas`` — per-step continuation parameter values. For PV-curve
 *   runs (``mode === 'pv'``) this is ``CPF.lam`` (lambda); for QV-curve
 *   runs (``mode === 'qv'``) it's ``CPF.qv_q`` (reactive injection).
 *   The chart's X-axis label switches based on ``mode``.
 * - ``voltages_per_bus`` — mapping ``bus_idx -> [V0, V1, ...]``,
 *   index-aligned with ``lambdas``. PV runs include all buses; QV runs
 *   include only the requested bus.
 * - ``bus_idxes`` — ordered list of bus idxes (stringified) matching
 *   the canonical render order. Surfaced separately so the UI doesn't
 *   rely on dict-key iteration order.
 * - ``nose_idx`` — index into ``lambdas`` of the nose (the
 *   voltage-collapse margin): the point after which lambda first goes
 *   down. ``-1`` when truncated. On a full curve the steps after it are
 *   the lower branch.
 * - ``max_lam`` — lambda at the nose; without one, the largest value
 *   reached. Always populated.
 * - ``truncated`` — ``true`` when the run terminated without finding a
 *   nose point. UI surfaces the truncation note from ``done_msg``.
 * - ``done_msg`` — ANDES's terminal status string (e.g.,
 *   ``"Nose point at lambda=3.258046"``,
 *   ``"Reached max steps (5)"``).
 * - ``mode`` — ``"pv"`` for the full sweep, ``"qv"`` for single-bus.
 * - ``generators`` — every in-service PV and slack generator's reactive
 *   output (MVAr) at every step, with its limits.
 * - ``limit_events`` — the generators held at a reactive limit, each with
 *   the first step at which it is; step 0 is "held by the power flow the
 *   run started from". ``at_nose`` marks the one the nose is due to.
 * - ``q_limits_enforced`` — whether generators were switched to PQ at
 *   their limits along the path.
 * - ``stop_at`` — ``"nose"``, or ``"full"`` for a curve that goes on along
 *   the lower branch.
 * - ``complete`` — ``false`` for a run that did not end the way
 *   ``stop_at`` asked (with ``truncated`` false: a lower branch that broke
 *   off).
 * - ``direction`` — what lambda increased on a PV run; ``null`` for QV.
 * - ``parameterization`` — the corrector's step-length equation the run used;
 *   ``null`` when the case's setting was kept.
 * - ``tol`` — the corrector's tolerance the run used; ``null`` when the
 *   case's setting was kept.
 * - ``corrector_max_iter`` — the corrector iterations per step the run used;
 *   ``null`` when the case's setting was kept.
 * - ``step_min`` / ``step_max`` — the continuation step bounds the run used;
 *   ``null`` when the case's setting was kept.
 * - ``stop_at_lambda`` — the target lambda a run asked for; ``null`` when
 *   none was.
 *
 * The fields after ``mode`` are optional here because a result kept from
 * before they existed does not have them; the server always sends them.
 */
export interface CpfResult {
  /** The engine that ran. */
  engine: string;
  lambdas: number[];
  voltages_per_bus: Record<string, number[]>;
  bus_idxes: string[];
  nose_idx: number;
  max_lam: number;
  truncated: boolean;
  done_msg: string;
  mode: 'pv' | 'qv';
  generators?: CpfGeneratorTrace[];
  limit_events?: CpfLimitEvent[];
  q_limits_enforced?: boolean;
  stop_at?: 'nose' | 'full';
  complete?: boolean;
  direction?: CpfDirection | null;
  /** The corrector's step-length equation the run used; `null` when the case's setting was kept. */
  parameterization?: ('natural' | 'arclength' | 'pseudo_arclength') | null;
  /** The corrector's tolerance the run used; `null` when the case's setting was kept. */
  tol?: number | null;
  /** The corrector iterations per step the run used; `null` when the case's setting was kept. */
  corrector_max_iter?: number | null;
  /** The smallest continuation step the run used; `null` when the case's setting was kept. */
  step_min?: number | null;
  /** The largest continuation step the run used; `null` when the case's setting was kept. */
  step_max?: number | null;
  /** The target lambda a run asked for; `null` when none was. */
  stop_at_lambda?: number | null;
}

/** One PV or slack generator's reactive output along a CPF path. */
export type CpfGeneratorTrace = components['schemas']['CpfGeneratorTraceSchema'];
/** The first step at which a generator is held at a reactive limit. */
export type CpfLimitEvent = components['schemas']['CpfLimitEventSchema'];
/** Request body of ``POST /sessions/{id}/cpf``. */
export type CpfRunRequest = components['schemas']['CpfRunRequest'];
/** Request body of ``POST /sessions/{id}/cpf/qv``. */
export type CpfQvRunRequest = components['schemas']['CpfQvRunRequest'];
/** What lambda increases on a PV run. */
export type CpfDirection = NonNullable<CpfRunRequest['direction']>;

// ---- SE result (Unit 13 — state estimation) ------------------------------

/**
 * SE (state estimation) result returned by ``POST /sessions/{id}/se``.
 *
 * Mirrors :class:`tensa.core.se_result.SeResult` 1:1.
 *
 * Field semantics (per Unit 1a spike + ANDES SE.run output):
 *
 * - ``converged`` — ``true`` when ANDES's ``SE.run`` returned True.
 *   ``false`` cases surface as 422 errors rather than ``converged=false``
 *   payloads, so the UI always sees a converged result on a 200.
 * - ``iterations`` — WLS Gauss-Newton iterations to convergence.
 * - ``mismatch`` — final WLS objective ``J = sum(w * r^2)``. Smaller
 *   is better; UI surfaces it as the headline "mismatch" stat.
 * - ``residuals`` — per-measurement residuals ``z - h(x_est)``. The UI
 *   bins these into a histogram.
 * - ``measurement_count`` — ``len(residuals)``. Includes the angle-
 *   reference pseudo-measurement that ``SE.init`` injects per island.
 * - ``flagged_indices`` — indices into ``residuals`` whose normalised
 *   residual ``|r_i| / sigma_i`` exceeds 3-sigma. UI highlights the
 *   corresponding histogram bars in red.
 * - ``algorithm`` — the estimator that ran (``wls`` or ``lav``).
 * - ``settings`` — the effective run settings (tol, max_iter, noise_seed).
 * - ``chi_squared`` — the chi-squared bad-data test; ``null`` for LAV or
 *   a measurement set without redundancy.
 *
 * The fields after ``flagged_indices`` are optional here because a result
 * kept from before they existed does not have them; the server always
 * sends them.
 */
export interface SeResult {
  /** The engine that ran. */
  engine: string;
  converged: boolean;
  iterations: number;
  mismatch: number;
  residuals: number[];
  measurement_count: number;
  flagged_indices: number[];
  /** The estimator that produced this result. */
  algorithm?: 'wls' | 'lav' | null;
  /** The effective settings the run used. */
  settings?: SeRunSettings | null;
  /** The chi-squared bad-data test; ``null`` when it cannot run. */
  chi_squared?: SeChiSquaredTest | null;
}

/** The effective settings one SE run used, echoed by the server. */
export interface SeRunSettings {
  tol: number;
  max_iter: number;
  noise_seed?: number | null;
}

/** The chi-squared bad-data test of one WLS SE run. */
export interface SeChiSquaredTest {
  passed: boolean;
  J: number;
  threshold: number;
  dof: number;
  confidence: number;
}

/**
 * Wire shape of ``POST /sessions/{id}/se/measurements/generate``.
 *
 * ``count`` is the number of scalar measurements before SE.init's
 * angle-reference injection; the eventual ``SeResult.measurement_count``
 * will be larger by 1 per island.
 */
export interface SeMeasurementsGeneratedResponse {
  count: number;
}

// ---- PMU placement (Unit 14) ----------------------------------------------

/**
 * Request body for ``POST /sessions/{id}/pmu``. ``Ta`` / ``Tv``
 * default to 0.05 s when omitted (the substrate's recommended sweet
 * spot).
 */
export type AddPmuRequest = components['schemas']['AddPmuRequest'];

/**
 * Wire shape of ``GET /sessions/{id}/pmu`` — the PMU bucket of the
 * session's topology surfaced as a dedicated endpoint so the placement
 * dialog doesn't pull the entire snapshot.
 */
export type ListPmusResponse = components['schemas']['ListPmusResponse'];

// ---- TimeSeries profiles (Unit 15) ----------------------------------------

/**
 * Request body for ``POST /sessions/{id}/profiles``. Mirrors ANDES's
 * ``TimeSeries`` parameter surface (``andes/models/timeseries.py:38-72``):
 * ``profile_path`` is the absolute xlsx path returned from the upload
 * endpoint; ``mode=1`` is the only supported mode (mode=2 raises
 * NotImplementedError in ANDES per the Unit 1a spike).
 */
export type AddProfileRequest = components['schemas']['AddProfileRequest'];

/**
 * Response shape of ``POST /sessions/{id}/profiles/upload``. Echoes back
 * the absolute on-disk path (passed verbatim to ``POST /profiles``)
 * plus the byte count for end-to-end confirmation.
 */
export type UploadProfileResponse = components['schemas']['UploadProfileResponse'];

/**
 * Wire shape of ``GET /sessions/{id}/profiles`` — list of currently-
 * staged TimeSeries devices.
 */
export type ListProfilesResponse = components['schemas']['ListProfilesResponse'];

// ---- Connectivity (Unit 17 — island detection) ----------------------------

/**
 * Connectivity / island-detection result returned by
 * ``GET /sessions/{id}/connectivity``.
 *
 * Mirrors :class:`tensa.core.connectivity_result.ConnectivityResult`
 * 1:1.
 *
 * Field semantics (per Unit 17 — see ``andes/core/connman.py`` for ANDES
 * source):
 *
 * - ``island_count`` — total number of islands, including singleton
 *   "islands" of one degree-zero bus. Equals ``len(Bus.islands)``. A
 *   fully-interconnected case yields 1; tripping a critical line
 *   yields >= 2.
 * - ``islands`` — list of lists of bus *idx* values (case-file
 *   identifiers, stringified). Each inner list is one island's bus
 *   membership. Singletons-first order: any degree-zero buses appear
 *   as singleton islands before the larger connected components.
 * - ``islanded_bus_idxes`` — convenience: just the degree-zero (lone)
 *   buses. Each appears as its own singleton in ``islands`` too.
 */
export interface ConnectivityResult {
  island_count: number;
  islands: string[][];
  islanded_bus_idxes: string[];
}

// ---- branded types ---------------------------------------------------------

/**
 * A session id returned by `POST /sessions`. Use `parseSessionId` to mint
 * one from a raw server response; everywhere else, accept `SessionId`
 * directly so the compiler proves the parse happened.
 */
export type SessionId = string & { readonly __brand: 'SessionId' };

/** A PF run id returned by `POST /sessions/{id}/pflow`. */
export type RunId = string & { readonly __brand: 'RunId' };

/**
 * A workspace-relative path the user has selected. Path-canonicalization
 * lives on the server; this brand only enforces "non-empty + no `..`
 * segment" as a fast client-side guard before the request is even sent.
 */
export type WorkspacePath = string & { readonly __brand: 'WorkspacePath' };

// ---- parse wrappers --------------------------------------------------------

export function parseSessionId(s: string): SessionId {
  if (!s) throw new TypeError('empty session id');
  return s as SessionId;
}

export function parseRunId(s: string): RunId {
  if (!s) throw new TypeError('empty run id');
  return s as RunId;
}

export function parseWorkspacePath(s: string): WorkspacePath {
  if (!s) throw new TypeError('empty workspace path');
  // Defense in depth: the server canonicalizes too, but a fast client-side
  // reject of obvious traversal saves a round-trip and surfaces UI errors
  // sooner. We do NOT attempt full canonicalization here.
  if (s.split(/[/\\]/).some((seg) => seg === '..')) {
    throw new TypeError(`workspace path contains '..' segment: ${s}`);
  }
  return s as WorkspacePath;
}
