import { openSessionAnalysis } from '@/lib/selectRoutine';

/** Open the settings of a time-domain run in the Analysis tab. */
export function openTdsPanel(): void {
  openSessionAnalysis('tds');
}
