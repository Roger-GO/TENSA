import { Button } from '@/components/ui/button';
import { chooseRoutine, startRoutine } from '@/lib/startRoutine';
import { STALE_RESULTS_TEXT } from '@/lib/staleWording';
import { useAnalyzeStore } from '@/store/analyze';
import { isSolvedPflow, usePflowStore } from '@/store/pflow';
import { useRunsStore } from '@/store/runs';
import { useStaleResultsStore, type ResultRoutine } from '@/store/staleResults';

const RUN_LABEL: Record<ResultRoutine, string> = {
  pflow: 'Run PF',
  tds: 'Run TDS',
  eig: 'Run EIG',
  cpf: 'Run CPF',
  se: 'Run SE',
};

/** Whether the tab of `routine` in the Results bar shows a result of it. */
function useHasResult(routine: ResultRoutine): boolean {
  const pflow = usePflowStore((s) => s.lastRun !== null && isSolvedPflow(s.lastRun));
  const tds = useRunsStore((s) => s.activeRunId !== null);
  const eig = useAnalyzeStore((s) => s.eigResult !== null);
  const cpf = useAnalyzeStore((s) => s.cpfResult !== null);
  const se = useAnalyzeStore((s) => s.seResult !== null);
  return { pflow, tds, eig, cpf, se }[routine];
}

/**
 * One line over a result the case has been changed since, with the button that runs its
 * routine on the case as it is now. The result itself stays, as readable as before.
 */
export function StaleResultsNote({ routine }: { routine: ResultRoutine }) {
  const stale = useStaleResultsStore((s) => s.stale.has(routine));
  const hasResult = useHasResult(routine);
  // A QV curve is of a bus, which is picked in its form.
  const qv = useAnalyzeStore((s) => s.cpfResult?.mode === 'qv') && routine === 'cpf';
  if (!stale || !hasResult) return null;
  return (
    <div
      role="status"
      data-testid={`stale-results-${routine}`}
      className="border-border bg-muted/40 text-foreground flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1 border-b px-3 py-1 text-xs"
    >
      <span>{STALE_RESULTS_TEXT}</span>
      <Button
        type="button"
        variant="outline"
        size="sm"
        onClick={() => (qv ? chooseRoutine('cpf', 'qv') : startRoutine(routine))}
        data-testid={`stale-results-run-${routine}`}
        className="h-6 px-2 text-[11px]"
      >
        {qv ? 'QV curve…' : RUN_LABEL[routine]}
      </Button>
    </div>
  );
}
