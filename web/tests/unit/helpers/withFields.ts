/**
 * What the case says of each element of a topology, in TENSA's own names and units, as the
 * server adds it to `GET /topology` (`fields` of an entry). A test writes the params its
 * engine holds, and this works the case's fields out of them by the table the server
 * publishes, so a made-up topology cannot say one thing in the one and another in the other.
 */
import type { TopologyEntry, TopologySummary } from '@/api/types';
import { TOPOLOGY_SCHEMA } from './topologySchema';

/** A kind of the table for one that shares its record. */
const TABLE_OF: Record<string, string> = { PV: 'PV', Slack: 'Slack' };

function fieldsOf(entry: TopologyEntry, kind: string, base: number): TopologyEntry['fields'] {
  const found: NonNullable<TopologyEntry['fields']> = {};
  for (const meta of TOPOLOGY_SCHEMA.fields?.[kind] ?? []) {
    const value = !meta.param ? undefined : entry.params?.[meta.param];
    if (value === undefined || meta.name === 'idx' || meta.name === 'name') continue;
    if (meta.kind === 'bus_idx') continue;
    // A rating of 0 is no rating, and the case leaves it out.
    if (value === 0 && meta.name.startsWith('rate_')) continue;
    const scaled =
      typeof value === 'number' && /_(mw|mvar)$/.test(meta.name) ? value * base : value;
    found[meta.name] = typeof scaled === 'number' ? Number(scaled.toPrecision(12)) : scaled;
  }
  return found;
}

/** One answer for one topology, as a query gives it: a hook that reads it twice reads the same. */
const answered = new WeakMap<TopologySummary, TopologySummary>();

export function withFields(topology: TopologySummary): TopologySummary {
  const before = answered.get(topology);
  if (before !== undefined) return before;
  const base = topology.base_mva ?? 100;
  const of = (kind?: string) => (entry: TopologyEntry) => {
    const named = kind ?? TABLE_OF[entry.kind] ?? entry.kind;
    return entry.fields === undefined ? { ...entry, fields: fieldsOf(entry, named, base) } : entry;
  };
  const answer: TopologySummary = {
    ...topology,
    buses: topology.buses.map(of()),
    lines: topology.lines.map(of()),
    transformers: topology.transformers.map(of('Transformer')),
    generators: topology.generators.map(of()),
    loads: topology.loads.map(of()),
    shunts: topology.shunts?.map(of()),
  };
  answered.set(topology, answer);
  return answer;
}
