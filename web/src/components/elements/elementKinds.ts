import type { TopologySchema } from '@/api/types';

/**
 * The kinds of element the app can add: one list for the Add element form's
 * Kind picker and for the Components palette of the left sidebar, so the two
 * never offer different things.
 *
 * ``ELEMENT_KINDS`` are the common ones, which both show at once. The catalogue
 * has some 140 more that can be added. ``allElementKinds`` adds those, from what
 * the server says of each (``kinds`` of the topology schema: its group and a
 * line on it), so none of it is in the page's own code; both keep them out of
 * sight until their group is opened or they are searched. A model's own name is its ``value``, and
 * ``elementKindOf`` gives the entry of any of them without the schema.
 *
 * ``value`` is the UI handle (e.g., "Transformer2W"); ``submitModel`` is what
 * the substrate's ``add_element`` endpoint expects (e.g., "Line": ANDES models
 * 2W transformers as Lines).
 *
 * ``defaultParams`` is what the kind itself sets. A transformer opens at its
 * nominal ratio (``tap=1``), since any other is a voltage nobody asked for, and
 * is marked with ANDES's ``trans`` flag, which is what makes the server list
 * and draw it as a transformer, between two buses of one voltage as well.
 *
 * ``description`` is the one line the palette shows under the name: what the
 * element is, and what it needs first when it cannot stand alone. Each says
 * what the model it names is. ``keywords`` are the other words
 * a user looks for it under, which the palette's search matches beside the
 * name and the group.
 */
export type ElementKindGroup =
  | 'Network'
  | 'Transformers'
  | 'Generators'
  | 'Exciters'
  | 'Governors'
  | 'Storage'
  | 'Loads'
  | 'Shunts'
  | 'Stabilizers'
  | 'Machine parts'
  | 'Converters and plant controls'
  | 'Wind turbines'
  | 'Distributed resources'
  | 'Motors'
  | 'Measurements'
  | 'DC network'
  | 'Areas and system quantities'
  | 'Profiles'
  | 'Other models';

export interface ElementKind {
  value: string;
  label: string;
  group: ElementKindGroup;
  /** The group the other kinds of its sort are in, where a user looks for it as well. */
  alsoIn?: ElementKindGroup;
  submitModel: string;
  defaultParams?: Record<string, string | number | boolean>;
  description: string;
  keywords: readonly string[];
  /** What the server says of a model that is not a common one, which a search reads as well. */
  info?: string;
}

