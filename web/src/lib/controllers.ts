/**
 * What a controller is, in one of a few words.
 *
 * The `controllers` of a topology are every device that acts on another:
 * exciters, governors, stabilisers, converters and their controls,
 * measurements and time series. The Inspector, the diagram and the tables each
 * need a coarse *sub-kind* of one to pick a glyph, a chip and a heading, and
 * this module reads it off the group of the model (`Exciter`, `TurbineGov`,
 * `PSS`, `RenGen`, ...), which the server gives with every element and the
 * topology schema for every kind that can be added (`modelGroups.ts`). A model
 * is never classed by its name, so one the page has not heard of is shown as
 * what it is.
 *
 * The sub-kind says how a controller is shown, and never which parameters:
 * those come from the entry itself.
 */
import { groupOf } from '@/lib/modelGroups';

export type ControllerSubKind =
  'exciter' | 'governor' | 'pss' | 'renewable' | 'measurement' | 'profile' | 'other';

// What each group is. A group that is missing here is 'other'.
const SUB_KIND_OF_GROUP: Readonly<Record<string, ControllerSubKind>> = {
  Exciter: 'exciter',
  TurbineGov: 'governor',
  PSS: 'pss',
  RenGen: 'renewable',
  RenExciter: 'renewable',
  RenPlant: 'renewable',
  RenGovernor: 'renewable',
  RenAerodynamics: 'renewable',
  RenPitch: 'renewable',
  RenTorque: 'renewable',
  RenMechanical: 'renewable',
  DG: 'renewable',
  DGProtection: 'renewable',
  PhasorMeasurement: 'measurement',
  FreqMeasurement: 'measurement',
  PLL: 'measurement',
  DataSeries: 'profile',
};

/**
 * The {@link ControllerSubKind} of a model. `group` is the group the server
 * gives with the element, or the schema with the kind; without one only the
 * common kinds are known, and any other is `'other'` (the plain glyph).
 */
export function subKindForControllerClass(
  modelClass: string,
  group?: string | null,
): ControllerSubKind {
  const known = groupOf({ kind: modelClass, group });
  return known === null ? 'other' : (SUB_KIND_OF_GROUP[known] ?? 'other');
}

export interface ControllerSummary {
  total: number;
  bySubKind: Record<ControllerSubKind, number>;
}

/**
 * Count a topology's controllers by sub-kind. Drives the dynamic-content
 * badge (Unit 24) — derived client-side from the existing `controllers`
 * bucket rather than a dedicated substrate field.
 */
export function summarizeControllers(
  controllers: readonly { kind: string; group?: string | null }[],
): ControllerSummary {
  const bySubKind: Record<ControllerSubKind, number> = {
    exciter: 0,
    governor: 0,
    pss: 0,
    renewable: 0,
    measurement: 0,
    profile: 0,
    other: 0,
  };
  for (const c of controllers) {
    bySubKind[subKindForControllerClass(c.kind, c.group)] += 1;
  }
  return { total: controllers.length, bySubKind };
}

/** Human-readable label for a sub-kind (header eyebrow, drill-down rows). */
export function controllerSubKindLabel(subKind: ControllerSubKind): string {
  switch (subKind) {
    case 'exciter':
      return 'Exciter';
    case 'governor':
      return 'Governor';
    case 'pss':
      return 'PSS';
    case 'renewable':
      return 'Renewable';
    case 'measurement':
      return 'Measurement';
    case 'profile':
      return 'Profile';
    case 'other':
      return 'Controller';
  }
}

/** What a device of a group without a sub-kind of its own is called. */
const NAME_OF_GROUP: Readonly<Record<string, string>> = {
  ACShort: 'Jumper',
  Calculation: 'System quantity',
  Collection: 'Area',
  DCLink: 'DC device',
  DCTopology: 'DC node',
  DynShaft: 'Shaft',
  Interface: 'Interface',
  Motor: 'Motor',
  OverexcitationLimiter: 'Overexcitation limiter',
  StaticACDC: 'AC/DC converter',
  SynGen: 'Machine',
  TurbineLoadController: 'Turbine load controller',
  UnderexcitationLimiter: 'Underexcitation limiter',
  VoltComp: 'Voltage compensator',
};

/** What a selected device is called: by its sub-kind, or by its group where that is `other`. */
export function deviceLabel(subKind: ControllerSubKind, group?: string | null): string {
  const named = group === null || group === undefined ? undefined : NAME_OF_GROUP[group];
  return subKind === 'other' && named !== undefined ? named : controllerSubKindLabel(subKind);
}
