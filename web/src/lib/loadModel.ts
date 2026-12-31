import type { TdsLoadModel } from '@/lib/engines';

export interface LoadModelChoice {
  /** What a request sends; null sends nothing, which means the same as `as-case`. */
  value: Exclude<TdsLoadModel, 'as-case'> | null;
  label: string;
  hint: string;
}

/** What the loads can be in a time-domain run or an eigenvalue analysis, the same for every engine. */
export const LOAD_MODEL_CHOICES: readonly LoadModelChoice[] = [
  {
    value: null,
    label: 'As the case says',
    hint: 'Each load follows the shares of constant impedance, current and power the case gives it. A load with none is a constant impedance.',
  },
  {
    value: 'impedance',
    label: 'Constant impedance',
    hint: 'Every load, those with shares too.',
  },
  {
    value: 'power',
    label: 'Constant power',
    hint: 'Every load, those with shares too.',
  },
];

/** The words for a load model a result names. */
export function loadModelLabel(value: string): string {
  const asked = value === 'as-case' ? null : value;
  return LOAD_MODEL_CHOICES.find((choice) => choice.value === asked)?.label ?? value;
}
