/**
 * The elements a disturbance can be given, under the headings the forms list them by.
 *
 * The parts of the network have a heading each and every model the open case has a device of
 * has one of its own, with what it is, so a case with a model of any name offers it. A heading
 * with nothing under it is not offered.
 */
import type { TopologyEntry, TopologySummary } from '@/api/types';
import { deviceLabel, subKindForControllerClass } from '@/lib/controllers';
import { OUT_OF_SERVICE, inServiceFirst, isInService } from '@/lib/inService';
import { midSentence } from '@/lib/midSentence';
import { groupOf, isMachine, isStaticGenerator } from '@/lib/modelGroups';
import { entriesOf } from '@/lib/topology';

export interface DisturbedElement {
  key: string;
  label: string;
  entry: TopologyEntry;
}

export interface ElementHeading {
  value: string;
  label: string;
  elements: DisturbedElement[];
}

/**
 * The groups with no heading: what is counted or worked out over other devices, of which a
 * timed change does nothing, and the buses, which have the heading of their own.
 */
const NOT_OFFERED: ReadonlySet<string> = new Set([
  'ACNode',
  'Collection',
  'Calculation',
  'DataSeries',
]);

function labelOf(entry: TopologyEntry): string {
  const idx = String(entry.idx);
  const name = String(entry.name);
  const called = name === '' || name === idx ? idx : `${name} (idx ${idx})`;
  return isInService(entry) ? called : `${called}, ${OUT_OF_SERVICE}`;
}

/** Those of `entries` that have a key, the first of each, with what is out of service last. */
function listed(
  entries: readonly TopologyEntry[] | undefined,
  keyOf = (entry: TopologyEntry) => entry.key ?? '',
): DisturbedElement[] {
  const found = new Map<string, DisturbedElement>();
  for (const entry of entries ?? []) {
    const key = keyOf(entry);
    if (key !== '' && !found.has(key)) found.set(key, { key, label: labelOf(entry), entry });
  }
  return inServiceFirst([...found.values()], (element) => isInService(element.entry));
}

/** The generating units, each by its static generator, or by its machine where it has none. */
export function unitsOf(topology: TopologySummary | null): DisturbedElement[] {
  const generators = topology?.generators ?? [];
  return listed(
    [...generators.filter(isStaticGenerator), ...generators.filter((g) => !isStaticGenerator(g))],
    (entry) => (entry.key ?? '').split('/', 1)[0] ?? '',
  );
}

const isSteadyLoad = (entry: TopologyEntry) => groupOf(entry) === 'StaticLoad';

/** The loads whose power can be changed. */
export function loadsOf(topology: TopologySummary | null): DisturbedElement[] {
  return listed(topology?.loads.filter(isSteadyLoad));
}

/** "GENSAL (synchronous machine)", "ESAC6A (exciter)". */
function modelLabel(entry: TopologyEntry): string {
  const group = groupOf(entry);
  const what = isMachine(entry)
    ? 'synchronous machine'
    : midSentence(deviceLabel(subKindForControllerClass(entry.kind, group), group));
  return `${entry.kind} (${what})`;
}

function byModel(
  topology: TopologySummary,
  keep: (entry: TopologyEntry) => boolean,
): ElementHeading[] {
  const models = new Map<string, TopologyEntry[]>();
  for (const entry of entriesOf(topology)) {
    if (NOT_OFFERED.has(groupOf(entry) ?? '') || !keep(entry)) continue;
    models.set(entry.kind, [...(models.get(entry.kind) ?? []), entry]);
  }
  return [...models]
    .map(([value, entries]) => ({
      value,
      label: modelLabel(entries[0]!),
      elements: listed(entries),
    }))
    .sort((a, b) => a.value.localeCompare(b.value));
}

/** The elements that can be taken out of service or put back: every one but a load. */
export function switchedElements(topology: TopologySummary | null): ElementHeading[] {
  if (topology === null) return [];
  const network = new Set([
    ...topology.lines,
    ...topology.transformers,
    ...(topology.shunts ?? []),
  ]);
  return [
    { value: 'lines', label: 'Line', elements: listed(topology.lines) },
    { value: 'transformers', label: 'Transformer', elements: listed(topology.transformers) },
    { value: 'generators', label: 'Generator', elements: unitsOf(topology) },
    { value: 'shunts', label: 'Shunt', elements: listed(topology.shunts) },
    ...byModel(
      topology,
      (entry) =>
        !network.has(entry) &&
        !isStaticGenerator(entry) &&
        !isMachine(entry) &&
        !isSteadyLoad(entry),
    ),
  ].filter((heading) => heading.elements.length > 0);
}

/** The elements a parameter of can change: every one but a load, which has a form of its own. */
export function parameterElements(topology: TopologySummary | null): ElementHeading[] {
  if (topology === null) return [];
  const { buses, lines, transformers } = topology;
  const shunts = topology.shunts ?? [];
  const network = new Set([...buses, ...lines, ...transformers, ...shunts]);
  return [
    { value: 'lines', label: 'Line', elements: listed(lines) },
    { value: 'transformers', label: 'Transformer', elements: listed(transformers) },
    {
      value: 'generators',
      label: 'Generator',
      elements: listed(topology.generators.filter(isStaticGenerator)),
    },
    { value: 'shunts', label: 'Shunt', elements: listed(shunts) },
    { value: 'buses', label: 'Bus', elements: listed(buses) },
    ...byModel(
      topology,
      (entry) => !network.has(entry) && !isStaticGenerator(entry) && !isSteadyLoad(entry),
    ),
  ].filter((heading) => heading.elements.length > 0);
}

/** The heading `key` is under. */
export function headingOf(
  headings: readonly ElementHeading[],
  key: string,
): ElementHeading | undefined {
  return key === ''
    ? undefined
    : headings.find((heading) => heading.elements.some((element) => element.key === key));
}
