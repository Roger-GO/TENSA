/**
 * Controller classification (v3.1 Unit 18).
 *
 * The substrate's ``TopologySummary.controllers`` bucket carries dynamic
 * control devices — exciters, governors, power-system stabilisers, renewable-
 * energy controllers, measurement devices, and time-series profiles — each
 * tagged only with its ANDES model-class name (e.g. ``EXST1``, ``IEEEG1``,
 * ``REECA1``). The inspector (Unit 18), the SLD glyph (Unit 19), and the
 * attached-controllers drill-down (Unit 20) each need a coarse *sub-kind* to
 * pick an icon and to scope per-kind accordion-state persistence, so this
 * module maps a model class onto one of a small set of categories.
 *
 * The mapping is deliberately frontend-side and **cosmetic**: ``subKind`` only
 * drives the glyph + the localStorage key for accordion open-state. It does
 * NOT affect which parameters render — those come from the entry's own
 * ``params`` dict keyed by the real ``entry.kind``. A misclassification is a
 * wrong icon, never a wrong value.
 *
 * ANDES groups every model (``Exciter`` / ``TurbineGov`` / ``PSS`` /
 * ``RenGen`` / …) and the server sends that group with each topology entry, so
 * the group decides wherever the entry is at hand. The class names below are
 * for the places that know a model by its name alone (a node of the diagram, an
 * element that was added a moment ago).
 */

export type ControllerSubKind =
  'exciter' | 'governor' | 'pss' | 'renewable' | 'measurement' | 'profile' | 'other';

// Synchronous-machine AVR / exciter classes (ANDES ``Exciter`` group).
const EXCITER_CLASSES: ReadonlySet<string> = new Set([
  'IEEEX1',
  'IEEET1',
  'IEEET3',
  'EXDC2',
  'ESDC1A',
  'ESDC2A',
  'EXST1',
  'ESST1A',
  'ESST3A',
  'ESST4B',
  'ESAC1A',
  'ESAC4A',
  'ESAC5A',
  'EXAC1',
  'EXAC2',
  'EXAC4',
  'AC8B',
  'SEXS',
  'SEXSA',
]);

// Turbine-governor classes (ANDES ``TurbineGov`` group).
const GOVERNOR_CLASSES: ReadonlySet<string> = new Set([
  'TGOV1',
  'TGOV1N',
  'TGOV1DB',
  'TGOV1NDB',
  'TG2',
  'IEEEG1',
  'IEEEG1DB',
  'IEESGO',
  'GAST',
  'GAST2A',
  'HYGOV',
  'HYGOVDB',
  'HYGOV4',
]);

// Power-system-stabiliser classes (ANDES ``PSS`` group).
const PSS_CLASSES: ReadonlySet<string> = new Set(['IEEEST', 'ST2CUT', 'STAB1']);

// Measurement / frequency devices (ANDES ``Measurement`` group + PMU).
const MEASUREMENT_CLASSES: ReadonlySet<string> = new Set([
  'BusFreq',
  'BusROCOF',
  'PMU',
  'FreqMeasurement',
  'Coupling',
]);

// Renewable controllers span several ANDES groups (RenGen / RenExciter /
// RenPlant / RenTorque / RenAerodynamics / RenPitch / RenGovernor) that share
// a stable ``RE*`` / ``WT*`` naming convention, plus the distributed-
// generation devices and the protection that acts on them.
const RENEWABLE_PREFIX = /^(REG|REE|REP|REC|WT)/;
const RENEWABLE_EXACT: ReadonlySet<string> = new Set([
  'PVD1',
  'ESD1',
  'EV1',
  'EV2',
  'DGPRCT1',
  'DGPRCTExt',
]);

// What each ANDES group is. A group that is missing here is 'other'.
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
  DG: 'renewable',
  DGProtection: 'renewable',
  PhasorMeasurement: 'measurement',
  FreqMeasurement: 'measurement',
  PLL: 'measurement',
  DataSeries: 'profile',
};

/**
 * Classify an ANDES controller model class into a coarse
 * {@link ControllerSubKind}. Unknown classes fall back to ``'other'``
 * (rendered with a generic glyph). ``group`` is the ANDES group the server gives
 * with a topology entry, and decides where it is known.
 */
export function subKindForControllerClass(
  modelClass: string,
  group?: string | null,
): ControllerSubKind {
  if (group !== undefined && group !== null) return SUB_KIND_OF_GROUP[group] ?? 'other';
  if (modelClass === 'TimeSeries') return 'profile';
  if (EXCITER_CLASSES.has(modelClass)) return 'exciter';
  if (GOVERNOR_CLASSES.has(modelClass)) return 'governor';
  if (PSS_CLASSES.has(modelClass)) return 'pss';
  if (MEASUREMENT_CLASSES.has(modelClass)) return 'measurement';
  if (RENEWABLE_PREFIX.test(modelClass) || RENEWABLE_EXACT.has(modelClass)) {
    return 'renewable';
  }
  return 'other';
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
  StaticACDC: 'AC/DC converter',
  SynGen: 'Machine',
  VoltComp: 'Voltage compensator',
};

/** What a selected device is called: by its sub-kind, or by its ANDES group where that is `other`. */
export function deviceLabel(subKind: ControllerSubKind, group?: string | null): string {
  const named = group === null || group === undefined ? undefined : NAME_OF_GROUP[group];
  return subKind === 'other' && named !== undefined ? named : controllerSubKindLabel(subKind);
}