export const ELEMENT_KINDS: readonly ElementKind[] = [
  {
    value: 'Bus',
    label: 'Bus',
    group: 'Network',
    submitModel: 'Bus',
    description: 'A node of the network. Everything else connects to one.',
    keywords: ['node', 'busbar', 'substation'],
  },
  {
    value: 'Line',
    label: 'Line',
    group: 'Network',
    submitModel: 'Line',
    description: 'An AC line between two buses.',
    keywords: ['branch', 'transmission', 'cable', 'feeder'],
  },
  {
    value: 'Transformer2W',
    label: 'Transformer',
    group: 'Transformers',
    alsoIn: 'Network',
    submitModel: 'Line',
    defaultParams: { tap: 1, trans: 1 },
    description: 'A two-winding transformer between two buses.',
    keywords: ['trafo', 'xfmr', 'tap', 'branch', 'two-winding'],
  },
  {
    value: 'PV',
    label: 'Generator',
    group: 'Generators',
    submitModel: 'PV',
    description: 'Holds its active power and its bus voltage in the power flow.',
    keywords: ['static', 'source', 'plant', 'unit'],
  },
  {
    value: 'Slack',
    label: 'Grid or reference generator',
    group: 'Generators',
    submitModel: 'Slack',
    description: 'The reference: holds the voltage and angle of its bus and balances the system.',
    keywords: ['swing', 'reference', 'static', 'source', 'infinite'],
  },
  {
    value: 'GENROU',
    label: 'GENROU (synchronous)',
    group: 'Generators',
    submitModel: 'GENROU',
    description: 'Round-rotor machine for time-domain runs. Needs a generator on its bus.',
    keywords: ['machine', 'dynamic', 'round rotor', 'syngen', 'tds'],
  },
  {
    value: 'GENSAL',
    label: 'GENSAL (salient pole)',
    group: 'Generators',
    submitModel: 'GENSAL',
    description: 'Hydro machine for time-domain runs. Needs a generator on its bus.',
    keywords: ['machine', 'dynamic', 'salient', 'hydro', 'synchronous', 'syngen', 'tds'],
  },
  {
    value: 'GENCLS',
    label: 'GENCLS (classic)',
    group: 'Generators',
    submitModel: 'GENCLS',
    description: 'Classical machine for time-domain runs. Needs a generator on its bus.',
    keywords: ['machine', 'dynamic', 'classical', 'synchronous', 'syngen', 'tds'],
  },
  // Dynamic controllers attach to a synchronous machine of any model via
  // the ``syn`` link. They make the machine's voltage (exciters) and speed
  // (governors) regulated, so a system built from scratch is
  // not machines alone. The machine link renders as a SynIdxSelect dropdown.
  {
    value: 'IEEEX1',
    label: 'IEEEX1 exciter',
    group: 'Exciters',
    submitModel: 'IEEEX1',
    description: 'IEEE type 1 DC exciter. Regulates the voltage of a machine.',
    keywords: ['avr', 'excitation', 'voltage regulator', 'controller', 'dynamic', 'tds'],
  },
  {
    value: 'ESDC2A',
    label: 'ESDC2A exciter',
    group: 'Exciters',
    submitModel: 'ESDC2A',
    description: 'IEEE type DC2A exciter. Regulates the voltage of a machine.',
    keywords: ['avr', 'excitation', 'voltage regulator', 'controller', 'dynamic', 'tds'],
  },
  {
    value: 'EXST1',
    label: 'EXST1 exciter',
    group: 'Exciters',
    submitModel: 'EXST1',
    description: 'IEEE type ST1 static exciter. Regulates the voltage of a machine.',
    keywords: ['avr', 'excitation', 'voltage regulator', 'controller', 'dynamic', 'tds', 'static'],
  },
  {
    value: 'SEXS',
    label: 'SEXS exciter (simple)',
    group: 'Exciters',
    submitModel: 'SEXS',
    description: 'Simplified exciter. Regulates the voltage of a machine.',
    keywords: [
      'avr',
      'excitation',
      'voltage regulator',
      'controller',
      'dynamic',
      'tds',
      'simplified',
    ],
  },
  {
    value: 'TGOV1',
    label: 'TGOV1 governor',
    group: 'Governors',
    submitModel: 'TGOV1',
    description: 'Steam turbine governor. Regulates the speed of a machine.',
    keywords: ['turbine', 'steam', 'speed', 'droop', 'frequency', 'controller', 'dynamic', 'tds'],
  },
  {
    value: 'HYGOV',
    label: 'HYGOV governor',
    group: 'Governors',
    submitModel: 'HYGOV',
    description: 'Hydro turbine governor. Regulates the speed of a machine.',
    keywords: ['turbine', 'hydro', 'water', 'speed', 'droop', 'controller', 'dynamic', 'tds'],
  },
  {
    value: 'IEEEG1',
    label: 'IEEEG1 governor',
    group: 'Governors',
    submitModel: 'IEEEG1',
    description: 'IEEE type 1 steam turbine governor. Regulates the speed of a machine.',
    keywords: ['turbine', 'steam', 'speed', 'droop', 'frequency', 'controller', 'dynamic', 'tds'],
  },
  // A battery takes over a static generator on its bus (the ``gen`` link, a
  // GenIdxSelect dropdown) when a time-domain run starts. The form says what
  // its parameters mean, and opens rated on the system base (`elementHelp`).
  {
    value: 'ESD1',
    label: 'ESD1 battery',
    group: 'Storage',
    alsoIn: 'Distributed resources',
    submitModel: 'ESD1',
    description: 'Battery for time-domain runs. Needs a generator on its bus.',
    keywords: ['bess', 'energy', 'converter', 'inverter', 'dynamic', 'tds'],
  },
  {
    value: 'PQ',
    label: 'Load',
    group: 'Loads',
    submitModel: 'PQ',
    description: 'Draws a constant active and reactive power.',
    keywords: ['demand', 'consumer', 'static', 'constant power'],
  },
  {
    value: 'ZIP',
    label: 'ZIP load',
    group: 'Loads',
    submitModel: 'ZIP',
    description: 'Makes a load follow the voltage in time-domain runs. Needs that load.',
    keywords: ['demand', 'polynomial', 'impedance', 'current', 'dynamic', 'tds'],
  },
  {
    value: 'Shunt',
    label: 'Shunt',
    group: 'Shunts',
    submitModel: 'Shunt',
    description: 'A capacitor or a reactor between a bus and ground.',
    keywords: ['capacitor', 'reactor', 'compensation', 'var', 'reactive', 'bank'],
  },
];

