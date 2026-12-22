/**
 * The analyses the open session runs itself.
 *
 * The open session has a case set up on one engine, and what it runs shows on the
 * diagram, in the tables and in the plot as it goes. These are the forms for that:
 * one is used when the open session's engine is the only one chosen. With another
 * engine or several, the form drawn from the option list is used instead.
 */
import type { ReactNode } from 'react';
import type { AnalysisReadiness, AnalysisRoutine } from '@/api/analysisTypes';
import { CpfSetup, CpfSubModePicker, EigSetup, SeSetup } from '@/components/analyze/AnalyzePanel';
import { ScheduledDisturbances } from '@/components/disturbance/ScheduledDisturbances';
import { PflowSetup } from '@/components/pflow/PflowPanel';
import { TdsSetup } from '@/components/tds/TdsSetup';
import { RunSlot } from './RunSlot';

interface LiveSetup {
  label: string;
  group: string;
  description: string;
  setup: () => ReactNode;
}

export const LIVE_SETUPS: Readonly<Partial<Record<AnalysisRoutine, LiveSetup>>> = {
  pflow: {
    label: 'Power flow',
    group: 'Power flow',
    description: 'The voltages and flows of the case in steady state.',
    setup: () => (
      <div className="flex flex-col gap-3 p-3">
        <RunSlot mode="pf" />
        <PflowSetup runButton={false} />
      </div>
    ),
  },
  eig: {
    label: 'Eigenvalues',
    group: 'Dynamics',
    description: 'The modes of the case around its operating point, with their damping.',
    setup: () => <EigSetup />,
  },
  tds: {
    label: 'Time domain',
    group: 'Dynamics',
    description: 'The case stepped through time after a disturbance.',
    setup: () => (
      <div className="flex flex-col gap-3 pt-3">
        <div className="px-3">
          <RunSlot mode="tds" />
        </div>
        <section aria-label="Disturbances">
          <h3 className="text-foreground px-3 pb-1 text-xs font-medium">Disturbances</h3>
          <ScheduledDisturbances />
        </section>
        <TdsSetup className="h-auto px-3 pb-3" />
      </div>
    ),
  },
  cpf: {
    label: 'Continuation power flow',
    group: 'Voltage stability',
    description: 'How far the load can grow before the voltage collapses.',
    setup: () => (
      <div className="flex flex-col gap-3 pt-3">
        <CpfSubModePicker className="ml-3" />
        <CpfSetup />
      </div>
    ),
  },
  se: {
    label: 'State estimation',
    group: 'Data',
    description: 'The most likely state of the case from its measurements.',
    setup: () => <SeSetup />,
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
            comparable: false,
            options: [],
            engines: [{ engine: sessionEngine, available: true, reason: null, options: [] }],
            summary: [],
            tables: [],
            curves: [],
          },
        ],
  );
}
