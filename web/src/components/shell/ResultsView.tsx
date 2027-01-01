import { cn } from '@/lib/cn';
import { Button } from '@/components/ui/button';
import { ChartLineIcon, EmptyState } from '@/components/ui/EmptyState';
import { ResultsDrawer } from '@/components/shell/ResultsDrawer';
import { useLayoutStore } from '@/store/layout';
import { useAnalyzeStore } from '@/store/analyze';
import { useAnalysesStore } from '@/store/analyses';
import { usePflowStore } from '@/store/pflow';
import { usePflowHistoryStore } from '@/store/pflowHistory';
import { useRunsStore } from '@/store/runs';

export function ResultsView({ className }: { className?: string }) {
  const setResultsViewActive = useLayoutStore((s) => s.setResultsViewActive);
  const hasPfResult = usePflowStore((s) => s.lastRun !== null);
  const hasPfHistory = usePflowHistoryStore((s) => s.snapshots.length > 0);
  const hasRuns = useRunsStore((s) => Object.keys(s.runs).length > 0);
  const hasEig = useAnalyzeStore((s) => s.eigResult !== null);
  const hasCpf = useAnalyzeStore((s) => s.cpfResult !== null);
  const hasSe = useAnalyzeStore((s) => s.seResult !== null);
  const hasAnalyses = useAnalysesStore((s) => Object.keys(s.runs).length > 0);
  const hasResults =
    hasPfResult || hasPfHistory || hasRuns || hasEig || hasCpf || hasSe || hasAnalyses;

  return (
    <div data-testid="results-view" className={cn('flex h-full min-h-0 flex-col', className)}>
      <div className="border-border bg-muted/30 flex h-9 shrink-0 items-center gap-3 border-b px-3">
        <span className="text-foreground text-sm font-medium">Results</span>
        <span className="text-muted-foreground text-xs">
          The diagram and parameters are hidden. Show the diagram to edit the system.
        </span>
        <span aria-hidden="true" className="min-w-0 flex-1" />
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => setResultsViewActive(false)}
          data-testid="results-view-exit"
          aria-label="Exit results view"
          className="px-2 text-xs"
        >
          Show diagram
        </Button>
      </div>
      <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
        {hasResults ? (
          <ResultsDrawer alwaysOpen />
        ) : (
          <EmptyState
            icon={<ChartLineIcon />}
            title="No results yet"
            description="Run an analysis to see its results here."
            action={{ label: 'Show diagram', onClick: () => setResultsViewActive(false) }}
            emptyStateKey="results-view"
          />
        )}
      </div>
    </div>
  );
}
