import { Suspense, useState } from 'react';
import type { ReactNode } from 'react';
import { cn } from '@/lib/cn';
import { lazyNamed } from '@/lib/lazyNamed';
import { LoadingPanel } from '@/components/ui/Lazy';
import { TimeSeriesPlot } from '@/components/plots/TimeSeriesPlot';
import { PlotQuantityToggles } from '@/components/plots/PlotQuantityToggles';
import { ScrubControl } from '@/components/plots/ScrubControl';
import { VariableTreePicker } from '@/components/plots/VariableTreePicker';
import { PlottedRunsOutOfStep } from '@/components/results/OutOfStepWarning';
import { RunHistoryButton } from '@/components/history/RunHistoryButton';
import { useLayoutStore } from '@/store/layout';
import { usePlotStore } from '@/store/plot';
import { usePlotRunId } from '@/components/plots/overlayRuns';

const ResponseMetricsPanel = lazyNamed(
  () => import('@/components/plots/ResponseMetricsPanel'),
  'ResponseMetricsPanel',
);

/** The plot, its scrub control, variable picker and response metrics. */
export function PlotPanelContent() {
  const [showVars, setShowVars] = useState(false);
  const [showMetrics, setShowMetrics] = useState(false);
  const resultsViewActive = useLayoutStore((s) => s.resultsViewActive);
  const setResultsViewActive = useLayoutStore((s) => s.setResultsViewActive);
  const plotRun = usePlotRunId();
  const selectedCount = usePlotStore((s) =>
    plotRun === null ? 0 : (s.selectedByRun[plotRun]?.size ?? 0),
  );
  return (
    <div
      data-testid="plot-panel-content"
      className="flex h-full min-h-0 flex-col gap-2 overflow-y-auto p-2"
    >
      <PlottedRunsOutOfStep />
      <div className="flex flex-1 flex-col">
        <TimeSeriesPlot
          toolbar={
            <>
              <PlotQuantityToggles />
              {resultsViewActive ? null : (
                <button
                  type="button"
                  onClick={() => setResultsViewActive(true)}
                  title="Give the plot the whole window, hiding the diagram"
                  data-testid="plot-expand"
                  className={cn(
                    'border-border bg-background rounded border px-2 py-0.5 text-xs',
                    'hover:bg-muted transition-colors',
                    'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
                  )}
                >
                  Expand plot
                </button>
              )}
            </>
          }
          actions={<RunHistoryButton testId="plot-run-history" />}
        />
      </div>
      <ScrubControl />
      <PlotSection
        toggleTestId="plot-variables-toggle"
        title="Choose variables"
        detail={`${selectedCount} selected`}
        open={showVars}
        onToggle={() => setShowVars((v) => !v)}
        keepMounted
        bodyClassName="max-h-44"
      >
        <VariableTreePicker />
      </PlotSection>
      <PlotSection
        toggleTestId="plot-metrics-toggle"
        title="Response metrics"
        detail="nadir, rate of change, settling, overshoot, damping"
        open={showMetrics}
        onToggle={() => setShowMetrics((v) => !v)}
        bodyClassName="max-h-64"
      >
        <Suspense fallback={<LoadingPanel />}>
          <ResponseMetricsPanel />
        </Suspense>
      </PlotSection>
    </div>
  );
}

function PlotSection({
  toggleTestId,
  title,
  detail,
  open,
  onToggle,
  keepMounted = false,
  bodyClassName,
  children,
}: {
  toggleTestId: string;
  title: string;
  detail: string;
  open: boolean;
  onToggle: () => void;
  keepMounted?: boolean;
  bodyClassName: string;
  children: ReactNode;
}) {
  return (
    <div className="border-border shrink-0 rounded border">
      <button
        type="button"
        onClick={onToggle}
        data-testid={toggleTestId}
        aria-expanded={open}
        className={cn(
          'text-muted-foreground hover:text-foreground flex w-full items-center justify-between',
          'px-2.5 py-1.5 text-xs font-medium',
          'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
        )}
      >
        <span>
          {title} <span className="font-normal">· {detail}</span>
        </span>
        <svg
          aria-hidden="true"
          viewBox="0 0 16 16"
          width="12"
          height="12"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
          className={cn('transition-transform', open ? 'rotate-180' : '')}
        >
          <path d="M4 6l4 4 4-4" />
        </svg>
      </button>
      {open || keepMounted ? (
        <div
          className={cn(
            'border-border overflow-auto border-t',
            bodyClassName,
            open ? '' : 'hidden',
          )}
        >
          {children}
        </div>
      ) : null}
    </div>
  );
}
