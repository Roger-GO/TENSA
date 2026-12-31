/**
 * Tests for ``useRunReadiness`` (Unit 4 of the v2.0 polish plan).
 *
 * The hook's contract is the reasons map documented at the top of
 * ``src/lib/useRunReadiness.ts``. Each test seeds a single combination
 * of stores and asserts the matching reason.
 *
 * We use ``renderHook`` from React Testing Library to drive the hook
 * inside a real React tree (Zustand selectors are subscription-based
 * and need a reactive context). Stores are reset between tests so the
 * cascade in ``store/index.ts`` doesn't leak state. The hook reads the
 * engines list from the session store (mirrored there by
 * ``useEnginesSync``), so the engine-gate tests seed it with ``setEngines``.
 */
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { act, renderHook } from '@testing-library/react';
import type { TopologySummary } from '@/api/types';

// Unit 24's dynamic-content gate reads `case.topology` (the store mirror of
// the topology query). Seed it via the store; null = still loading.
const TOPOLOGY_WITH_CONTROLLER: TopologySummary = {
  state: 'pre-setup',
  buses: [],
  lines: [],
  transformers: [],
  generators: [{ idx: 'GENROU_1', name: 'g', kind: 'GENROU', params: {} }],
  loads: [],
  controllers: [{ idx: 'TGOV1_1', name: 't', kind: 'TGOV1', params: { syn: 'GENROU_1' } }],
};
// Truly static: only a Slack static generator, no dynamic machine, no
// controller — TDS/EIG must be gated here.
const TOPOLOGY_STATIC_ONLY: TopologySummary = {
  ...TOPOLOGY_WITH_CONTROLLER,
  generators: [{ idx: '1', name: 'slack', kind: 'Slack', params: {} }],
  controllers: [],
};
// Dynamic via a GENCLS machine alone (no controller) — TDS/EIG should run.
const TOPOLOGY_GENCLS_ONLY: TopologySummary = {
  ...TOPOLOGY_WITH_CONTROLLER,
  generators: [
    { idx: '1', name: 'slack', kind: 'Slack', params: {} },
    { idx: '1', name: 'g1', kind: 'GENCLS', params: {} },
  ],
  controllers: [],
};

import { runReadinessNow, useRunReadiness, type RunRoutine } from '@/lib/useRunReadiness';
import { useAnalyzeStore, DEFAULT_EIG_FILTER } from '@/store/analyze';
import { useCaseStore } from '@/store/case';
import { usePflowStore } from '@/store/pflow';
import { useSessionStore } from '@/store/session';
import { useSweepStore } from '@/store/sweep';
import { useRunsStore } from '@/store/runs';
import { parseSessionId, parseWorkspacePath } from '@/api/types';
import type { EigResult, PflowResult } from '@/api/types';
import { useAnalysesStore } from '@/store/analyses';
import { CHOICE_FIRST } from '@/lib/leaveOutUnsupported';
import { analysis, engineOf } from '../helpers/analyses';
import { need } from '../helpers/analysisNeeds';
import { engineEntry, engineList, forgetEngines } from '../helpers/engines';

const ALL_ROUTINES: RunRoutine[] = ['pflow', 'tds', 'eig', 'cpf', 'se', 'sweep'];

const ANDES_ONLY = engineList(
  engineEntry('andes', { routines: ['pflow', 'tds', 'eig', 'cpf', 'se'] }),
);
const SIENNA_PFLOW_ONLY = engineList(engineEntry('sienna', { routines: ['pflow'] }));

/**
 * Mount `useRunReadiness`. The hook is a pure store reader, so no provider
 * is needed; the engines list, where a test wants one, is seeded in the
 * session store with ``setEngines``.
 */
function renderReadiness(routine: RunRoutine) {
  return renderHook(() => useRunReadiness(routine));
}

