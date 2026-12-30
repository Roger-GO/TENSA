import type { TopologyEntry, TopologySummary } from '@/api/types';
import { deviceLabel, subKindForControllerClass } from '@/lib/controllers';
import { groupOf, isMachine } from '@/lib/modelGroups';
import { midSentence } from '@/lib/midSentence';
import { entriesOf } from '@/lib/topology';

export interface ModelOption {
  value: string;
  label: string;
}

/**
 * The groups that are not offered because the case has a device of them: what is
 * counted or worked out over other devices, of which a timed change does nothing,
 * and the buses, which a form names in its own list where it takes them.
 */
const NOT_OFFERED: ReadonlySet<string> = new Set([
  'ACNode',
  'Collection',
  'Calculation',
  'DataSeries',
]);

/** What a model of the case is, for the list: "GENSAL (synchronous machine)", "ESAC6A (exciter)". */
function optionOf(entry: TopologyEntry): ModelOption {
  const group = groupOf(entry);
  const what = isMachine(entry)
    ? 'synchronous machine'
    : midSentence(deviceLabel(subKindForControllerClass(entry.kind, group), group));
  return { value: entry.kind, label: `${entry.kind} (${what})` };
}

export interface ModelsOfCaseOptions {
  /** Which devices of the case are offered; every one of a group that is offered without it. */
  keep?: (entry: TopologyEntry) => boolean;
  /** The model of a disturbance that exists: it is listed whatever the case holds now. */
  current?: string;
}

/**
 * The models a disturbance form offers: the parts of the network (`network`),
 * then every other model the open case has a device of, each with what it is.
 * The dynamic models are the case's own, so a machine or an exciter of any name
 * is there when the case has one, and none is offered that has no device.
 */
export function withModelsOfCase(
  network: ReadonlyArray<ModelOption>,
  topology: TopologySummary | null,
  { keep, current }: ModelsOfCaseOptions = {},
): ReadonlyArray<ModelOption> {
  const known = new Set(network.map((option) => option.value));
  const more = new Map<string, ModelOption>();
  for (const entry of topology === null ? [] : entriesOf(topology)) {
    if (known.has(entry.kind) || more.has(entry.kind)) continue;
    if (NOT_OFFERED.has(groupOf(entry) ?? '') || keep?.(entry) === false) continue;
    more.set(entry.kind, optionOf(entry));
  }
  if (current !== undefined && current !== '' && !known.has(current) && !more.has(current)) {
    more.set(current, { value: current, label: current });
  }
  if (more.size === 0) return network;
  return [...network, ...[...more.values()].sort((a, b) => a.value.localeCompare(b.value))];
}
