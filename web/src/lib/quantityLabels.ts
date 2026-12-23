/** The names shown for the quantities of a results document, which travel as `rotor_angle`. */
import { midSentence } from './midSentence';

const LABELS: Readonly<Record<string, string>> = {
  voltage: 'Bus voltage',
  angle: 'Bus angle',
  angle_rel: 'Relative bus angle',
  rotor_speed: 'Rotor speed',
  rotor_angle: 'Rotor angle',
  rotor_angle_rel: 'Relative rotor angle',
  p: 'P',
  q: 'Q',
  p_from: 'P from',
  q_from: 'Q from',
  p_to: 'P to',
  q_to: 'Q to',
  cost: 'Cost',
  objective: 'Cost',
  price: 'Price',
  ik: 'Short-circuit current',
  sk: 'Short-circuit power',
  ptdf: 'PTDF',
  lodf: 'LODF',
  ybus: 'Ybus',
  incidence: 'Incidence matrix',
};

/** The label of a quantity; one that has none here is shown as words. */
export function quantityLabel(name: string): string {
  const known = LABELS[name];
  if (known !== undefined) return known;
  // The part of a complex entry follows the kind of its matrix: `ybus, real`.
  const comma = name.indexOf(',');
  if (comma > 0) return `${quantityLabel(name.slice(0, comma))}${name.slice(comma)}`;
  const text = name.replaceAll('_', ' ');
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** The label inside a sentence. */
export function quantityInText(name: string): string {
  return midSentence(quantityLabel(name));
}

/** A unit for a column: a value without one, which the server sends as `1`, shows none. */
export function unitText(unit: string): string {
  return unit === '1' ? '' : unit;
}
