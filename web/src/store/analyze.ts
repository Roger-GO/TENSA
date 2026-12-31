/**
 * Analyze panel slice (Unit 6 — Analyze panel + EIG sub-mode;
 * Unit 12 — CPF sub-mode; Unit 13 — SE sub-mode).
 *
 * Tracks:
 *
 * - ``subMode`` — which routine the Analyze panel is showing
 *   (``pflow`` / ``tds`` / ``eig`` / ``cpf`` / ``se``). Per KTD-6 the
 *   picker replaces the v0.1 ``RunMode = 'pf' | 'tds'`` toggle inside
 *   the new Analyze panel. CPF arrived in Unit 12; SE in Unit 13.
 * - ``eigResult`` — most recent EIG result for the active session.
 *   Mirrored from the TanStack Query cache so EIGScatter /
 *   EIGParticipationTable / EIGDampingChart can read synchronously.
 *   Cleared on case change (cross-slice cascade in ``store/index.ts``)
 *   and on successful ``Wrapper.reload_case``.
 * - ``selectedModeId`` — which eigenvalue point the user clicked.
 *   Drives EIGParticipationTable's per-mode fetch + the bar
 *   highlight. ``null`` means "no selection / show empty state".
 * - ``filter`` — display-only filter applied by EIGScatter. Per
 *   KTD-7: damping ratio < 5% AND |Re| < 5 by default; the user can
 *   widen via the filter UI (knobs land in a follow-up unit; the
 *   store carries the values today so the scatter applies them on
 *   first render).
 * - ``cpfResult`` — most recent CPF result (PV-curve or QV-curve) for
 *   the active session. Cleared on case change and when PFlow is
 *   cleared (mirrors the EIG result lifecycle).
 * - ``seResult`` — most recent SE (state-estimation) result.
 *   Cleared on case change and when PFlow is cleared.
 * - ``seMeasurementsCount`` — measurement count returned by the
 *   ``/se/measurements/generate`` endpoint. ``null`` until the user
 *   clicks "Generate Measurements"; once populated, the "Run state estimation"
 *   button is enabled. Cleared with ``seResult``.
 * - ``seForm`` — the options shared by the SE setup and its results.
 * - ``seRunStatus`` and ``seLastRunOptions`` — which run the bad-data
 *   test belongs to, and whether that run is still under way or failed.
 *
 * Lifecycle: not persisted across tabs. EIG / CPF / SE results are
 * cleared on case change OR (for EIG) when ``selectedModeId`` would
 * point past ``mode_count``.
 */
import { create } from 'zustand';
import type { CpfResult, EigResult, EigSweepResponse, SeResult } from '@/api/types';
import { useStaleResultsStore } from '@/store/staleResults';

/** Sub-mode picker values for the Analyze panel. */
export type AnalyzeSubMode = 'pflow' | 'tds' | 'eig' | 'cpf' | 'se';

export const ANALYZE_SUB_MODES: readonly AnalyzeSubMode[] = [
  'pflow',
  'tds',
  'eig',
  'cpf',
  'se',
] as const;

/**
 * CPF sub-mode (v3.1 Unit 13). The CPF panel exposes two distinct
 * continuation flows under one Analyze sub-tab:
 *
 * - ``nose`` — the full PV-curve / nose-curve sweep (``POST /cpf``),
 *   driven by ``CpfConfigPanel`` (direction load|gen + step + max_iter).
 * - ``qv`` — a single-bus QV-curve continuation (``POST /cpf/qv``),
 *   driven by ``CpfQvCurvePanel`` (bus picker + Run).
 *
 * Default ``nose`` so the CPF sub-tab opens on the familiar full-sweep
 * surface. Not persisted across tabs.
 */
export type CpfSubMode = 'nose' | 'qv';

export const CPF_SUB_MODES: readonly CpfSubMode[] = ['nose', 'qv'] as const;

/**
 * EIG scatter filter (KTD-7). Defaults match the plan: hide
 * well-damped fast modes so the under-damped / oscillatory modes
 * dominate the visible scatter on large cases (kundur, NPCC).
 */
export interface EigFilter {
  /** Maximum damping ratio (modes with damping > this are hidden). */
  dampingMax: number;
  /** Maximum |Re(eig)| (modes whose real part is more negative are hidden). */
  realAbsMax: number;
}

export const DEFAULT_EIG_FILTER: EigFilter = {
  dampingMax: 0.05,
  realAbsMax: 5,
};

export type SeAlgorithm = 'wls' | 'lav';

