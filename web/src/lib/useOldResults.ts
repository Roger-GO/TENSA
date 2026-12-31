/**
 * The results on the page that are of another case than the open one and can be made again
 * without a question: what "Run all again" runs.
 */
import { useMemo } from 'react';
import type { AnalysisRoutine } from '@/api/analysisTypes';
import { useAnalysesStore } from '@/store/analyses';
import { useAnalyzeStore } from '@/store/analyze';
import { isSolvedPflow, usePflowStore } from '@/store/pflow';
import type { RerunItem } from '@/store/rerun';
import { useRunsStore } from '@/store/runs';
import { useStaleResultsStore, type ResultRoutine } from '@/store/staleResults';

/** Whether the tab of each routine in the Results bar shows a result of it. */
export function useHasResult(): Record<ResultRoutine, boolean> {
  const pflow = usePflowStore((s) => s.lastRun !== null && isSolvedPflow(s.lastRun));
  const tds = useRunsStore((s) => s.activeRunId !== null);
  const eig = useAnalyzeStore((s) => s.eigResult !== null);
  const cpf = useAnalyzeStore((s) => s.cpfResult !== null);
  const se = useAnalyzeStore((s) => s.seResult !== null);
  return { pflow, tds, eig, cpf, se };
}

/** The quick ones first; the time-domain run, which takes the longest, last. */
const ORDER: readonly ResultRoutine[] = ['pflow', 'eig', 'cpf', 'se', 'tds'];

export function useOldResults(): RerunItem[] {
  const stale = useStaleResultsStore((s) => s.stale);
  const { pflow, tds, eig, cpf, se } = useHasResult();
  // A QV curve is of a bus, which is picked in its form.
  const qv = useAnalyzeStore((s) => s.cpfResult?.mode === 'qv');
  const runs = useAnalysesStore((s) => s.runs);
  return useMemo(() => {
    const has = { pflow, tds, eig, cpf: cpf && !qv, se };
    return [
      ...ORDER.filter((routine) => has[routine] && stale.has(routine)).map(
        (routine) => ({ on: 'session', routine }) as const,
      ),
      ...Object.entries(runs)
        .filter(([, run]) => run?.stale === true && run.waiting.length === 0)
        .map(([routine]) => ({ on: 'engines', routine: routine as AnalysisRoutine }) as const),
    ];
  }, [stale, pflow, tds, eig, cpf, se, qv, runs]);
}
