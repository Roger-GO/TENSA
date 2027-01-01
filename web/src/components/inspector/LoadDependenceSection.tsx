import { useMemo } from 'react';
import { useCurrentTopology } from '@/api/queries';
import type { TopologyEntry } from '@/api/types';
import { cn } from '@/lib/cn';
import { dependenceOf, loadWithRecords } from '@/lib/loadDependence';
import { findTopologyEntry } from '@/lib/topology';
import { useCaseStore } from '@/store/case';
import { useSldStore } from '@/store/sld';

/**
 * Under the Properties of a selected load: the load and the record of how it varies with the
 * voltage, each one press away from the other, as the models of a generating unit are. The
 * Loads table and the diagram show the two as one load, so this is how the record is reached.
 * Nothing for a load that has none.
 */
export function LoadDependenceSection({ className }: { className?: string }) {
  const selected = useCaseStore((s) => s.selectedElement);
  const setSelectedElement = useCaseStore((s) => s.setSelectedElement);
  const setSelectedNodeId = useSldStore((s) => s.setSelectedNodeId);
  const topology = useCurrentTopology();
  const shown = useMemo(
    () => (topology && selected?.kind === 'load' ? findTopologyEntry(topology, selected) : null),
    [topology, selected],
  );
  const found = useMemo(
    () => (topology && shown ? loadWithRecords(topology, shown) : null),
    [topology, shown],
  );
  if (found === null) return null;

  const pick = (entry: TopologyEntry) => {
    setSelectedElement({ kind: 'load', idx: String(entry.idx), modelClass: entry.kind });
    // The diagram draws the load alone, and keeps it picked out for its record.
    setSelectedNodeId(`load-${String(found.load.idx)}`);
  };

  return (
    <section
      data-testid="load-dependence-section"
      aria-label="Voltage dependence"
      className={cn('flex flex-col gap-1.5', className)}
    >
      <h4 className="text-muted-foreground text-[10px] font-semibold tracking-[0.12em] uppercase">
        Voltage dependence
      </h4>
      <ul className="flex flex-col gap-1">
        {[found.load, ...found.records].map((entry) => (
          <li
            key={`${entry.kind}-${String(entry.idx)}`}
            className={entry === found.load ? undefined : 'ml-3'}
          >
            <button
              type="button"
              data-testid={`load-dependence-row-${entry.kind}-${String(entry.idx)}`}
              aria-current={entry === shown ? 'true' : undefined}
              disabled={entry === shown}
              onClick={() => pick(entry)}
              className={cn(
                'flex w-full flex-col items-start gap-0.5 rounded-[var(--radius-sm)] border px-2 py-1.5 text-left',
                entry === shown
                  ? 'bg-primary/10 border-[var(--color-ring)]'
                  : 'border-border bg-background hover:bg-muted/60',
                'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
              )}
            >
              <span className="text-foreground font-mono text-xs">
                <span className="font-semibold">{entry.kind}</span>
                <span className="text-muted-foreground"> {String(entry.idx)}</span>
              </span>
              <span className="text-muted-foreground text-xs">
                {entry === found.load ? 'The load and its powers' : dependenceOf(entry).short}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