/** The text and choices of the SE form, shared by its setup and results. */
export interface SeFormState {
  noiseSeedText: string;
  algorithm: SeAlgorithm;
  tolText: string;
  maxIterText: string;
  runNoiseSeedText: string;
}

export const DEFAULT_SE_FORM: SeFormState = {
  noiseSeedText: '',
  algorithm: 'wls',
  tolText: '',
  maxIterText: '',
  runNoiseSeedText: '',
};

/** The options of the SE run that made the current result. */
export interface SeRunOptionsSnapshot {
  algorithm?: SeAlgorithm;
  tol?: number;
  maxIter?: number;
  noiseSeed?: number;
}

export type SeRunStatus = 'idle' | 'pending' | 'success' | 'error';

export interface AnalyzeState {
  subMode: AnalyzeSubMode;
  setSubMode: (next: AnalyzeSubMode) => void;

  eigResult: EigResult | null;
  setEigResult: (result: EigResult | null) => void;
  /** The last modes each engine found, all of the same case. */
  eigByEngine: Readonly<Record<string, EigResult>>;
  /** Keep the modes of an engine beside the ones that are shown. */
  keepEig: (result: EigResult) => void;
  /** Show the modes an engine found before. */
  showEig: (engine: string) => void;
  clearEigResult: () => void;

  /**
   * Most recent EIG parameter-sweep (root locus) result. ``null`` means "no
   * sweep yet on this session". Set by ``useEigSweepRun`` mutation
   * ``onSuccess``; cleared on case change and when the power flow is cleared
   * (the cascade in ``store/index.ts``), as the EIG result is. The sweep has
   * no linked selection, so clearing touches nothing else.
   */
  eigSweepResult: EigSweepResponse | null;
  setEigSweepResult: (result: EigSweepResponse | null) => void;
  clearEigSweepResult: () => void;

  selectedModeId: number | null;
  setSelectedModeId: (id: number | null) => void;

  filter: EigFilter;
  setFilter: (next: Partial<EigFilter>) => void;
  resetFilter: () => void;

  /**
   * Most recent CPF result (Unit 12). ``null`` means "no run yet on
   * this session"; consumers branch on null and render the empty
   * state. Set by ``useCpfRun`` / ``useCpfQvRun`` mutation
   * ``onSuccess``; cleared on case change via the cross-slice cascade.
   */
  cpfResult: CpfResult | null;
  setCpfResult: (result: CpfResult | null) => void;
  clearCpfResult: () => void;

  /**
   * Which CPF flow the CPF sub-tab is showing (Unit 13). ``nose`` is
   * the full PV-curve sweep; ``qv`` is the single-bus QV-curve.
   * Defaults to ``nose``.
   */
  activeCpfSubMode: CpfSubMode;
  setActiveCpfSubMode: (next: CpfSubMode) => void;

  /**
   * Most recent SE result (Unit 13). ``null`` means "no SE run yet on
   * this session"; consumers branch on null and render the empty
   * state. Set by ``useSeRun`` mutation ``onSuccess``; cleared on
   * case change via the cross-slice cascade.
   */
  seResult: SeResult | null;
  setSeResult: (result: SeResult | null) => void;
  clearSeResult: () => void;

  /**
   * Measurement count from the most recent
   * ``/se/measurements/generate`` call (Unit 13). ``null`` until the
   * user clicks "Generate Measurements"; once populated, the "Run state estimation"
   * button is enabled. Cleared alongside ``seResult``.
   */
  seMeasurementsCount: number | null;
  setSeMeasurementsCount: (count: number | null) => void;
  /** What took the last set of measurements away, until there is another. */
  seMeasurementsDropped: 'change' | 'run' | null;
  /** The session holds no measurements any more: the case changed, or the disturbances of a run did. */
  dropSeMeasurements: (by: 'change' | 'run') => void;

  seForm: SeFormState;
  setSeForm: (next: Partial<SeFormState>) => void;
  resetSeForm: () => void;

  seRunStatus: SeRunStatus;
  seLastRunOptions: SeRunOptionsSnapshot | null;
  startSeRun: (options: SeRunOptionsSnapshot) => void;
  finishSeRun: (status: 'success' | 'error') => void;
}

/** `byEngine` with a new result: of the case as it stands, so none of another case stays. */
function withEig(byEngine: AnalyzeState['eigByEngine'], result: EigResult) {
  const kept = useStaleResultsStore.getState().stale.has('eig') ? {} : byEngine;
  return { ...kept, [result.engine]: result };
}

