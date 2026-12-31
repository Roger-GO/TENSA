/**
 * How a load varies with the voltage, which a case holds as a record of its own (`ZIP`,
 * `FLoad`) that names the load it is of (`pq`). It is no second load: the powers are those
 * of the load it names, so the Loads table shows it on that load's row and the Inspector
 * lists it under the load. Pure.
 */
import type { TopologyEntry, TopologySummary } from '@/api/types';
import { isFiniteNumber } from '@/lib/finite';
import { groupOf } from '@/lib/modelGroups';

/** The load a voltage-dependence record is of; `null` for a load, and a record of none listed. */
export function loadOfRecord(
  record: TopologyEntry,
  loads: readonly TopologyEntry[],
): TopologyEntry | null {
  const named = record.params?.pq;
  if (groupOf(record) !== 'DynLoad' || named === undefined) return null;
  const load = loads.find(
    (other) => groupOf(other) !== 'DynLoad' && String(other.idx) === String(named),
  );
  if (load === undefined) return null;
  // A record that has a bus of its own is of a load on that bus.
  const bus = record.params?.bus;
  return bus === undefined || String(bus) === String(load.params?.bus) ? load : null;
}

/** The records of each load that has any, by the load. */
export function recordsByLoad(
  loads: readonly TopologyEntry[],
): ReadonlyMap<TopologyEntry, readonly TopologyEntry[]> {
  const found = new Map<TopologyEntry, TopologyEntry[]>();
  for (const entry of loads) {
    const load = loadOfRecord(entry, loads);
    if (load !== null) found.set(load, [...(found.get(load) ?? []), entry]);
  }
  return found;
}

/** The load `entry` is or is a record of, with every record of it; `null` where it has none. */
export function loadWithRecords(
  topology: TopologySummary,
  entry: TopologyEntry,
): { load: TopologyEntry; records: readonly TopologyEntry[] } | null {
  const load = loadOfRecord(entry, topology.loads) ?? entry;
  const records = recordsByLoad(topology.loads).get(load);
  return records === undefined ? null : { load, records };
}

const SHARES = [
  { p: 'kpp', q: 'kqp', of: 'constant power' },
  { p: 'kpi', q: 'kqi', of: 'constant current' },
  { p: 'kpz', q: 'kqz', of: 'constant impedance' },
] as const;

/** The shares of one of the two powers in words: `40% constant power, 60% constant impedance`. */
function sharesText(record: TopologyEntry, power: 'p' | 'q'): string {
  return SHARES.map((share) => ({ of: share.of, value: record.params?.[share[power]] }))
    .filter(({ value }) => isFiniteNumber(value) && value !== 0)
    .map(({ of, value }) => `${String(value)}% ${of}`)
    .join(', ');
}

/**
 * A record in a word or two, for a table (`constant power`, `mixed`), and in full. One whose
 * shares are not named (`FLoad`, which has exponents) is told by what it varies with.
 */
export function dependenceOf(record: TopologyEntry): { short: string; full: string } {
  const off = String(record.params?.u) === '0' ? ' (off)' : '';
  if (record.kind !== 'ZIP') {
    return {
      short: `voltage and frequency${off}`,
      full: `${record.kind} ${String(record.idx)}: varies with the voltage and the frequency${off}`,
    };
  }
  const whole = SHARES.find(
    (share) => record.params?.[share.p] === 100 && record.params?.[share.q] === 100,
  );
  return {
    short: `${whole?.of ?? 'mixed'}${off}`,
    full: `ZIP ${String(record.idx)}${off}. Active power: ${sharesText(record, 'p') || 'no share'}. Reactive power: ${sharesText(record, 'q') || 'no share'}.`,
  };
}