interface GroupInfo {
  /** Where the models of the group are listed. */
  group: ElementKindGroup;
  /** The words a user looks for them under. */
  keywords: readonly string[];
  /** What one of them is, for a model the server has no line on. */
  what: string;
}

/** The groups of models (`kinds` of the topology schema), as the list has them. */
const GROUPS: Readonly<Record<string, GroupInfo>> = {
  ACNode: { group: 'Network', keywords: ['node'], what: 'A node of the AC network.' },
  ACLine: { group: 'Network', keywords: ['branch'], what: 'A branch of the AC network.' },
  ACShort: {
    group: 'Network',
    keywords: ['switch', 'breaker', 'coupler', 'branch'],
    what: 'A switch between two buses.',
  },
  Interface: {
    group: 'Network',
    keywords: ['three-phase', 'unbalanced', 'sequence'],
    what: 'An interface between two parts of the network.',
  },
  StaticGen: {
    group: 'Generators',
    keywords: ['static', 'source'],
    what: 'A generator of the power flow.',
  },
  SynGen: {
    group: 'Generators',
    keywords: ['machine', 'dynamic', 'synchronous', 'tds'],
    what: 'A synchronous machine for time-domain runs. Needs a generator on its bus.',
  },
  Exciter: {
    group: 'Exciters',
    keywords: ['avr', 'excitation', 'voltage regulator', 'controller', 'dynamic', 'tds'],
    what: 'An exciter. Regulates the voltage of a machine.',
  },
  TurbineGov: {
    group: 'Governors',
    keywords: ['turbine', 'speed', 'droop', 'frequency', 'controller', 'dynamic', 'tds'],
    what: 'A turbine and its governor. Regulates the speed of a machine.',
  },
  PSS: {
    group: 'Stabilizers',
    keywords: ['pss', 'stabiliser', 'damping', 'controller', 'dynamic', 'tds'],
    what: 'A stabilizer. Acts on the exciter of a machine.',
  },
  VoltComp: {
    group: 'Machine parts',
    keywords: ['compensator', 'controller', 'dynamic', 'tds'],
    what: 'A voltage compensator. Acts on the exciter of a machine.',
  },
  OverexcitationLimiter: {
    group: 'Machine parts',
    keywords: ['limiter', 'oel', 'excitation', 'controller', 'dynamic', 'tds'],
    what: 'Keeps the field current of a machine under its limit.',
  },
  UnderexcitationLimiter: {
    group: 'Machine parts',
    keywords: ['limiter', 'uel', 'excitation', 'controller', 'dynamic', 'tds'],
    what: 'Keeps a machine from absorbing too much reactive power.',
  },
  TurbineLoadController: {
    group: 'Machine parts',
    keywords: ['turbine', 'load controller', 'controller', 'dynamic', 'tds'],
    what: 'Holds the power a turbine is set to.',
  },
  DynShaft: {
    group: 'Machine parts',
    keywords: ['shaft', 'torsional', 'dynamic', 'tds'],
    what: 'The shaft of a machine in several masses.',
  },
  RenGen: {
    group: 'Converters and plant controls',
    keywords: ['renewable', 'inverter', 'solar', 'wind', 'ibr', 'regc', 'dynamic', 'tds'],
    what: 'The converter of a wind, solar or storage plant. Needs a generator on its bus.',
  },
  RenExciter: {
    group: 'Converters and plant controls',
    keywords: ['renewable', 'inverter', 'solar', 'wind', 'reec', 'controller', 'dynamic', 'tds'],
    what: 'The electrical control of a converter.',
  },
  RenPlant: {
    group: 'Converters and plant controls',
    keywords: ['renewable', 'solar', 'wind', 'repc', 'controller', 'dynamic', 'tds'],
    what: 'The controller of a plant of converters.',
  },
  RenGovernor: {
    group: 'Wind turbines',
    keywords: ['renewable', 'drive train', 'dynamic', 'tds'],
    what: 'The drive train of a wind turbine.',
  },
  RenAerodynamics: {
    group: 'Wind turbines',
    keywords: ['renewable', 'dynamic', 'tds'],
    what: 'The aerodynamics of a wind turbine.',
  },
  RenPitch: {
    group: 'Wind turbines',
    keywords: ['renewable', 'dynamic', 'tds'],
    what: 'The pitch control of a wind turbine.',
  },
  RenTorque: {
    group: 'Wind turbines',
    keywords: ['renewable', 'dynamic', 'tds'],
    what: 'The torque control of a wind turbine.',
  },
  RenMechanical: {
    group: 'Wind turbines',
    keywords: ['renewable', 'dynamic', 'tds'],
    what: 'A mechanical part of a wind turbine.',
  },
  DG: {
    group: 'Distributed resources',
    keywords: ['der', 'inverter', 'solar', 'pv', 'battery', 'storage', 'ev', 'dynamic', 'tds'],
    what: 'A distributed resource. Needs a generator on its bus.',
  },
  DGProtection: {
    group: 'Distributed resources',
    keywords: ['der', 'relay', 'trip', 'dynamic', 'tds'],
    what: 'The protection of a distributed resource.',
  },
  Motor: {
    group: 'Motors',
    keywords: ['induction', 'load', 'machine', 'dynamic', 'tds'],
    what: 'An induction motor.',
  },
  StaticLoad: { group: 'Loads', keywords: ['demand', 'static'], what: 'A load of the power flow.' },
  DynLoad: {
    group: 'Loads',
    keywords: ['demand', 'dynamic', 'tds'],
    what: 'Makes a load of the power flow follow the voltage or the frequency.',
  },
  StaticShunt: {
    group: 'Shunts',
    keywords: ['capacitor', 'reactor', 'compensation', 'var'],
    what: 'A capacitor or a reactor between a bus and ground.',
  },
  FreqMeasurement: {
    group: 'Measurements',
    keywords: ['frequency', 'dynamic', 'tds'],
    what: 'Measures the frequency at a bus.',
  },
  PhasorMeasurement: {
    group: 'Measurements',
    keywords: ['pmu', 'phasor', 'dynamic', 'tds'],
    what: 'Measures the voltage phasor at a bus.',
  },
  PLL: {
    group: 'Measurements',
    keywords: ['phase-locked loop', 'dynamic', 'tds'],
    what: 'Follows the angle of the voltage at a bus.',
  },
  DCTopology: {
    group: 'DC network',
    keywords: ['hvdc', 'node', 'bus'],
    what: 'A node of the DC network.',
  },
  DCLink: {
    group: 'DC network',
    keywords: ['hvdc', 'line', 'branch', 'cable'],
    what: 'An element between two DC nodes.',
  },
  StaticACDC: {
    group: 'DC network',
    keywords: ['hvdc', 'converter', 'vsc'],
    what: 'A converter between a bus and the DC network.',
  },
  Collection: {
    group: 'Areas and system quantities',
    keywords: ['zone', 'region'],
    what: 'A group of buses.',
  },
  Calculation: {
    group: 'Areas and system quantities',
    keywords: ['control error', 'center of inertia', 'coi', 'tds'],
    what: 'A quantity worked out from the whole system.',
  },
  DataSeries: {
    group: 'Profiles',
    keywords: ['time series', 'csv', 'playback', 'tds'],
    what: 'A series of values played into a device during a run.',
  },
};

