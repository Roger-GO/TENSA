/**
 * Topology lookup helpers shared by the inspector surfaces.
 *
 * `bucketFor` + `findTopologyEntry` are shared by `ElementFormFields` and
 * `RightInspector`, which keeps the controller-disambiguation rule in one
 * place. ANDES idx is model-local, so two controllers can share an idx —
 * controller selections therefore match on `(modelClass, idx)`, while static
 * elements match on `idx` alone within their bucket (review(phase5)).
 */
import type { TopologyEntry, TopologySummary } from '@/api/types';
import { subKindForControllerClass } from '@/lib/controllers';
import { groupOf, isMachine } from '@/lib/modelGroups';
import type { SelectedElement, StaticElementKind } from '@/store/case';

/** The topology bucket backing a given selected-element kind, or null. */
export function bucketFor(
  topology: TopologySummary,
  kind: SelectedElement['kind'],
): TopologyEntry[] | null {
  switch (kind) {
    case 'bus':
      return topology.buses;
    case 'line':
      return topology.lines;
    case 'transformer':
      return topology.transformers;
    case 'generator':
      return topology.generators;
    case 'load':
      return topology.loads;
    case 'shunt':
      return topology.shunts ?? [];
    case 'controller':
      return [...(topology.controllers ?? []), ...(topology.others ?? [])];
    default:
      return null;
  }
}

/**
 * What selects an element the server names by its model and idx (what depends
 * on an element that is to be deleted). The list of the topology that holds it
 * says what it is; for one the topology does not hold, its group does, and
 * `null` is one of neither.
 */
export function selectionOf(
  entry: Pick<TopologyEntry, 'kind' | 'idx' | 'group'>,
  topology: TopologySummary | null,
): SelectedElement | null {
  const idx = String(entry.idx);
  const isIt = (other: TopologyEntry): boolean =>
    other.kind === entry.kind && String(other.idx) === idx;
  const held = topology === null ? undefined : entriesOf(topology).find(isIt);
  if (topology !== null && held !== undefined) {
    const kind = STATIC_BUCKETS.find((one) => bucketFor(topology, one)?.includes(held) === true);
    if (kind !== undefined) return { kind, idx, modelClass: entry.kind };
    return {
      kind: 'controller',
      subKind: subKindForControllerClass(held.kind, held.group),
      modelClass: held.kind,
      idx,
    };
  }
  const kind = STATIC_KIND_OF_GROUP[groupOf(entry) ?? ''];
  return kind === undefined ? null : { kind, idx, modelClass: entry.kind };
}

/** The kinds of element with a list of their own in a topology. */
const STATIC_BUCKETS: readonly StaticElementKind[] = [
  'bus',
  'line',
  'transformer',
  'generator',
  'load',
  'shunt',
];

const STATIC_KIND_OF_GROUP: Readonly<Record<string, StaticElementKind>> = {
  ACNode: 'bus',
  ACLine: 'line',
  StaticGen: 'generator',
  SynGen: 'generator',
  StaticLoad: 'load',
  DynLoad: 'load',
  StaticShunt: 'shunt',
};

/**
 * The selection as the topology lists it. A transformer is a branch the case marks as one,
 * so an edit of its tap, or an undo, can move it from one list to the other with its idx kept,
 * and a branch that was just added is listed by the server's rule and not by the page's.
 */
export function settledSelection(
  selected: SelectedElement | null,
  topology: TopologySummary | null,
): SelectedElement | null {
  if (selected === null || topology === null) return selected;
  if (selected.kind !== 'line' && selected.kind !== 'transformer') return selected;
  const other = selected.kind === 'line' ? 'transformer' : 'line';
  const isIt = (entry: TopologyEntry): boolean => String(entry.idx) === selected.idx;
  if (bucketFor(topology, selected.kind)?.some(isIt) === true) return selected;
  return bucketFor(topology, other)?.some(isIt) === true ? { ...selected, kind: other } : selected;
}