function resetStores(): void {
  useSessionStore.setState({
    sessionId: null,
    engines: null,
    recoveryInProgress: false,
    recoveryFailed: false,
    recoveryAttempts: [],
  });
  useCaseStore.setState({
    selection: null,
    loadingPath: null,
    topology: null,
    layoutSidecar: null,
    selectedElement: null,
    addPanelOpen: false,
    addPanelKind: null,
    addPanelDirty: false,
    dragOverrides: {},
    pendingDependents: [],
  });
  usePflowStore.setState({ lastRun: null, isRunning: false, error: null });
  useAnalyzeStore.setState({
    subMode: 'pflow',
    eigResult: null,
    selectedModeId: null,
    filter: { ...DEFAULT_EIG_FILTER },
    cpfResult: null,
    seResult: null,
    seMeasurementsCount: null,
  });
  useSweepStore.setState({ sweeps: {}, activeSweepId: null });
  useRunsStore.getState().clearRuns();
}

/** Seed a happy-path "case loaded + session live" baseline. */
function seedReadyBaseline(): void {
  useSessionStore.setState({
    sessionId: parseSessionId('sess-1'),
    recoveryInProgress: false,
    recoveryFailed: false,
    recoveryAttempts: [],
  });
  useCaseStore.setState({
    selection: {
      primaryPath: parseWorkspacePath('ieee14.raw'),
      addfiles: [],
    },
    topology: null,
    layoutSidecar: null,
    selectedElement: null,
    addPanelOpen: false,
    addPanelKind: null,
    addPanelDirty: false,
    dragOverrides: {},
    pendingDependents: [],
  });
}

const FAKE_PFLOW_OK: PflowResult = {
  engine: 'andes',
  run_id: 'pf-1',
  converged: true,
  iterations: 4,
  mismatch: 1e-7,
  bus_voltages: {},
  bus_angles: {},
  line_flows: {},
  generator_outputs: {},
  load_consumption: {},
};

const FAKE_PFLOW_BAD: PflowResult = {
  ...FAKE_PFLOW_OK,
  converged: false,
};

const EIG_AFTER_RUN: EigResult = {
  engine: 'andes',
  eigenvalues: [{ real: -0.1, imag: 1.0 }],
  damping_ratios: [0.1],
  frequencies_hz: [0.159],
  mode_count: 1,
  state_count: 1,
  state_names: ['delta_1'],
  tds_initialized: true,
};

beforeEach(() => {
  resetStores();
});

afterEach(() => {
  resetStores();
});

describe('useRunReadiness — no case loaded', () => {
  it.each(ALL_ROUTINES)('%s: returns disabledReason "No case loaded."', (routine) => {
    const { result } = renderReadiness(routine);
    expect(result.current.ready).toBe(false);
    expect(result.current.disabledReason).toBe('No case loaded.');
  });
});

describe('useRunReadiness — a case is loading', () => {
  it.each(ALL_ROUTINES)(
    '%s: names the file being loaded instead of "No case loaded."',
    (routine) => {
      useCaseStore.setState({ loadingPath: parseWorkspacePath('wscc9.xlsx') });
      const { result } = renderReadiness(routine);
      expect(result.current.ready).toBe(false);
      expect(result.current.disabledReason).toBe('Loading wscc9.xlsx…');
    },
  );

  it('holds the runs back while a second case loads over an open one', () => {
    seedReadyBaseline();
    useCaseStore.setState({ loadingPath: parseWorkspacePath('kundur_full.xlsx') });
    const { result } = renderReadiness('pflow');
    expect(result.current.ready).toBe(false);
    expect(result.current.disabledReason).toBe('Loading kundur_full.xlsx…');
  });
});

describe('useRunReadiness — dynamic via a synchronous machine (no controllers)', () => {
  it.each(['tds', 'eig'] as RunRoutine[])(
    '%s: READY on a GENCLS-only topology (the machine provides the dynamic states)',
    (routine) => {
      seedReadyBaseline();
      usePflowStore.setState({ lastRun: FAKE_PFLOW_OK, isRunning: false, error: null });
      useCaseStore.setState({ topology: TOPOLOGY_GENCLS_ONLY });
      const { result } = renderReadiness(routine);
      expect(result.current.ready).toBe(true);
      expect(result.current.disabledReason).toBeNull();
    },
  );

  it.each(['tds', 'eig'] as RunRoutine[])(
    '%s: still BLOCKED on a truly static topology (Slack only, no dynamic machine)',
    (routine) => {
      seedReadyBaseline();
      useCaseStore.setState({ topology: TOPOLOGY_STATIC_ONLY });
      const { result } = renderReadiness(routine);
      expect(result.current.ready).toBe(false);
      expect(result.current.disabledReason).toMatch(/requires dynamic-model data/i);
    },
  );
});