/** The entry of a model the common list does not have. */
function furtherKind(model: string, modelGroup?: string, info?: string | null): ElementKind {
  const listed = modelGroup === undefined ? undefined : GROUPS[modelGroup];
  return {
    value: model,
    label: model,
    group: listed?.group ?? 'Other models',
    submitModel: model,
    description: info ?? listed?.what ?? '',
    keywords: listed?.keywords ?? [],
    ...(info ? { info } : {}),
  };
}

/**
 * The entry of the kind with this `value`: a common one, or the model of that
 * name. The palette and the picker offer models the server lists, so a name
 * that is none of them has no form, and its form says so.
 */
export function elementKindOf(value: string): ElementKind {
  return ELEMENT_KINDS.find((kind) => kind.value === value) ?? furtherKind(value);
}

/**
 * Every kind that can be added: the common ones, then the other models the
 * server has the parameters of, in its order. A model it lists in `kinds`
 * alone is one a case can hold and nobody can fill in here. The common ones alone while the schema is not in.
 */
export function allElementKinds(schema: TopologySchema | null | undefined): readonly ElementKind[] {
  const common = new Set(ELEMENT_KINDS.map((kind) => kind.submitModel));
  const further = Object.entries(schema?.kinds ?? {})
    .filter(([model]) => !common.has(model) && schema?.models[model] !== undefined)
    .map(([model, { group, info }]) => furtherKind(model, group, info));
  return further.length === 0 ? ELEMENT_KINDS : [...ELEMENT_KINDS, ...further];
}

