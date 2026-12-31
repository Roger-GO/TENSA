/**
 * What happens to the system in a time-domain run, and how the page says it.
 *
 * A disturbance belongs to the system and to no engine. It names its element by key and has
 * powers in MW and MVAr (the study document of `design/multiengine/spec.md`, section 6.4), so
 * one list goes to every engine. The words here are the ones of every place that tells one:
 * the lists, the notices, the name of a run and the events a case sets.
 */
import type { DisturbanceSpec, SetpointSpec, TopologySummary } from '@/api/types';
import { elementsByKey, type ElementBucket, type KeyedElement } from '@/lib/elementKeys';

/** How a change combines with what is there: set to, up by, down by, times, over. */
export type ChangeMethod = NonNullable<SetpointSpec['method']>;

/** What the words are read from: the elements of the case by key, and its MVA base. */
export interface DisturbedCase {
  elements: ReadonlyMap<string, KeyedElement>;
  baseMva: number | null;
}

export function disturbedCase(topology: TopologySummary | null): DisturbedCase {
  return { elements: elementsByKey(topology), baseMva: topology?.base_mva ?? null };
}

/** When it starts, in seconds. */
export function disturbanceTime(spec: DisturbanceSpec): number {
  return spec.kind === 'bus_fault' ? spec.t_on : spec.t;
}

/** The key of the element it acts on; empty while none was picked. */
export function disturbedKey(spec: DisturbanceSpec): string {
  return spec.kind === 'bus_fault' ? spec.bus : spec.target;
}

/** Whether two are one disturbance: the fields they give, and `=` is what no method means. */
export function sameDisturbance(a: DisturbanceSpec, b: DisturbanceSpec): boolean {
  const fields = (spec: DisturbanceSpec) =>
    Object.entries(spec)
      .filter(([name, value]) => value != null && !(name === 'method' && value === '='))
      .map(([name, value]) => `${name}=${String(value)}`)
      .sort()
      .join('|');
  return fields(a) === fields(b);
}

/** Taking an element that is no branch and no generator out of service, or putting it back. */
export function isSwitching(spec: DisturbanceSpec): boolean {
  return (
    spec.kind === 'set' &&
    (spec.param === 'u' || spec.param === 'in_service') &&
    (spec.method ?? '=') === '='
  );
}

const NOUNS: Partial<Record<ElementBucket, string>> = {
  Buses: 'bus',
  Lines: 'line',
  Transformers: 'transformer',
  Generators: 'generator',
  Loads: 'load',
  Shunts: 'shunt',
};

/** An element in a sentence: `line L4 (idx Line_4)`, `ESST3A 2`, `bus 7`. */
export function elementWords(key: string, { elements }: DisturbedCase, brief = false): string {
  const element = elements.get(key);
  if (element === undefined) return key === '' ? '?' : key;
  // A model on a unit (`gen:1-1/exciter`) goes by its model, and so does what has no noun.
  const noun = key.includes('/') ? undefined : NOUNS[element.bucket];
  const called =
    element.name === '' || brief ? element.idx : `${element.name} (idx ${element.idx})`;
  return `${noun ?? element.model} ${called}`;
}

/** A number without the digits a conversion adds: 12.3, 0.05. */
function figure(value: number): string {
  return Number.isFinite(value) ? String(Number(value.toPrecision(8))) : '?';
}

/** A time without trailing zeros: `1 s`, `2.55 s`. */
export function secondsText(t: number): string {
  return `${figure(Number(t.toFixed(4)))} s`;
}

export const SIGNAL_LABELS: Record<SetpointSpec['signal'], string> = {
  p_ref: 'Power reference',
  q_ref: 'Reactive power reference',
  v_ref: 'Voltage reference',
  omega_ref: 'Speed reference',
};

/** What the value of a reference is given in, and how much of it is one per unit. */
export function signalUnit(
  signal: SetpointSpec['signal'],
  method: ChangeMethod,
  baseMva: number | null,
): { unit: string; perUnit: number } {
  if (method === '*' || method === '/') return { unit: '', perUnit: 1 };
  if (baseMva !== null && signal === 'p_ref') return { unit: 'MW', perUnit: baseMva };
  if (baseMva !== null && signal === 'q_ref') return { unit: 'MVAr', perUnit: baseMva };
  return { unit: 'pu', perUnit: 1 };
}