describe('useRunReadiness — a time-domain run', () => {
  beforeEach(() => {
    seedReadyBaseline();
    useAnalyzeStore.setState({ seMeasurementsCount: 5 });
    useCaseStore.setState({ topology: TOPOLOGY_WITH_CONTROLLER });
    useRunsStore.getState().startRun({ runId: 'run-tds-1', tf: 5, columnNames: ['Bus_1_v'] });
  });
  afterEach(() => useRunsStore.getState().clearRuns());

  it.each(ALL_ROUTINES.filter((r) => r !== 'tds'))('%s waits while it is under way', (routine) => {
    const { result } = renderReadiness(routine);
    expect(result.current).toEqual({
      ready: false,
      disabledReason: 'Wait for the time-domain run to finish, or stop it.',
    });
  });

  it('leaves the TDS button alone, which is the way to stop it', () => {
    expect(renderReadiness('tds').result.current.ready).toBe(true);
  });

  it.each(ALL_ROUTINES)('%s is ready once it has ended', (routine) => {
    useRunsStore.getState().markRunDone('run-tds-1', 5, true);
    expect(useRunsStore.getState().activeRunId).toBe('run-tds-1');
    expect(renderReadiness(routine).result.current).toEqual({ ready: true, disabledReason: null });
  });
});

describe('useRunReadiness — dynamic-content gate (R18, Unit 24)', () => {
  it.each(['tds', 'eig'] as RunRoutine[])(
    '%s: blocked on a static-only case with the dynamic-content reason',
    (routine) => {
      seedReadyBaseline();
      useSessionStore.setState({
        sessionId: parseSessionId('sess-1'),
        recoveryInProgress: false,
        recoveryFailed: false,
        recoveryAttempts: [],
      });
      usePflowStore.setState({ lastRun: FAKE_PFLOW_OK, isRunning: false, error: null });
      useCaseStore.setState({ topology: TOPOLOGY_STATIC_ONLY });
      const { result } = renderReadiness(routine);
      expect(result.current.ready).toBe(false);
      expect(result.current.disabledReason).toMatch(/requires dynamic-model data/i);
    },
  );

  it.each(['cpf', 'se'] as RunRoutine[])(
    '%s: NOT gated by dynamic content (static analysis)',
    (routine) => {
      seedReadyBaseline();
      useSessionStore.setState({
        sessionId: parseSessionId('sess-1'),
        recoveryInProgress: false,
        recoveryFailed: false,
        recoveryAttempts: [],
      });
      usePflowStore.setState({ lastRun: FAKE_PFLOW_OK, isRunning: false, error: null });
      useAnalyzeStore.setState({ seMeasurementsCount: 5 });
      useCaseStore.setState({ topology: TOPOLOGY_STATIC_ONLY });
      const { result } = renderReadiness(routine);
      // With PF converged + (for SE) measurements, a static-only case is ready
      // — the dynamic-content reason must never appear for these routines.
      expect(result.current.disabledReason ?? '').not.toMatch(/requires dynamic-model data/i);
    },
  );

  it('tds: ready on a dynamic case (controllers present)', () => {
    seedReadyBaseline();
    useSessionStore.setState({
      sessionId: parseSessionId('sess-1'),
      recoveryInProgress: false,
      recoveryFailed: false,
      recoveryAttempts: [],
    });
    useCaseStore.setState({ topology: TOPOLOGY_WITH_CONTROLLER });
    const { result } = renderReadiness('tds');
    expect(result.current.ready).toBe(true);
  });

  it('tds: not flicker-disabled while the topology is still loading (null)', () => {
    seedReadyBaseline();
    useSessionStore.setState({
      sessionId: parseSessionId('sess-1'),
      recoveryInProgress: false,
      recoveryFailed: false,
      recoveryAttempts: [],
    });
    useCaseStore.setState({ topology: null });
    const { result } = renderReadiness('tds');
    expect(result.current.disabledReason ?? '').not.toMatch(/requires dynamic-model data/i);
  });
});

