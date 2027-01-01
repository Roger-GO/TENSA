/**
 * How the app says that a comparison of two runs covers less than was asked: one engine
 * stopped early, or has no answer at some steps of a profile. It comes before the figures,
 * in the sentence of the comparison and in the heading of its table.
 */
import type { components } from '@/api/generated';

export type Covered = components['schemas']['CoveredOut'];

const at = (value: number, unit: string) => `${Number(value.toPrecision(4))} ${unit}`;

/** The part that was compared, for the heading of a column: "up to 3.2 s", "3 of 4 steps". */
export function coveredShort(covered: Covered | null | undefined): string | null {
  if (covered == null) return null;
  if (covered.steps != null && covered.of_steps != null)
    return `${covered.steps} of ${covered.of_steps} steps`;
  return `up to ${at(covered.until, covered.unit)}`;
}

/**
 * The words before the sentence of a comparison, which goes on after them with the name of an
 * engine; empty when all that was asked was compared.
 */
export function coveredLead(
  covered: Covered | null | undefined,
  base: string,
  other: string,
): string {
  if (covered == null) return '';
  const { unit, until, asked, reference_until, comparison_until } = covered;
  if (covered.steps != null)
    return `At the ${coveredShort(covered)} that both answered${
      until < asked ? `, up to ${at(until, unit)}` : ''
    }: `;
  const early = [
    [base, reference_until],
    [other, comparison_until],
  ] as const;
  // Two runs that ended at about one time are said together.
  const together = Math.abs(reference_until - comparison_until) <= asked / 1000;
  const first = early[reference_until <= comparison_until ? 0 : 1];
  return `Up to ${at(until, unit)} of the ${at(asked, unit)} asked for, where ${
    together ? `${base} and ${other}` : first[0]
  } stopped: `;
}
