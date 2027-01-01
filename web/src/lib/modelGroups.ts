/**
 * What a model is, by its group.
 *
 * A case can hold any model of the catalogue (some 275), so no part of the
 * page asks what a model is by its name: it asks for the group (`SynGen`,
 * `Exciter`, `TurbineGov`, `Motor`, ...). The server gives the group with every
 * element of a topology, and for every kind that can be added in `kinds` of the
 * topology schema. `groupOf` reads the first, `groupOfKind` the second.
 *
 * `GROUP_OF_COMMON_KIND` is only for a name that stands alone before the
 * schema is in: the kinds the Add element form lists first. A model it does not
 * have is then unknown, and shown as such, until the schema names it.
 *
 * Pure: the schema is an argument, so a component that reads it is drawn again
 * when it comes in.
 */
import type { TopologyEntry, TopologySchema, TopologySummary } from '@/api/types';

const GROUP_OF_COMMON_KIND: Readonly<Record<string, string>> = {
  Bus: 'ACNode',
  Line: 'ACLine',
  PV: 'StaticGen',
  Slack: 'StaticGen',
  GENROU: 'SynGen',
  GENSAL: 'SynGen',
  GENCLS: 'SynGen',
  IEEEX1: 'Exciter',
  ESDC2A: 'Exciter',
  EXST1: 'Exciter',
  SEXS: 'Exciter',
  TGOV1: 'TurbineGov',
  HYGOV: 'TurbineGov',
  IEEEG1: 'TurbineGov',
  ESD1: 'DG',
  PQ: 'StaticLoad',
  ZIP: 'DynLoad',
  Shunt: 'StaticShunt',
};

/** The group of the model called `kind`, or `null` when nothing at hand names it. */
export function groupOfKind(kind: string, schema?: TopologySchema | null): string | null {
  return schema?.kinds?.[kind]?.group ?? GROUP_OF_COMMON_KIND[kind] ?? null;
}

/** An element, or what is kept of one: its model, and its group where the server gave it. */
export interface GroupedKind {
  kind: string;
  group?: string | null;
}

/** The group of an element of a topology. */
export function groupOf(entry: GroupedKind): string | null {
  return entry.group ?? groupOfKind(entry.kind);
}

/** A synchronous machine: the half of a generator that takes part in a time-domain run. */
export function isMachine(entry: GroupedKind): boolean {
  return groupOf(entry) === 'SynGen';
}

/** A generator of the power flow, which a machine or a converter names in `gen`. */
export function isStaticGenerator(entry: GroupedKind): boolean {
  return groupOf(entry) === 'StaticGen';
}

/**
 * The motors of a case. One that stands for a load is listed with the loads
 * and one that is a model of its own with the devices the diagram does not
 * draw, so both are looked through.
 */
export function motorsOf(topology: TopologySummary | null | undefined): TopologyEntry[] {
  return [...(topology?.loads ?? []), ...(topology?.others ?? [])].filter(
    (entry) => groupOf(entry) === 'Motor',
  );
}
