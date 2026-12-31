/** What the disturbance forms share beside their fields: the checks, and the ways to change a value. */
import { useEffect } from 'react';
import type { ChangeMethod } from '@/lib/disturbances';

export type FormErrors = Record<string, string>;

/** Tell the dialog what is wrong, which holds its Save button. */
export function useReportErrors(
  errors: FormErrors,
  onValidityChange?: (errors: FormErrors) => void,
): void {
  useEffect(() => {
    onValidityChange?.(errors);
  }, [errors, onValidityChange]);
}

export const notANumber = (value: number) =>
  Number.isFinite(value) ? undefined : 'Enter a number';

export function timeProblem(t: number): string | undefined {
  return notANumber(t) ?? (t < 0 ? 'Must be 0 or later' : undefined);
}

/** The problems there are, without the fields that have none. */
export function problems(all: Record<string, string | undefined>): FormErrors {
  return Object.fromEntries(
    Object.entries(all).filter((entry): entry is [string, string] => entry[1] !== undefined),
  );
}

/** How a value changes what is there. */
export const METHOD_CHOICES: readonly { value: ChangeMethod; label: string }[] = [
  { value: '+', label: 'Increase by' },
  { value: '-', label: 'Decrease by' },
  { value: '=', label: 'Set to' },
  { value: '*', label: 'Multiply by' },
  { value: '/', label: 'Divide by' },
];
