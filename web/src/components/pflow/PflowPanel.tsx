import { cn } from '@/lib/cn';
import { PflowOptionsForm } from './PflowOptionsForm';
import { PflowSummary } from './PflowSummary';
import { PflowComparePanel } from './PflowComparePanel';
import { usePflowHistoryStore } from '@/store/pflowHistory';
import { useLayoutStore } from '@/store/layout';

/**
 * PflowPanel keeps the setup above the results while the shell moves them to
 * their separate places. PflowSetup and PflowResults can also be mounted alone.
 */

export interface PflowPanelProps {
  className?: string;
}

export function PflowSetup({
  className,
  runButton = true,
}: PflowPanelProps & {
  /** False where the run control of the page is drawn beside the options. */
  runButton?: boolean;
}) {
  return (
    <div data-testid="pflow-setup" className={cn('min-w-0', className)}>
      <PflowOptionsForm className="w-full max-w-full shrink-0" runButton={runButton} />
    </div>
  );
}

export function PflowResults({ className }: PflowPanelProps) {
  const comparable = usePflowHistoryStore((s) => s.snapshots.length > 1);
  const compareOpen = useLayoutStore((s) => s.pflowCompareOpen);
  const setCompareOpen = useLayoutStore((s) => s.setPflowCompareOpen);
  return (
    <div data-testid="pflow-results" className={cn('flex min-w-0 flex-col gap-5', className)}>
      <PflowSummary className="min-w-0" />
      {comparable ? (
        <details
          data-testid="pflow-results-compare"
          open={compareOpen}
          onToggle={(event) => setCompareOpen(event.currentTarget.open)}
          className="border-border min-w-0 rounded border"
        >
          <summary
            className={cn(
              'text-foreground hover:bg-muted/40 cursor-pointer px-3 py-2 text-sm font-medium',
              'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
            )}
          >
            Compare with an earlier power flow
          </summary>
          <PflowComparePanel className="border-border border-t" />
        </details>
      ) : null}
    </div>
  );
}

export function PflowPanel({ className }: PflowPanelProps) {
  return (
    <div
      data-testid="pflow-panel"
      className={cn('flex min-h-0 flex-1 flex-col gap-y-5 overflow-auto p-3', className)}
    >
      <PflowSetup />
      <PflowResults />
    </div>
  );
}
