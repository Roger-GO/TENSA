/** The tolerances of a comparison as typed, and as the request carries them. */
import {
  DEFAULT_DAMPING_TOLERANCE_TEXT,
  DEFAULT_FREQ_TOLERANCE_HZ_TEXT,
  DEFAULT_MAX_MODE_DISTANCE_TEXT,
  DEFAULT_QUANTITY_TOLERANCES,
} from '@/lib/resultsDocument';

export interface ToleranceField {
  name: string;
  label: string;
  unit: string;
  text: string;
  /** Whether it is one of the request's `quantities`, or a field of its own. */
  quantity: boolean;
}

function words(name: string): string {
  const text = name.replaceAll('_', ' ');
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export const TOLERANCE_FIELDS: readonly ToleranceField[] = [
  ...Object.entries(DEFAULT_QUANTITY_TOLERANCES).map(([name, { text, unit }]) => ({
    name,
    label: words(name),
    unit,
    text,
    quantity: true,
  })),
  {
    name: 'frequency_hz',
    label: 'Mode frequency',
    unit: 'Hz',
    text: DEFAULT_FREQ_TOLERANCE_HZ_TEXT,
    quantity: false,
  },
  {
    name: 'damping_ratio',
    label: 'Damping ratio',
    unit: '',
    text: DEFAULT_DAMPING_TOLERANCE_TEXT,
    quantity: false,
  },
  {
    name: 'max_mode_distance',
    label: 'Farthest two modes are matched',
    unit: '',
    text: DEFAULT_MAX_MODE_DISTANCE_TEXT,
    quantity: false,
  },
];

export function readTolerances(texts: Readonly<Record<string, string>>): {
  values: Record<string, unknown>;
  errors: Record<string, string>;
} {
  const quantities: Record<string, number> = {};
  const values: Record<string, unknown> = {};
  const errors: Record<string, string> = {};
  for (const field of TOLERANCE_FIELDS) {
    const text = (texts[field.name] ?? '').trim();
    if (text === '') continue;
    const value = Number(text);
    if (!Number.isFinite(value) || value <= 0) errors[field.name] = 'Enter a number above 0.';
    else if (field.quantity) quantities[field.name] = value;
    else values[field.name] = value;
  }
  if (Object.keys(quantities).length > 0) values.quantities = quantities;
  return { values, errors };
}
