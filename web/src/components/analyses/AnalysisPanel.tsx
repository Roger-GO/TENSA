import { EmptyState, CursorIcon } from '@/components/ui/EmptyState';

/** Analysis setup lives here. The full setup forms are supplied by the analyses unit. */
export function AnalysisPanel() {
  return (
    <div data-testid="analysis-panel" className="flex h-full min-h-0 flex-col">
      <EmptyState
        icon={<CursorIcon />}
        title="Choose an analysis"
        description="Choose the analysis and the engines to run it on. Its results open in the Results bar."
        emptyStateKey="analysis-panel"
      />
    </div>
  );
}
