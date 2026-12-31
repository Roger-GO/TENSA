/**
 * The elements of a case by key.
 *
 * A key names an element the same way in every engine (`bus:7`,
 * `branch:7-8-1`, `gen:1-1/exciter`), so it is what an analysis is asked with
 * and what its answer names. Everything in the page picks an element by its
 * idx, and this is the way from one to the other.
 */
import type { TopologyEntry, TopologySummary } from '@/api/types';
import { isInService } from '@/lib/inService';
import { subKindForControllerClass } from '@/lib/controllers';
import { __requestRouteEdit, useSldStore } from '@/store/sld';
import { useCaseStore } from '@/store/case';
import type { SelectedElement } from '@/store/case';

export interface KeyedElement {
  key: string;
  /** What a list says beside the key: the element's name, when it has one of its own. */
  name: string;
  /** The heading a list puts it under. */
  bucket: ElementBucket;
  model: string;
  idx: string;
  /** Whether a run has it: it is in service, and so are the buses it stands on. */
  inService: boolean;
  /** What the Inspector is given for it. */
  target: SelectedElement;
  /** What the diagram is given for it. */
  nodeId: string;
}

export type ElementBucket =
  | 'Buses'
  | 'Lines'
  | 'Transformers'
  | 'Generators'
  | 'Loads'
  | 'Shunts'
  | 'Controls'
  | 'Other devices';

function nodeOf(
  bucket: ElementBucket,
  entry: TopologyEntry,
): Pick<KeyedElement, 'target' | 'nodeId'> {
  const idx = String(entry.idx);
  switch (bucket) {
    case 'Buses':
      return { target: { kind: 'bus', idx }, nodeId: idx };
    case 'Lines':
      return { target: { kind: 'line', idx }, nodeId: `line-${idx}` };
    case 'Transformers':
      return { target: { kind: 'transformer', idx }, nodeId: `transformer-${idx}` };
    case 'Generators':
      return {
        target: { kind: 'generator', idx, modelClass: entry.kind },
        nodeId: `generator-${idx}`,
      };
    case 'Loads':
      return { target: { kind: 'load', idx }, nodeId: `load-${idx}` };
    case 'Shunts':
      return { target: { kind: 'shunt', idx }, nodeId: `shunt-${idx}` };
    case 'Controls':
    case 'Other devices':
      return {
        target: {
          kind: 'controller',
          subKind: subKindForControllerClass(entry.kind, entry.group),
          modelClass: entry.kind,
          idx,
        },
        nodeId: `controller-${entry.kind}-${idx}`,
      };
  }
}

/** Every element of the case that has a key, buses first. The first one with a key keeps it. */
export function elementsByKey(topology: TopologySummary | null): ReadonlyMap<string, KeyedElement> {
  const found = new Map<string, KeyedElement>();
  if (topology === null) return found;
  const buckets: [ElementBucket, readonly TopologyEntry[] | undefined][] = [
    ['Buses', topology.buses],
    ['Lines', topology.lines],
    ['Transformers', topology.transformers],
    ['Generators', topology.generators],
    ['Loads', topology.loads],
    ['Shunts', topology.shunts],
    ['Controls', topology.controllers],
    ['Other devices', topology.others],
  ];
  for (const [bucket, entries] of buckets) {
    for (const entry of entries ?? []) {
      const key = entry.key ?? null;
      if (key === null || found.has(key)) continue;
      const name = String(entry.name);
      found.set(key, {
        key,
        name: name === String(entry.idx) ? '' : name,
        bucket,
        model: entry.kind,
        idx: String(entry.idx),
        inService: isInService(entry),
        ...nodeOf(bucket, entry),
      });
    }
  }
  // A machine's key is its unit's with a role after it (`gen:1-1/machine`), and
  // a study names the unit. A case that has only the machine answers for it.
  for (const element of [...found.values()]) {
    const slash = element.key.indexOf('/');
    if (element.bucket !== 'Generators' || slash < 0) continue;
    const unit = element.key.slice(0, slash);
    if (!found.has(unit)) found.set(unit, { ...element, key: unit });
  }
  return found;
}

/** Show an element on the diagram and in the Inspector, as a row of its own table does. */
export function selectKeyedElement(element: KeyedElement): void {
  useSldStore.getState().setSelectedNodeId(element.nodeId);
  useCaseStore.getState().setSelectedElement(element.target);
  if (element.bucket === 'Lines' || element.bucket === 'Transformers') {
    __requestRouteEdit(element.idx);
  }
}

/** The heading a kind of the server's is listed under here. */
const BUCKET_OF: Readonly<Record<string, ElementBucket>> = {
  bus: 'Buses',
  line: 'Lines',
  transformer: 'Transformers',
  generator: 'Generators',
  load: 'Loads',
  shunt: 'Shunts',
};

/**
 * The elements of the kinds a field is for (`bus`, `line`, `generator`), or all where it names
 * none. A generator there is the unit, so a machine under its own key is not one.
 */
export function elementsOfKinds(
  elements: ReadonlyMap<string, KeyedElement>,
  kinds: readonly string[],
): ReadonlyMap<string, KeyedElement> {
  if (kinds.length === 0) return elements;
  const buckets = new Set(kinds.map((kind) => BUCKET_OF[kind]));
  return new Map(
    [...elements].filter(([key, element]) => buckets.has(element.bucket) && !key.includes('/')),
  );
}

/** `line, transformer or generator`; `element` where any kind will do. */
export function kindsInWords(kinds: readonly string[]): string {
  if (kinds.length === 0) return 'element';
  return kinds.length === 1
    ? kinds[0]!
    : `${kinds.slice(0, -1).join(', ')} or ${kinds[kinds.length - 1]}`;
}