describe('useRunReadiness — no session', () => {
  it('all routines return "Connecting to the server…" when sessionId is null but case is loaded', () => {
    useCaseStore.setState({
      selection: { primaryPath: parseWorkspacePath('ieee14.raw'), addfiles: [] },
      topology: null,
      layoutSidecar: null,
      selectedElement: null,
      addPanelOpen: false,
      addPanelKind: null,
      addPanelDirty: false,
      dragOverrides: {},
      pendingDependents: [],
    });
    for (const routine of ALL_ROUTINES) {
      const { result } = renderReadiness(routine);
      expect(result.current.ready).toBe(false);
      expect(result.current.disabledReason).toBe('Connecting to the server…');
    }
  });
});

describe('useRunReadiness — no auth gate', () => {
  it('runs are not gated on any sign-in state (auth removed)', () => {
    useSessionStore.setState({
      sessionId: parseSessionId('sess-1'),
      recoveryInProgress: false,
      recoveryFailed: false,
      recoveryAttempts: [],
    });
    useCaseStore.setState({
      selection: { primaryPath: parseWorkspacePath('ieee14.raw'), addfiles: [] },
      topology: null,
      layoutSidecar: null,
      selectedElement: null,
      addPanelOpen: false,
      addPanelKind: null,
      addPanelDirty: false,
      dragOverrides: {},
      pendingDependents: [],
    });
    // pflow has no further prerequisites, so it is ready with no token
    // machinery anywhere in sight.
    const { result } = renderReadiness('pflow');
    expect(result.current.ready).toBe(true);
    expect(result.current.disabledReason).toBeNull();
  });
});

describe('useRunReadiness — happy path (PF converged)', () => {
  beforeEach(() => {
    seedReadyBaseline();
    usePflowStore.setState({ lastRun: FAKE_PFLOW_OK, isRunning: false, error: null });
    useAnalyzeStore.setState({ seMeasurementsCount: 5 });
  });

  it.each(ALL_ROUTINES)('%s is ready with no disabledReason', (routine) => {
    const { result } = renderReadiness(routine);
    expect(result.current.ready).toBe(true);
    expect(result.current.disabledReason).toBeNull();
  });
});

describe('useRunReadiness — with no solved power flow', () => {
  // The routines that start from an operating point solve it themselves.
  it.each<[string, PflowResult | null]>([
    ['none was run', null],
    ['the last one did not converge', FAKE_PFLOW_BAD],
  ])('every routine is ready where %s', (_name, lastRun) => {
    seedReadyBaseline();
    usePflowStore.setState({ lastRun, isRunning: false, error: null });
    useAnalyzeStore.setState({ seMeasurementsCount: 5 });
    for (const routine of ALL_ROUTINES) {
      expect(renderReadiness(routine).result.current.ready, routine).toBe(true);
    }
  });
});

describe('useRunReadiness — after an eigenvalue analysis', () => {
  it.each(ALL_ROUTINES)('%s is ready', (routine) => {
    seedReadyBaseline();
    useAnalyzeStore.setState({ eigResult: EIG_AFTER_RUN, seMeasurementsCount: 5 });
    expect(renderReadiness(routine).result.current.ready).toBe(true);
  });
});

describe('useRunReadiness — sweep in progress', () => {
  beforeEach(() => {
    seedReadyBaseline();
    usePflowStore.setState({ lastRun: FAKE_PFLOW_OK, isRunning: false, error: null });
    useAnalyzeStore.setState({ seMeasurementsCount: 5 });
    useSweepStore.setState({
      activeSweepId: 'sweep-42',
      sweeps: {
        'sweep-42': {
          sweepId: 'sweep-42',
          parameterKind: 'disturbance.fault.tc',
          parameterTarget: 0,
          snapshotName: 'snap-A',
          total: 10,
          state: 'running',
          iterations: [
            // Three iterations completed.
            {
              iteration: 0,
              parameter_value: 1.0,
              converged: true,
              final_t: 2,
              callpert_count: 0,
              error: null,
            },
            {
              iteration: 1,
              parameter_value: 1.1,
              converged: true,
              final_t: 2,
              callpert_count: 0,
              error: null,
            },
            {
              iteration: 2,
              parameter_value: 1.2,
              converged: true,
              final_t: 2,
              callpert_count: 0,
              error: null,
            },
          ],
          truncated: false,
          error: null,
          startedAt: 0,
        },
      },
    });
  });

  it.each(ALL_ROUTINES)(
    '%s returns the sweep-in-progress reason with the id + progress',
    (routine) => {
      const { result } = renderReadiness(routine);
      expect(result.current.ready).toBe(false);
      expect(result.current.disabledReason).toBe(
        'Sweep sweep-42 in progress (3/10); wait for it or stop it.',
      );
    },
  );

  it('falls back to no-progress text when the sweep record is missing', () => {
    useSweepStore.setState({ activeSweepId: 'sweep-orphan', sweeps: {} });
    const { result } = renderReadiness('eig');
    expect(result.current.disabledReason).toBe(
      'Sweep sweep-orphan in progress; wait for it or stop it.',
    );
  });
});