const CHANGE: Record<ChangeMethod, string> = {
  '=': 'set to',
  '+': 'up by',
  '-': 'down by',
  '*': 'multiplied by',
  '/': 'divided by',
};

/** What it does, without when: `Fault on bus 7`, `Load 5 changed to 90 MW and 30 MVAr`. */
export function disturbanceTitle(spec: DisturbanceSpec, about: DisturbedCase): string {
  const what = elementWords(disturbedKey(spec), about);
  switch (spec.kind) {
    case 'bus_fault':
      return `Fault on ${what}`;
    case 'branch_trip':
    case 'gen_trip':
      return `Trip of ${what}`;
    case 'branch_close':
      return `Reconnection of ${what}`;
    case 'load_step': {
      const load = what.charAt(0).toUpperCase() + what.slice(1);
      return spec.p_mw === 0 && spec.q_mvar === 0
        ? `${load} disconnected`
        : `${load} changed to ${figure(spec.p_mw)} MW and ${figure(spec.q_mvar)} MVAr`;
    }
    case 'setpoint': {
      const method = spec.method ?? '=';
      const { unit, perUnit } = signalUnit(spec.signal, method, about.baseMva);
      const by = `${figure(spec.value * perUnit)} ${unit}`.trim();
      return `${SIGNAL_LABELS[spec.signal]} of ${what} ${CHANGE[method]} ${by}`;
    }
    case 'set':
      if (isSwitching(spec)) {
        return `${spec.value === 0 ? 'Trip' : 'Reconnection'} of ${what}`;
      }
      return `${spec.param === '' ? '?' : spec.param} of ${what} ${CHANGE[spec.method ?? '=']} ${figure(spec.value)}`;
  }
}

/** When it happens, as the second line of a row. */
export function disturbanceWhen(spec: DisturbanceSpec): string {
  return spec.kind === 'bus_fault'
    ? `Applied at ${secondsText(spec.t_on)}, cleared at ${secondsText(spec.t_clear)}`
    : `At ${secondsText(spec.t)}`;
}

/** Both on one line: `Trip of line 3 at 1 s`. */
export function disturbanceSummary(spec: DisturbanceSpec, about: DisturbedCase): string {
  return `${disturbanceTitle(spec, about)} at ${secondsText(disturbanceTime(spec))}`;
}

/** The few words a run is named by: `fault bus 7`, `trip line 3`. */
export function disturbanceBrief(spec: DisturbanceSpec, about: DisturbedCase): string {
  const what = elementWords(disturbedKey(spec), about, true);
  switch (spec.kind) {
    case 'bus_fault':
      return `fault ${what}`;
    case 'branch_trip':
    case 'gen_trip':
      return `trip ${what}`;
    case 'branch_close':
      return `reconnect ${what}`;
    case 'load_step':
      return `${what} to ${figure(spec.p_mw)} MW`;
    case 'setpoint':
      return `${SIGNAL_LABELS[spec.signal].toLowerCase()} ${what}`;
    case 'set':
      if (isSwitching(spec)) return `${spec.value === 0 ? 'trip' : 'reconnect'} ${what}`;
      return `${spec.param} ${what}`;
  }
}

/** A device as a delete names it: its model and its idx. */
export interface DeviceRef {
  model: string;
  idx: string | number;
}

/** `elementWords` for a device named by its model and idx. */
export function deviceWords(device: DeviceRef, about: DisturbedCase): string {
  const idx = String(device.idx);
  const element = [...about.elements.values()].find(
    (one) => one.model === device.model && one.idx === idx,
  );
  return element === undefined ? `${device.model} ${idx}` : elementWords(element.key, about);
}

/** Whether `spec` acts on `device`, in a case that still has the device. */
export function actsOn(spec: DisturbanceSpec, device: DeviceRef, about: DisturbedCase): boolean {
  const element = about.elements.get(disturbedKey(spec));
  return (
    element !== undefined && element.model === device.model && element.idx === String(device.idx)
  );
}

/**
 * A fresh fault. Its reactance is the smallest of the sweep in
 * `docs/spikes/2026-05-09-xf-default-empirical.md` a fixed step got through on every case, and
 * above the one the form warns at.
 */
export function blankFault(bus = ''): DisturbanceSpec {
  return { kind: 'bus_fault', bus, t_on: 1.0, t_clear: 1.1, r_pu: 0.0, x_pu: 0.05 };
}

export function blankTrip(target = ''): DisturbanceSpec {
  return { kind: 'branch_trip', target, t: 1.0 };
}
