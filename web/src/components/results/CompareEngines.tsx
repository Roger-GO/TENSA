/**
 * The way from the result of one engine to how the engines of the same run differ, and to
 * why one of them has no answer. Nothing where a single engine was asked.
 */
import { Button } from '@/components/ui/button';
import type { AnalysisRoutine } from '@/api/analysisTypes';
import { useAnalysesStore } from '@/store/analyses';
import { useLayoutStore } from '@/store/layout';

export function CompareEngines({ routine }: { routine: AnalysisRoutine }) {
  const several = useAnalysesStore((s) => {
    const run = s.runs[routine];
    return run !== undefined && !run.stale && run.request.engines.length > 1;
  });
  if (!several) return null;
  return (
    <Button
      type="button"
      variant="ghost"
      size="sm"
      data-testid={`compare-engines-${routine}`}
      onClick={() => {
        useAnalysesStore.getState().show(routine);
        useLayoutStore.getState().showResultsTab('engines');
      }}
    >
      Compare the engines
    </Button>
  );
}
