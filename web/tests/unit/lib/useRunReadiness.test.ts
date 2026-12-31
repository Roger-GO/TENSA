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
import { renderHook } from '@testing-library/react';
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
import type { EigResult, EngineList, PflowResult } from '@/api/types';

const ALL_ROUTINES: RunRoutine[] = ['pflow', 'tds', 'eig', 'cpf', 'se', 'sweep'];

const ANDES_ONLY: EngineList = {
  engines: [
    {
      name: 'andes',
      home: true,
      available: true,
      unavailable_reason: null,
      slow_start: false,
      versions: {},
      formats: { read: [], write: [] },
      routines: ['pflow', 'tds', 'eig', 'cpf', 'se'],
      ops: [],
      editing: true,
    },
  ],
};

const SIENNA_PFLOW_ONLY: EngineList = {
  engines: [
    {
      name: 'sienna',
      home: true,
      available: true,
      unavailable_reason: null,
      slow_start: false,
      versions: {},
      formats: { read: [], write: [] },
      routines: ['pflow'],
      ops: [],
      editing: false,
    },
  ],
};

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
    engine: null,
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
  it('a routine the engine lacks is not ready, with the reason', () => {
    seedReadyBaseline();
    useSessionStore.getState().setEngine('sienna');
    useSessionStore.getState().setEngines(SIENNA_PFLOW_ONLY);
    usePflowStore.setState({ lastRun: FAKE_PFLOW_OK, isRunning: false, error: null });
    useCaseStore.setState({ topology: TOPOLOGY_WITH_CONTROLLER });
    const { result } = renderReadiness('tds');
    expect(result.current.ready).toBe(false);
    expect(result.current.disabledReason).toBe(
      'Time-domain simulation is not available with the Sienna engine.',
    );
  });

  it('does not fire when the engines list is not loaded (engineRoutines null)', () => {
    seedReadyBaseline();
    useSessionStore.getState().setEngine('sienna');
    useCaseStore.setState({ topology: TOPOLOGY_WITH_CONTROLLER });
    const { result } = renderReadiness('tds');
    expect(result.current.ready).toBe(true);
  });

  it('does not fire when the list does not name the engine', () => {
    seedReadyBaseline();
    useSessionStore.getState().setEngine('psse');
    useSessionStore.getState().setEngines(ANDES_ONLY);
    useCaseStore.setState({ topology: TOPOLOGY_WITH_CONTROLLER });
    const { result } = renderReadiness('tds');
    expect(result.current.ready).toBe(true);
  });

  it('does not fire when the engine lists the routine', () => {
    seedReadyBaseline();
    useSessionStore.getState().setEngine('andes');
    useSessionStore.getState().setEngines(ANDES_ONLY);
    useCaseStore.setState({ topology: TOPOLOGY_WITH_CONTROLLER });
    const { result } = renderReadiness('tds');
    expect(result.current.ready).toBe(true);
  });

  it('sweep is never gated by it', () => {
    seedReadyBaseline();
    useSessionStore.getState().setEngine('sienna');
    useSessionStore.getState().setEngines(SIENNA_PFLOW_ONLY);
    const { result } = renderReadiness('sweep');
    expect(result.current.ready).toBe(true);
  });

  it('comes after the "no case" reason', () => {
    useSessionStore.getState().setEngine('sienna');
    useSessionStore.getState().setEngines(SIENNA_PFLOW_ONLY);
    const { result } = renderReadiness('tds');
    expect(result.current.disabledReason).toBe('No case loaded.');
  });

  it('runReadinessNow reads the engines list from the store', () => {
    seedReadyBaseline();
    useSessionStore.getState().setEngine('sienna');
    useSessionStore.getState().setEngines(SIENNA_PFLOW_ONLY);
    useCaseStore.setState({ topology: TOPOLOGY_WITH_CONTROLLER });
    expect(runReadinessNow('tds')).toMatchObject({
      ready: false,
      disabledReason: 'Time-domain simulation is not available with the Sienna engine.',
    });
  });

  it('runReadinessNow applies the gate with no hook mounted', () => {
    seedReadyBaseline();
    useSessionStore.getState().setEngine('sienna');
    useSessionStore.getState().setEngines(SIENNA_PFLOW_ONLY);
    useCaseStore.setState({ topology: TOPOLOGY_WITH_CONTROLLER });
    // No renderHook here: the non-hook reader sees the same store.
    expect(runReadinessNow('eig')).toMatchObject({
      ready: false,
      disabledReason: 'Eigenvalue analysis is not available with the Sienna engine.',
    });
    expect(runReadinessNow('pflow').ready).toBe(true);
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
