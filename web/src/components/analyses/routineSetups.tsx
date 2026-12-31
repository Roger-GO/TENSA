/**
 * The analyses that have a form and a run of their own on one engine.
 *
 * Their results show in the tables, in the plot as they come and, for some, on the
 * diagram. The form of one is used when the engine chosen for it has the routine and is
 * the only one chosen, and offers what that engine takes. With several engines, or one
 * that answers the analysis only as a study, the form is drawn from the option list.
 */
import { Suspense, type ReactNode } from 'react';
import type { AnalysisReadiness, AnalysisRoutine } from '@/api/analysisTypes';
import type { EngineList } from '@/api/types';
import { ScheduledDisturbances } from '@/components/disturbance/ScheduledDisturbances';
import { LoadingPanel } from '@/components/ui/Lazy';
import { enginesWithRoutine, runEngineOf } from '@/lib/chosenEngines';
import { lazyNamed } from '@/lib/lazyNamed';
import { RunFooter } from './RunFooter';
import { RunSlot } from './RunSlot';

// Each form is fetched when its analysis is picked: the Analysis tab is on the
// first screen, and most of these are never opened in a visit.
const PflowSetup = lazyNamed(() => import('@/components/pflow/PflowPanel'), 'PflowSetup');
const TdsSetup = lazyNamed(() => import('@/components/tds/TdsSetup'), 'TdsSetup');
const EigSetup = lazyNamed(() => import('@/components/analyze/AnalyzePanel'), 'EigSetup');
const CpfSetup = lazyNamed(() => import('@/components/analyze/AnalyzePanel'), 'CpfSetup');
const CpfSubModePicker = lazyNamed(
  () => import('@/components/analyze/AnalyzePanel'),
  'CpfSubModePicker',
);
const SeSetup = lazyNamed(() => import('@/components/analyze/AnalyzePanel'), 'SeSetup');

/** A form whose code may still be on its way; the run control beside it does not wait. */
const fetched = (form: ReactNode) => <Suspense fallback={<LoadingPanel />}>{form}</Suspense>;

interface RoutineSetup {
  label: string;
  group: string;
  description: string;
  setup: () => ReactNode;
}

export const ROUTINE_SETUPS: Readonly<Partial<Record<AnalysisRoutine, RoutineSetup>>> = {
  pflow: {
    label: 'Power flow',
    group: 'Power flow',
    description: 'The voltages and flows of the case in steady state.',
    setup: () => (
      <div className="flex flex-col gap-3 p-3">
        <RunFooter>
          <RunSlot mode="pf" />
        </RunFooter>
        {fetched(<PflowSetup runButton={false} />)}
      </div>
    ),
  },
  eig: {
    label: 'Eigenvalues',
    group: 'Dynamics',
    description: 'The modes of the case around its operating point, with their damping.',
    setup: () => fetched(<EigSetup />),
  },
  tds: {
    label: 'Time domain',
    group: 'Dynamics',
    description: 'The case stepped through time after a disturbance.',
    setup: () => (
      <div className="flex flex-col gap-3 pt-3">
        <RunFooter>
          <RunSlot mode="tds" />
        </RunFooter>
        <section aria-label="Disturbances">
          <h3 className="text-foreground px-3 pb-1 text-xs font-medium">Disturbances</h3>
          <ScheduledDisturbances />
        </section>
        {fetched(<TdsSetup className="h-auto px-3 pb-3" />)}
      </div>
    ),
  },
  cpf: {
    label: 'Continuation power flow',
    group: 'Voltage stability',
    description: 'How far the load can grow before the voltage collapses.',
    setup: () =>
      fetched(
        <div className="flex flex-col gap-3 pt-3">
          <CpfSubModePicker className="ml-3" />
          <CpfSetup className="px-3 pb-3" />
        </div>,
      ),
  },
  se: {
    label: 'State estimation',
    group: 'Data',
    description: 'The most likely state of the case from its measurements.',
    setup: () => fetched(<SeSetup />),
  },
};

/** The form an analysis has of its own for the engines chosen, where they are one that runs it. */
export function routineSetupFor(
  routine: AnalysisRoutine,
  chosen: readonly string[],
  engines: EngineList | null | undefined,
): RoutineSetup | undefined {
  return runEngineOf(routine, chosen, engines) === null ? undefined : ROUTINE_SETUPS[routine];
}

/**
 * The analyses with a form of their own, for when the server's list of analyses cannot
 * be read: the list of engines says who runs them.
 */
export function analysesWithSetups(engines: EngineList | null | undefined): AnalysisReadiness[] {
  return Object.entries(ROUTINE_SETUPS).flatMap(([routine, own]) => {
    const able = enginesWithRoutine(engines, routine);
    if (own === undefined || able.length === 0) return [];
    return [
      {
        routine,
        label: own.label,
        group: own.group,
        description: own.description,
        study: false,
        ready: true,
        missing: [],
        conditional: [],
        assumed: [],
        comparable: false,
        options: [],
        takes: [],
        result: '',
        engines: able.map((engine) => ({
          engine,
          available: true,
          reason: null,
          options: [],
          choices: {},
        })),
        summary: [],
        tables: [],
        curves: [],
      },
    ];
  });
}
