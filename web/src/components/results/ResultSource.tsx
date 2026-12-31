/**
 * Which engine the result on screen is from, and where several engines have one of the same
 * case, the choice of whose is shown. The choice is one for the page: the diagram, the tables
 * and the tab of the analysis all follow it.
 */
import { useId } from 'react';
import { cn } from '@/lib/cn';
import { engineLabel } from '@/lib/engines';
import { runLabel } from '@/lib/runLabel';
import { useAnalyzeStore } from '@/store/analyze';
import { useAnimationStore } from '@/store/animation';
import { isSolvedPflow, usePflowStore } from '@/store/pflow';
import { useRunsStore } from '@/store/runs';

type SourceRoutine = 'pflow' | 'eig' | 'cpf' | 'se';

const TITLE: Record<SourceRoutine, string> = {
  pflow: 'Power flow',
  eig: 'Eigenvalues',
  cpf: 'Continuation power flow',
  se: 'State estimation',
};

/** The name of the run a power flow result is the end of; null for a power flow. */
function useEndedRun(): string | null {
  const lastRun = usePflowStore((s) => s.lastRun);
  const run = useRunsStore((s) => (lastRun === null ? undefined : s.runs[lastRun.run_id]));
  if (lastRun === null || isSolvedPflow(lastRun)) return null;
  return run === undefined ? `a time-domain run in ${engineLabel(lastRun.engine)}` : runLabel(run);
}

function useSource(routine: SourceRoutine): {
  /** Null while there is no result, or none an engine is named for. */
  engine: string | null;
  engines: readonly string[];
  show: (engine: string) => void;
} {
  const pflow = usePflowStore();
  const analyze = useAnalyzeStore();
  switch (routine) {
    case 'pflow':
      return {
        engine: pflow.lastRun?.engine ?? null,
        engines: Object.keys(pflow.byEngine),
        show: pflow.show,
      };
    case 'eig':
      return {
        engine: analyze.eigResult?.engine ?? null,
        engines: Object.keys(analyze.eigByEngine),
        show: analyze.showEig,
      };
    case 'cpf':
      return { engine: analyze.cpfResult?.engine ?? null, engines: [], show: () => undefined };
    case 'se':
      return { engine: analyze.seResult?.engine ?? null, engines: [], show: () => undefined };
  }
}

export function ResultSource({
  routine,
  titled = false,
  className,
}: {
  routine: SourceRoutine;
  /** Whether it names the analysis, where nothing around it does. */
  titled?: boolean;
  className?: string;
}) {
  const id = useId();
  const { engine, engines, show } = useSource(routine);
  const ended = useEndedRun();
  if (engine === null || engine === '') return null;
  const end = routine === 'pflow' ? ended : null;
  // The end of a run, or a result that did not converge, is none of those to pick from.
  let placeholder: string | null = null;
  if (end !== null) placeholder = 'an engine';
  else if (!engines.includes(engine)) placeholder = engineLabel(engine);
  const lead = end !== null ? `End of ${end}` : titled ? TITLE[routine] : 'Result';
  return (
    <div
      data-testid={`result-source-${routine}`}
      className={cn('text-muted-foreground flex min-w-0 items-center gap-1.5 text-xs', className)}
    >
      {engines.length <= (placeholder === null ? 1 : 0) ? (
        <span className="truncate">
          {end !== null ? lead : `${lead} from ${engineLabel(engine)}`}
        </span>
      ) : (
        <>
          <label htmlFor={id} className="truncate">
            {end !== null ? `${lead}. Show the power flow from` : `${lead} from`}
          </label>
          <select
            id={id}
            data-testid={`result-source-${routine}-pick`}
            value={placeholder === null ? engine : ''}
            onChange={(event) => show(event.target.value)}
            className="border-border bg-background text-foreground h-[22px] shrink-0 rounded border px-1 text-xs focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none"
          >
            {placeholder !== null ? (
              <option value="" disabled>
                {placeholder}
              </option>
            ) : null}
            {engines.map((name) => (
              <option key={name} value={name}>
                {engineLabel(name)}
              </option>
            ))}
          </select>
        </>
      )}
    </div>
  );
}

/** The same for what the diagram shows, which during a run is the run. */
export function DiagramSource({ className }: { className?: string }) {
  const activeRunId = useRunsStore((s) => s.activeRunId);
  const run = useRunsStore((s) => (activeRunId === null ? undefined : s.runs[activeRunId]));
  const overlaid = useAnimationStore(
    (s) => activeRunId !== null && s.busOverlayByRun[activeRunId] !== undefined,
  );
  const hasResult = usePflowStore((s) => s.lastRun !== null);
  const box = cn(
    'bg-background border-border flex h-[22px] items-center rounded border px-2 text-xs shadow-sm',
    className,
  );
  if (run !== undefined && overlaid) {
    return (
      <span data-testid="diagram-source-run" className={cn(box, 'text-muted-foreground')}>
        {runLabel(run)}
      </span>
    );
  }
  return hasResult ? <ResultSource routine="pflow" titled className={box} /> : null;
}
