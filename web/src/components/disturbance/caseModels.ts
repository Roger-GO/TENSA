import type { TopologySummary } from '@/api/types';
import { entriesOf } from '@/lib/topology';

interface ModelOption {
  value: string;
  label: string;
}

/** The groups of what is counted or worked out over other devices: a timed change of one does nothing. */
const BOOKKEEPING: ReadonlySet<string> = new Set(['Collection', 'Calculation', 'DataSeries']);

/**
 * The models a disturbance form offers: the usual ones, then every other
 * model the open case has a device of, by its class name.
 */
export function withModelsOfCase(
  usual: ReadonlyArray<ModelOption>,
  topology: TopologySummary | null,
): ReadonlyArray<ModelOption> {
  if (topology === null) return usual;
  const known = new Set(usual.map((option) => option.value));
  const more = new Set<string>();
  for (const { kind, group } of entriesOf(topology)) {
    if (!known.has(kind) && !BOOKKEEPING.has(group ?? '')) more.add(kind);
  }
  if (more.size === 0) return usual;
  return [...usual, ...[...more].sort().map((kind) => ({ value: kind, label: kind }))];
}
