/**
 * What a run has of the case, for the lists an element is picked from.
 *
 * The server says it of every element (`in_service` of the topology): out of service is an
 * element that is off itself, or that stands on a bus that is. Such an element can be picked,
 * since a case can be about putting it back, but it comes after the others and is marked.
 */
import type { TopologyEntry } from '@/api/types';

export const OUT_OF_SERVICE = 'out of service';

export function isInService(entry: TopologyEntry): boolean {
  return entry.in_service !== false;
}

/** `items` with those out of service after the others, each part in the order it came. */
export function inServiceFirst(items: readonly TopologyEntry[]): TopologyEntry[];
export function inServiceFirst<Item>(items: readonly Item[], runs: (item: Item) => boolean): Item[];
export function inServiceFirst<Item>(
  items: readonly Item[],
  runs: (item: Item) => boolean = (item) => isInService(item as TopologyEntry),
): Item[] {
  return [...items.filter(runs), ...items.filter((item) => !runs(item))];
}
