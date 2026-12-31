import { Button } from '@/components/ui/button';
import { RunAllAgain } from '@/components/shell/RunAllAgain';
import { chooseRoutine, startRoutine } from '@/lib/startRoutine';
import { staleResultsText } from '@/lib/staleWording';
import { useHasResult } from '@/lib/useOldResults';
import { useAnalyzeStore } from '@/store/analyze';
import { useRerunStore } from '@/store/rerun';
import { useStaleResultsStore, type ResultRoutine } from '@/store/staleResults';

const RUN_LABEL: Record<ResultRoutine, string> = {
  pflow: 'Run PF',
  tds: 'Run TDS',
  eig: 'Run EIG',
  cpf: 'Run CPF',
  se: 'Run SE',
};

/**
 * One line over a result of another case than the open one: which change is between the two,
 * with the button that runs its routine on the case as it is now, and one that runs every old
 * result again when there are several. The result itself stays, as readable as before.
 */
export function StaleResultsNote({ routine }: { routine: ResultRoutine }) {
  const stale = useStaleResultsStore((s) => s.stale.has(routine));
  const madeOn = useStaleResultsStore((s) => s.madeOn[routine]);
  const changes = useStaleResultsStore((s) => s.changes);
  const hasResult = useHasResult()[routine];
  const runningAll = useRerunStore((s) => s.items.length > 0);
  // A QV curve is of a bus, which is picked in its form.
  const qv = useAnalyzeStore((s) => s.cpfResult?.mode === 'qv') && routine === 'cpf';
  if (!stale || !hasResult) return null;
  return (
    <div
      role="status"
      data-testid={`stale-results-${routine}`}
      className="border-border bg-muted/40 text-foreground flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1 border-b px-3 py-1 text-xs"
    >
      <span>{staleResultsText(madeOn, changes)}</span>
      {runningAll ? null : (
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => (qv ? chooseRoutine('cpf', 'qv') : startRoutine(routine, true))}
          data-testid={`stale-results-run-${routine}`}
          className="h-6 px-2 text-[11px]"
        >
          {qv ? 'QV curve…' : RUN_LABEL[routine]}
        </Button>
      )}
      <RunAllAgain />
    </div>
  );
}