describe('useRunReadiness — SE measurement gate', () => {
  beforeEach(() => {
    seedReadyBaseline();
    usePflowStore.setState({ lastRun: FAKE_PFLOW_OK, isRunning: false, error: null });
  });

  it('SE without measurements returns "Generate measurements first."', () => {
    useAnalyzeStore.setState({ seMeasurementsCount: null });
    const { result } = renderReadiness('se');
    expect(result.current.ready).toBe(false);
    expect(result.current.disabledReason).toBe('Generate measurements first.');
  });

  it('SE with zero measurements still gates', () => {
    useAnalyzeStore.setState({ seMeasurementsCount: 0 });
    const { result } = renderReadiness('se');
    expect(result.current.ready).toBe(false);
    expect(result.current.disabledReason).toBe('Generate measurements first.');
  });

  it('SE with positive measurement count is ready', () => {
    useAnalyzeStore.setState({ seMeasurementsCount: 12 });
    const { result } = renderReadiness('se');
    expect(result.current.ready).toBe(true);
  });

  it('the SE measurement gate does NOT affect EIG / CPF', () => {
    useAnalyzeStore.setState({ seMeasurementsCount: null });
    expect(renderReadiness('eig').result.current.ready).toBe(true);
    expect(renderReadiness('cpf').result.current.ready).toBe(true);
  });
});

describe('useRunReadiness — engine gate', () => {
  afterEach(forgetEngines);
  beforeEach(() => {
    seedReadyBaseline();
    useCaseStore.setState({ topology: TOPOLOGY_WITH_CONTROLLER });
  });

  it('a routine no engine here has is not ready, with the reason', () => {
    useSessionStore.getState().setEngines(SIENNA_PFLOW_ONLY);
    expect(renderReadiness('tds').result.current).toMatchObject({
      ready: false,
      disabledReason: 'No engine here runs time-domain simulation.',
    });
    expect(runReadinessNow('eig')).toMatchObject({
      ready: false,
      disabledReason: 'No engine here runs eigenvalue analysis.',
    });
    expect(runReadinessNow('pflow').ready).toBe(true);
  });

  it('a routine with no engine chosen for it says that one has to be', () => {
    useSessionStore.getState().setEngines(ANDES_ONLY);
    useAnalysesStore.setState({ engines: { tds: [] } });
    expect(renderReadiness('tds').result.current).toMatchObject({
      ready: false,
      disabledReason: 'Choose an engine for it first.',
    });
    expect(runReadinessNow('tds').disabledReason).toBe('Choose an engine for it first.');
    expect(runReadinessNow('eig').ready).toBe(true);
  });

  it('is ready with one that was chosen though it has the analysis as a study only', () => {
    useSessionStore.getState().setEngines(SIENNA_PFLOW_ONLY);
    useAnalysesStore.setState({ engines: { cpf: ['sienna'] } });
    expect(renderReadiness('cpf').result.current.ready).toBe(true);
  });

  it('waits until the models an engine lacks are left out or another one is chosen', () => {
    useSessionStore
      .getState()
      .setEngines(
        engineList(
          engineEntry('full', { routines: ['tds'] }),
          engineEntry('plain', { routines: ['tds'] }),
        ),
      );
    const lacks = need('models-lacking', [], {
      engines: ['full'],
      when: 'unless those models are left out',
      settled_by: 'leave_out_unsupported',
    });
    const engines = [engineOf('full'), engineOf('plain')];
    useAnalysesStore.setState({
      engines: { tds: ['full'] },
      forms: {},
      listed: [analysis('tds', 'Time domain', 'Dynamics', engines, { conditional: [lacks] })],
    });
    const { result } = renderReadiness('tds');
    expect(result.current).toEqual({ ready: false, disabledReason: CHOICE_FIRST });
    expect(runReadinessNow('tds').disabledReason).toBe(CHOICE_FIRST);

    act(() => useAnalysesStore.getState().setEngines('tds', ['plain']));
    expect(result.current.ready).toBe(true);
    act(() => {
      useAnalysesStore.getState().setEngines('tds', ['full']);
      useAnalysesStore
        .getState()
        .setForm('tds', { engineOptions: { full: { leave_out_unsupported: true } } });
    });
    expect(result.current.ready).toBe(true);
    useAnalysesStore.setState({ engines: {}, forms: {}, listed: null });
  });

  it('does not fire while the engines are not known, nor where one has the routine', () => {
    expect(renderReadiness('tds').result.current.ready).toBe(true);
    useSessionStore.getState().setEngines(ANDES_ONLY);
    expect(renderReadiness('tds').result.current.ready).toBe(true);
  });

  it('leaves a sweep alone, and comes after the "no case" reason', () => {
    useSessionStore.getState().setEngines(SIENNA_PFLOW_ONLY);
    expect(renderReadiness('sweep').result.current.ready).toBe(true);
    useCaseStore.setState({ selection: null });
    expect(renderReadiness('tds').result.current.disabledReason).toBe('No case loaded.');
  });
});