/** Resolve the selected element to its `TopologyEntry`, or null if absent. */
export function findTopologyEntry(
  topology: TopologySummary,
  selected: SelectedElement,
): TopologyEntry | null {
  const bucket = bucketFor(topology, selected.kind);
  if (!bucket) return null;
  if (selected.kind === 'controller') {
    // The devices the diagram does not draw (a motor, a DC node) are selected
    // the same way. Disambiguate by (modelClass, idx): a numeric idx can be shared across
    // controller models, so matching on idx alone could alias to the wrong
    // device (e.g. an exciter vs a governor both at idx 1).
    return (
      bucket.find((e) => e.kind === selected.modelClass && String(e.idx) === selected.idx) ?? null
    );
  }
  // A selection that names its model (a row of the Machines table) finds that
  // device even where another model's device has the same idx.
  if (selected.modelClass !== undefined) {
    const exact = bucket.find(
      (e) => e.kind === selected.modelClass && String(e.idx) === selected.idx,
    );
    if (exact) return exact;
  }
  return bucket.find((e) => String(e.idx) === selected.idx) ?? null;
}

/**
 * The bus a load is on. A dynamic load (ANDES's ZIP) has none of its own: it
 * takes over the static load it names (`pq`) and is on that load's bus.
 */
export function loadBusIdx(load: TopologyEntry, loads: readonly TopologyEntry[]): string | null {
  const own = load.params?.bus;
  if (own !== undefined && own !== null && typeof own !== 'boolean') return String(own);
  const named = load.params?.pq;
  if (named === undefined || named === null) return null;
  const taken = loads.find((other) => other !== load && String(other.idx) === String(named));
  const bus = taken?.params?.bus;
  return bus === undefined || bus === null || typeof bus === 'boolean' ? null : String(bus);
}

/** Every element a topology lists, whatever its bucket. */
export function entriesOf(topology: TopologySummary): TopologyEntry[] {
  return [
    ...topology.buses,
    ...topology.lines,
    ...topology.transformers,
    ...topology.generators,
    ...topology.loads,
    ...(topology.shunts ?? []),
    ...(topology.controllers ?? []),
    ...(topology.others ?? []),
  ];
}

/** The devices of one model, in the order the case lists them. */
export function devicesOfModel(topology: TopologySummary | null, model: string): TopologyEntry[] {
  return topology === null ? [] : entriesOf(topology).filter((entry) => entry.kind === model);
}

/** The groups of the devices the diagram has no symbol for (`others` of a topology). */
const UNDRAWN_GROUPS: ReadonlySet<string> = new Set([
  'ACShort',
  'Calculation',
  'Collection',
  'DCLink',
  'DCTopology',
  'FreqMeasurement',
  'Interface',
  'Motor',
  'PLL',
  'StaticACDC',
]);

export function isUndrawnGroup(group: string | null | undefined): boolean {
  return group !== null && group !== undefined && UNDRAWN_GROUPS.has(group);
}

/** Where a device the diagram does not draw is found. */
export const UNDRAWN_TEXT =
  'The diagram does not draw it: it is in the Other models table of the System bar.';

/**
 * The devices a param that `refers_to` a group or a model can name:
 * every exciter for `Exciter`, every DC node for `Node`.
 */
export function devicesReferredTo(
  topology: TopologySummary | null,
  target: string,
): TopologyEntry[] {
  if (topology === null) return [];
  return entriesOf(topology).filter((entry) => entry.kind === target || groupOf(entry) === target);
}

/**
 * The elements `before` lists and `after` does not, each as its ANDES model and
 * idx: what the edit between the two took off the system.
 */
export function elementsGone(
  before: TopologySummary,
  after: TopologySummary,
): { model: string; idx: string | number }[] {
  const key = (entry: TopologyEntry) => `${entry.kind} ${String(entry.idx)}`;
  const left = new Set(entriesOf(after).map(key));
  return entriesOf(before)
    .filter((entry) => !left.has(key(entry)))
    .map((entry) => ({ model: entry.kind, idx: entry.idx }));
}

/**
 * Key of a generator's row in the PF result's `generator_outputs`. The power
 * flow solves the static generators (PV, Slack) only, so a dynamic machine
 * has no row of its own: it reads the one of the static generator it names in
 * `gen`. Every other generator reads the row under its own idx, as does a
 * machine that names none.
 */
export function generatorRowKey(entry: TopologyEntry): string {
  if (isMachine(entry)) {
    const gen = entry.params?.gen;
    if (gen !== undefined && typeof gen !== 'boolean') return String(gen);
  }
  return String(entry.idx);
}
