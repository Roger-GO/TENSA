/**
 * The analyses under their groups: a search, and a list to pick one from.
 *
 * The list keeps its groups while it is searched. What was most likely meant is marked and
 * brought into view, and Enter in the search picks it.
 */
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import type { AnalysisReadiness, AnalysisRoutine } from '@/api/analysisTypes';
import { Input } from '@/components/ui/Input';
import { cn } from '@/lib/cn';
import { engineLabel } from '@/lib/engines';
import { bestMatch, canRun, groupedAnalyses, readinessText } from './options';

export function AnalysisList({
  analyses,
  picked,
  onPick,
  noBus = false,
  settings,
  className,
}: {
  analyses: readonly AnalysisReadiness[];
  picked: AnalysisRoutine;
  onPick: (routine: AnalysisRoutine) => void;
  /** Whether the system has no bus yet, which is said over the list and not in every row. */
  noBus?: boolean;
  /** The names of the settings in the way of each that has one. */
  settings: ReadonlyMap<AnalysisRoutine, readonly string[]>;
  className?: string;
}) {
  const id = useId();
  const [search, setSearch] = useState('');
  const listRef = useRef<HTMLDivElement>(null);
  const groups = useMemo(() => groupedAnalyses(analyses, search, engineLabel), [analyses, search]);
  const order = groups.flatMap((entry) => entry.analyses.map((analysis) => analysis.routine));
  // One option takes the Tab key: the picked one, or the first where it is not listed.
  const stop = order.includes(picked) ? picked : order[0];

  const best = bestMatch(
    groups.flatMap((entry) => entry.analyses),
    search,
  );
  // The best match, or with nothing searched for the one that is picked, is what the list shows.
  const inView = best?.routine ?? stop;
  useEffect(() => {
    if (inView === undefined) return;
    listRef.current
      ?.querySelector<HTMLElement>(`[data-routine="${CSS.escape(inView)}"]`)
      ?.scrollIntoView?.({ block: 'nearest' });
  }, [inView, search]);

  const focusOption = (routine: AnalysisRoutine | undefined) => {
    if (routine === undefined) return;
    listRef.current?.querySelector<HTMLElement>(`[data-routine="${CSS.escape(routine)}"]`)?.focus();
  };
  const onListKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const routine = (event.target as HTMLElement).dataset.routine;
    const at = routine === undefined ? -1 : order.indexOf(routine);
    if (at < 0) return;
    const to: Record<string, number> = {
      ArrowDown: Math.min(at + 1, order.length - 1),
      ArrowUp: Math.max(at - 1, 0),
      Home: 0,
      End: order.length - 1,
    };
    const next = to[event.key];
    if (next !== undefined) {
      event.preventDefault();
      focusOption(order[next]);
    } else if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      onPick(order[at] as AnalysisRoutine);
    }
  };

  return (
    <div className={cn('flex min-h-0 flex-col gap-2', className)}>
      <Input
        type="search"
        aria-label="Search analyses"
        data-testid="analysis-search"
        placeholder="Search analyses"
        value={search}
        onChange={setSearch}
        onKeyDown={(event) => {
          if (event.key === 'ArrowDown') {
            event.preventDefault();
            focusOption(best?.routine ?? order[0]);
          } else if (event.key === 'Enter' && best !== undefined) {
            event.preventDefault();
            onPick(best.routine);
          }
        }}
        aria-describedby={best === undefined ? undefined : `${id}-best`}
        className="h-7 shrink-0 text-xs"
      />
      {best === undefined ? null : (
        <p
          id={`${id}-best`}
          role="status"
          data-testid="analysis-best-match"
          className="text-muted-foreground -mt-1 text-[11px]"
        >
          Enter picks {best.label}.
        </p>
      )}
      <div
        ref={listRef}
        role="listbox"
        aria-label="Analyses"
        data-testid="analysis-list"
        onKeyDown={onListKeyDown}
        className="border-border min-h-0 overflow-y-auto rounded border"
      >
        {groups.map(({ group, analyses: rows }, index) => (
          <div key={group} role="group" aria-labelledby={`${id}-${index}`}>
            <div
              id={`${id}-${index}`}
              className="bg-muted text-muted-foreground sticky top-0 px-2 py-0.5 text-[11px] font-medium"
            >
              {group}
            </div>
            {rows.map((analysis) => {
              const can = canRun(analysis);
              const unset = can ? settings.get(analysis.routine) : undefined;
              return (
                <div
                  key={analysis.routine}
                  role="option"
                  aria-selected={analysis.routine === picked}
                  tabIndex={analysis.routine === stop ? 0 : -1}
                  data-routine={analysis.routine}
                  data-best={analysis === best ? 'true' : undefined}
                  data-testid={`analysis-option-${analysis.routine}`}
                  onClick={() => onPick(analysis.routine)}
                  className={cn(
                    // Clear of the heading of its group, which stays over the rows.
                    'flex cursor-pointer scroll-mt-6 items-baseline justify-between gap-2 px-2 py-1 text-xs',
                    'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none focus-visible:ring-inset',
                    analysis.routine === picked ? 'bg-primary/15' : 'hover:bg-muted/60',
                    analysis === best ? 'ring-primary ring-1 ring-inset' : '',
                  )}
                >
                  <span className="text-foreground min-w-0">{analysis.label}</span>
                  <span
                    title={unset === undefined ? undefined : `Still needs: ${unset.join(', ')}`}
                    className={cn(
                      'text-right text-[11px]',
                      can || !analysis.engines.some((entry) => entry.available)
                        ? 'text-muted-foreground shrink-0'
                        : 'text-danger',
                    )}
                  >
                    {noBus && !analysis.ready ? '' : readinessText(analysis, unset?.length)}
                  </span>
                </div>
              );
            })}
          </div>
        ))}
      </div>
      {groups.length === 0 ? (
        <p role="status" className="text-muted-foreground text-xs">
          No analysis matches.
        </p>
      ) : null}
    </div>
  );
}
