import { useEffect } from 'react';
import { useRunAnalysis } from '@/api/queries';
import { hasRunUnderWay } from '@/lib/runUnderWay';
import { startRoutine } from '@/lib/startRoutine';
import { useLatest } from '@/lib/useLatest';
import { useAnalysesStore } from '@/store/analyses';
import { isTerminalStatus, useJobsStore, type JobKind } from '@/store/jobs';
import { usePflowStore } from '@/store/pflow';
import { useRerunStore } from '@/store/rerun';
import { useRunsStore } from '@/store/runs';
import type { ResultRoutine } from '@/store/staleResults';

/** The job each routine runs as. A time-domain run is told by its run. */
const JOB: Record<Exclude<ResultRoutine, 'tds'>, JobKind> = {
  pflow: 'pflow',
  eig: 'eig',
  cpf: 'cpf',
  se: 'se',
};

/** How long a routine may take to begin before the next one is started without it. */
const BEGIN_WITHIN_MS = 90_000;

/** Call `ended` once, when the routine that is about to be started has run or has failed to. */
function whenEnded(routine: ResultRoutine, ended: () => void): () => void {
  const jobsBefore = new Set(Object.keys(useJobsStore.getState().jobs));
  const runBefore = useRunsStore.getState().activeRunId;
  let over = false;
  const finish = () => {
    if (over) return;
    over = true;
    leave();
    // Not within the update of a store that said so.
    setTimeout(ended, 0);
  };
  const look = () => {
    // Its own job, or one that failed on the way to it: a disturbance that was refused.
    const jobs = Object.values(useJobsStore.getState().jobs).filter(
      (job) =>
        !jobsBefore.has(job.id) &&
        (job.status === 'failed' ||
          job.status === 'cancelled' ||
          (routine !== 'tds' && job.kind === JOB[routine])),
    );
    const { activeRunId } = useRunsStore.getState();
    const streams = routine === 'tds' && activeRunId !== null && activeRunId !== runBefore;
    if (jobs.length === 0 && !streams) return;
    clearTimeout(giveUp);
    const busy =
      jobs.some((job) => !isTerminalStatus(job.status)) ||
      usePflowStore.getState().isRunning ||
      hasRunUnderWay(useRunsStore.getState());
    if (!busy) finish();
  };
  const giveUp = setTimeout(finish, BEGIN_WITHIN_MS);
  const off = [
    useJobsStore.subscribe(look),
    useRunsStore.subscribe(look),
    usePflowStore.subscribe(look),
  ];
  function leave() {
    clearTimeout(giveUp);
    for (const unsubscribe of off) unsubscribe();
  }
  return () => {
    over = true;
    leave();
  };
}

/**
 * Works off the list of "Run all again" (`store/rerun.ts`): starts the next one when the one
 * before has ended, also when that ended in an error, which is said where it always is. A
 * routine runs through its own Run button, with what its form says; an analysis on chosen
 * engines runs with the request it had. Another case ends the list (`store/index.ts`).
 */
export function RerunHost() {
  const { items, at, next } = useRerunStore();
  const runRef = useLatest(useRunAnalysis().mutateAsync);
  const item = items[at];

  useEffect(() => {
    if (item === undefined) return;
    let left = false;
    let leave: () => void = () => undefined;
    const start = async () => {
      if (item.on === 'session') {
        leave = whenEnded(item.routine, next);
        if (startRoutine(item.routine, true)) return;
        leave();
      } else {
        const last = useAnalysesStore.getState().runs[item.routine];
        if (last !== undefined) {
          // What went wrong is in the store, where the panel shows it.
          await runRef
            .current({ request: last.request, analysis: last.analysis })
            .catch(() => undefined);
        }
      }
      if (!left) next();
    };
    const soon = setTimeout(() => void start(), 0);
    return () => {
      left = true;
      clearTimeout(soon);
      leave();
    };
  }, [item, next, runRef]);

  return null;
}
