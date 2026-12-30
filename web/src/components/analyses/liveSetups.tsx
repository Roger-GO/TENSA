/**
 * The analyses the open session runs itself.
 *
 * The open session has a case set up on one engine, and what it runs shows in the
 * tables, in the plot as it goes and, for some, on the diagram. These are the forms:
 * one is used when the open session's engine is the only one chosen. With another
 * engine or several, the form drawn from the option list is used instead.
 */
import { Suspense, type ReactNode } from 'react';
import type { AnalysisReadiness, AnalysisRoutine } from '@/api/analysisTypes';
import { ScheduledDisturbances } from '@/components/disturbance/ScheduledDisturbances';
import { LoadingPanel } from '@/components/ui/Lazy';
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

interface LiveSetup {
  label: string;
  group: string;
  description: string;
  /** Whether the diagram draws the result; the others show in the Results bar alone. */
  onDiagram: boolean;
  setup: () => ReactNode;
}

export const LIVE_SETUPS: Readonly<Partial<Record<AnalysisRoutine, LiveSetup>>> = {
  pflow: {
    label: 'Power flow',
    group: 'Power flow',
    description: 'The voltages and flows of the case in steady state.',
    onDiagram: true,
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
    onDiagram: false,
    setup: () => fetched(<EigSetup />),
  },
  tds: {
    label: 'Time domain',
    group: 'Dynamics',
    description: 'The case stepped through time after a disturbance.',
    onDiagram: true,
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
    onDiagram: false,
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
    onDiagram: false,
    setup: () => fetched(<SeSetup />),
  },
};

/** Whether the open session runs this analysis itself for the engines chosen. */
export function runsLive(
  routine: AnalysisRoutine,
  engines: readonly string[],
  sessionEngine: string | null,
  sessionRoutines: readonly string[] | null,
): boolean {
  return (
    LIVE_SETUPS[routine] !== undefined &&
    engines.length === 1 &&
    engines[0] === sessionEngine &&
    (sessionRoutines === null || sessionRoutines.includes(routine))
  );
}

/**
 * The server's list with what the open session runs itself added: the list says
 * which engines run an analysis on a copy of the case, and the engine of the open
 * session can have one it runs only there. That one can be chosen, by itself.
 */
export function withSessionEngine(
  analyses: readonly AnalysisReadiness[],
  sessionEngine: string | null,
  sessionRoutines: readonly string[] | null,
): AnalysisReadiness[] {
  return analyses.map((analysis) =>
    sessionEngine !== null &&
    runsLive(analysis.routine, [sessionEngine], sessionEngine, sessionRoutines)
      ? {
          ...analysis,
          engines: analysis.engines.map((entry) =>
            entry.engine === sessionEngine ? { ...entry, available: true } : entry,
          ),
        }
      : analysis,
  );
}

/**
 * The analyses of the open session alone, for when the server's list of analyses
 * cannot be read: what the session runs itself needs nothing of that list.
 */
export function sessionAnalyses(
  sessionEngine: string | null,
  sessionRoutines: readonly string[] | null,
): AnalysisReadiness[] {
  if (sessionEngine === null) return [];
  return Object.entries(LIVE_SETUPS).flatMap(([routine, live]) =>
    live === undefined || (sessionRoutines !== null && !sessionRoutines.includes(routine))
      ? []
      : [
          {
            routine,
            label: live.label,
            group: live.group,
            description: live.description,
            study: false,
            ready: true,
            missing: [],
            conditional: [],
            assumed: [],
            comparable: false,
            options: [],
            takes: [],
            result: '',
            engines: [
              { engine: sessionEngine, available: true, reason: null, options: [], choices: {} },
            ],
            summary: [],
            tables: [],
            curves: [],
          },
        ],
  );
}
