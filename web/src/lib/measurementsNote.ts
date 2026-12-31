/**
 * The measurements of the state estimation belong to the case they were made from: the
 * session drops them with every change of it. This is said wherever the case is changed
 * (the tables, the Inspector, the Add element panel, the question before a delete) while a
 * set is there, and by the set itself, so nobody loses one by surprise. The tab says it
 * once more when they are gone (`SeSetup`).
 */
import { useAnalyzeStore } from '@/store/analyze';

/** `null` while there are no measurements to lose. */
export function useMeasurementsNote(): string | null {
  const count = useAnalyzeStore((s) => s.seMeasurementsCount);
  if (count === null || count === 0) return null;
  return `A change of the case drops the ${count} measurements of the state estimation, which are of the case as it is now.`;
}

/** What the State estimation form says once they are gone. */
export const MEASUREMENTS_DROPPED: Record<'change' | 'run', string> = {
  change:
    'The measurements were of the case before your last change and were dropped with it. Generate them again for the case as it is now.',
  run: 'The disturbances of a time-domain run came or went after them, which dropped the measurements. Generate them again.',
};