/** One group of the list, in the order the list first names it. */
export interface ElementKindSection {
  group: ElementKindGroup;
  kinds: readonly ElementKind[];
}

/**
 * `kinds` by group, each group where the list first names it. With `everyPlace` a kind is in the
 * other group it is looked for in as well, for a list whose groups are opened one at a time.
 */
export function groupElementKinds(
  kinds: readonly ElementKind[],
  everyPlace = false,
): ElementKindSection[] {
  const sections: { group: ElementKindGroup; kinds: ElementKind[] }[] = [];
  for (const kind of kinds) {
    const section = sections.find((s) => s.group === kind.group);
    if (section === undefined) sections.push({ group: kind.group, kinds: [kind] });
    else section.kinds.push(kind);
  }
  if (everyPlace) {
    // In the order of the list there too, which has the common kinds first.
    kinds.forEach((kind, place) => {
      const other = sections.find((s) => s.group === kind.alsoIn)?.kinds;
      const next = other?.findIndex((k) => kinds.indexOf(k) > place) ?? -1;
      other?.splice(next === -1 ? other.length : next, 0, kind);
    });
  }
  return sections;
}

/**
 * The ones of `kinds` a search for `query` keeps: those that hold every word
 * typed, in the name, the model, the group or a keyword, whatever the case. An
 * empty query keeps them all. The descriptions of the common kinds are not
 * searched: most of them name a bus or a generator, so a search for "bus" would
 * keep nearly everything. What the server says of a further model is, since its
 * name alone does not say that HYGOV is a hydro turbine's.
 *
 * What is called just what was typed comes first, then what starts with it, then
 * the rest, each in the order it came.
 */
export function searchElementKinds(
  query: string,
  kinds: readonly ElementKind[] = ELEMENT_KINDS,
): readonly ElementKind[] {
  const words = query
    .toLowerCase()
    .split(/\s+/)
    .filter((word) => word !== '');
  if (words.length === 0) return kinds;
  const typed = words.join(' ');
  const rank = (kind: ElementKind) => {
    const called = [kind.label.toLowerCase(), kind.value.toLowerCase()];
    if (called.includes(typed)) return 0;
    return called.some((name) => name.startsWith(typed)) ? 1 : 2;
  };
  const found = kinds.filter((kind) => {
    const haystack = [
      kind.label,
      kind.value,
      kind.group,
      kind.alsoIn ?? '',
      ...kind.keywords,
      kind.info ?? '',
    ]
      .join('\n')
      .toLowerCase();
    return words.every((word) => haystack.includes(word));
  });
  return found.sort((a, b) => rank(a) - rank(b));
}
