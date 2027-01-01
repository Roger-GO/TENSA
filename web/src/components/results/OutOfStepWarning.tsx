/**
 * Machines that lost step, said above the results of a time-domain run: when and which. One
 * line for each run on screen in which they did, with its name where there are several runs.
 */
import { resolveOverlayRuns } from '@/components/plots/overlayRuns';
import { endedOutOfStep, outOfStepText } from '@/lib/outOfStep';
import { runLabel } from '@/lib/runLabel';
import { useRunsStore } from '@/store/runs';

export interface OutOfStepLine {
  id: string;
  /** The run or the engine it is of; empty where there is one. */
  of: string;
  text: string;
}

export function OutOfStepWarning({ lines }: { lines: readonly OutOfStepLine[] }) {
  if (lines.length === 0) return null;
  return (
    <ul
      role="status"
      data-testid="out-of-step-warning"
      className="border-warning/40 bg-warning/10 text-foreground flex shrink-0 flex-col gap-1 rounded border px-2.5 py-1.5 text-xs"
    >
      {lines.map(({ id, of, text }) => (
        <li key={id}>
          {of === '' ? null : <span className="font-medium">{of}: </span>}
          {text}
        </li>
      ))}
    </ul>
  );
}

/** For the runs on the plot. */
export function PlottedRunsOutOfStep() {
  const runs = useRunsStore((s) => s.runs);
  const overlayRunIds = useRunsStore((s) => s.overlayRunIds);
  const activeRunId = useRunsStore((s) => s.activeRunId);
  const plotted = resolveOverlayRuns({ runs, overlayRunIds, activeRunId });
  return (
    <OutOfStepWarning
      lines={plotted.flatMap((run) =>
        run.outOfStep === undefined || run.outOfStep === null || run.outOfStep === 'asked'
          ? []
          : [
              {
                id: run.runId,
                of: plotted.length > 1 ? runLabel(run) : '',
                text: outOfStepText(run.outOfStep, endedOutOfStep(run)),
              },
            ],
      )}
    />
  );
}
