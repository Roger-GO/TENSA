/** How far two engines' answers to a study are apart, in a sentence. */
import type { StudyComparison } from '@/api/analysisTypes';
import { coveredLead } from '@/lib/covered';

type Quantity = StudyComparison['quantities'][number];

/** Up to this part of the largest value of its quantity, a difference is the solvers' tolerance. */
const AGREES_WITHIN = 1e-3;
/** A difference this small is the rounding of a value that is zero. */
const ROUNDING = 1e-9;
/** Up to this part of the largest value, two numbers are the same in nine digits. */
const THE_SAME = 1e-9;

/** The largest difference as a part of the largest value of the quantity, 0 where they are the same. */
export function relativeDifference(entry: Pick<Quantity, 'largest' | 'scale'>): number {
  const largest = Math.abs(entry.largest);
  const part = largest / entry.scale;
  return largest <= ROUNDING || part <= THE_SAME ? 0 : part;
}

/** A part as percent, with two figures. */
function percentText(part: number): string {
  const percent = Number((part * 100).toPrecision(2));
  // Not in powers of ten, which `String` writes from a millionth down.
  return `${percent < 1e-9 ? percent : percent.toFixed(12).replace(/\.?0+$/, '')} %`;
}

/**
 * Whether the two answered all that was asked and no number, row or answer of them is apart by
 * more than the solvers' tolerance.
 */
export function agree(study: StudyComparison): boolean {
  return (
    study.covered == null &&
    study.quantities.every((entry) => relativeDifference(entry) <= AGREES_WITHIN) &&
    study.only.reference.length + study.only.other.length + study.disagreements.length === 0
  );
}

/** What came of the comparison, after how much of the study it covers when that is not all. */
export function sentence(study: StudyComparison, other: string, base: string): string {
  return coveredLead(study.covered, base, other) + outcome(study, other, base);
}

function outcome(study: StudyComparison, other: string, base: string): string {
  const relative = study.quantities.map(relativeDifference);
  const worst = Math.max(0, ...relative);
  const differing = relative.filter((part) => part > AGREES_WITHIN).length;
  const missing = study.only.reference.length + study.only.other.length;
  const apart = study.disagreements.length;
  if (worst + missing + apart === 0) return `${other} gives the same values as ${base}.`;
  const parts = [
    differing > 0
      ? `differs from ${base} in ${differing} of ${study.quantities.length} quantities by more than ${percentText(AGREES_WITHIN)} of the largest value, at most by ${percentText(worst)}`
      : worst === 0
        ? `gives the same numbers as ${base}`
        : `agrees with ${base}: no number is further apart than ${percentText(worst)} of the largest of its quantity`,
    ...(apart > 0 ? [`answers ${apart} ${apart === 1 ? 'entry' : 'entries'} differently`] : []),
    ...(missing > 0
      ? [`${missing} ${missing === 1 ? 'row is' : 'rows are'} in one of them only`]
      : []),
  ];
  return `${other} ${parts.join('; ')}.`;
}