describe('useRunReadiness — gate ordering', () => {
  it('"No case loaded." shadows every other reason', () => {
    // Sweep is "in progress" + no measurements,
    // but no case → the case reason wins.
    useSweepStore.setState({
      activeSweepId: 'sweep-42',
      sweeps: {},
    });
    useAnalyzeStore.setState({ eigResult: EIG_AFTER_RUN });
    const { result } = renderReadiness('pflow');
    expect(result.current.disabledReason).toBe('No case loaded.');
  });

  it('sweep-in-progress shadows the measurements a state estimation asks for', () => {
    seedReadyBaseline();
    useSweepStore.setState({ activeSweepId: 'sweep-1', sweeps: {} });
    const { result } = renderReadiness('se');
    expect(result.current.disabledReason).toMatch(/Sweep sweep-1 in progress/);
  });
});

describe('runReadinessNow', () => {
  // What a command asks when it is chosen: the same answer the Run button of
  // the routine shows, read off the stores at that moment.
  it('answers what the hook answers, for every routine and in each state', () => {
    const states: Array<() => void> = [
      () => {},
      seedReadyBaseline,
      () => {
        seedReadyBaseline();
        useCaseStore.setState({ topology: TOPOLOGY_WITH_CONTROLLER });
        usePflowStore.setState({
          lastRun: { converged: true, iterations: 3 } as unknown as PflowResult,
        });
      },
      () => {
        seedReadyBaseline();
        useCaseStore.setState({ topology: TOPOLOGY_STATIC_ONLY });
      },
      () => {
        seedReadyBaseline();
        useRunsStore.getState().startRun({ runId: 'run-1', tf: 5, columnNames: ['Bus_1_v'] });
      },
      () => {
        seedReadyBaseline();
        useCaseStore.setState({ loadingPath: parseWorkspacePath('kundur.xlsx') });
      },
    ];
    for (const seed of states) {
      resetStores();
      seed();
      for (const routine of ALL_ROUTINES) {
        const { result, unmount } = renderReadiness(routine);
        expect(runReadinessNow(routine), routine).toEqual(result.current);
        unmount();
      }
    }
  });

  it('reads the stores as they are when it is called, with no component mounted', () => {
    resetStores();
    expect(runReadinessNow('pflow')).toMatchObject({
      ready: false,
      disabledReason: 'No case loaded.',
    });
    seedReadyBaseline();
    expect(runReadinessNow('pflow').ready).toBe(true);
    expect(runReadinessNow('se')).toMatchObject({
      ready: false,
      disabledReason: 'Generate measurements first.',
    });
  });
});