export const useAnalyzeStore = create<AnalyzeState>((set) => ({
  subMode: 'pflow',
  setSubMode: (next) => set({ subMode: next }),

  eigResult: null,
  setEigResult: (result) =>
    set((s) => {
      // If the new result has fewer modes than the current selection,
      // clear the selection so consumers don't dereference past the
      // end of the array. Null result also clears selection.
      let nextSelected = s.selectedModeId;
      if (result === null) {
        nextSelected = null;
      } else if (nextSelected !== null && nextSelected >= result.mode_count) {
        nextSelected = null;
      }
      return {
        eigResult: result,
        eigByEngine: result === null ? {} : withEig(s.eigByEngine, result),
        selectedModeId: nextSelected,
      };
    }),
  eigByEngine: {},
  keepEig: (result) => set((s) => ({ eigByEngine: withEig(s.eigByEngine, result) })),
  // A mode of one engine is not the mode of that number in another.
  showEig: (engine) =>
    set((s) => {
      const result = s.eigByEngine[engine];
      return result === undefined ? s : { eigResult: result, selectedModeId: null };
    }),
  clearEigResult: () => set({ eigResult: null, eigByEngine: {}, selectedModeId: null }),

  eigSweepResult: null,
  setEigSweepResult: (result) => set({ eigSweepResult: result }),
  clearEigSweepResult: () => set({ eigSweepResult: null }),

  selectedModeId: null,
  setSelectedModeId: (id) => set({ selectedModeId: id }),

  filter: { ...DEFAULT_EIG_FILTER },
  setFilter: (next) => set((s) => ({ filter: { ...s.filter, ...next } })),
  resetFilter: () => set({ filter: { ...DEFAULT_EIG_FILTER } }),

  cpfResult: null,
  setCpfResult: (result) => set({ cpfResult: result }),
  clearCpfResult: () => set({ cpfResult: null }),

  activeCpfSubMode: 'nose',
  setActiveCpfSubMode: (next) => set({ activeCpfSubMode: next }),

  seResult: null,
  setSeResult: (result) =>
    set((s) => ({
      seResult: result,
      // A result is the answer of a successful run. Keep the run marker in
      // step with it, including when a result is restored on its own.
      seRunStatus: result === null ? s.seRunStatus : 'success',
    })),
  clearSeResult: () =>
    set({
      seResult: null,
      seMeasurementsCount: null,
      seMeasurementsDropped: null,
      seRunStatus: 'idle',
      seLastRunOptions: null,
    }),

  seMeasurementsCount: null,
  setSeMeasurementsCount: (count) =>
    set({ seMeasurementsCount: count, seMeasurementsDropped: null }),
  seMeasurementsDropped: null,
  dropSeMeasurements: (by) =>
    set((s) => ({
      seMeasurementsCount: null,
      seMeasurementsDropped: s.seMeasurementsCount === null ? s.seMeasurementsDropped : by,
    })),

  seForm: { ...DEFAULT_SE_FORM },
  setSeForm: (next) => set((s) => ({ seForm: { ...s.seForm, ...next } })),
  // A freshly mounted setup has no run of its own yet. Drop any options left
  // by an earlier setup so they cannot hide a restored result's bad-data test.
  resetSeForm: () => set({ seForm: { ...DEFAULT_SE_FORM }, seLastRunOptions: null }),

  seRunStatus: 'idle',
  seLastRunOptions: null,
  startSeRun: (options) => set({ seRunStatus: 'pending', seLastRunOptions: options }),
  finishSeRun: (status) => set({ seRunStatus: status }),
}));

/**
 * Pure helper: return the indices of eigenvalues that pass the filter.
 * Exported so the scatter component and tests share one source of
 * truth for the filter logic.
 *
 * Filter contract (per KTD-7):
 * - Hide modes with damping > ``filter.dampingMax``.
 * - Hide modes with ``|Re(z)|`` > ``filter.realAbsMax``.
 *
 * "Hide" means "exclude from the result"; the visible-set is the
 * intersection of both conditions.
 */
export function applyEigFilter(result: EigResult, filter: EigFilter): number[] {
  const visible: number[] = [];
  for (let i = 0; i < result.eigenvalues.length; i++) {
    const z = result.eigenvalues[i];
    if (z === undefined) continue;
    const damp = result.damping_ratios[i] ?? 0;
    if (damp > filter.dampingMax) continue;
    if (Math.abs(z.real) > filter.realAbsMax) continue;
    visible.push(i);
  }
  return visible;
}
