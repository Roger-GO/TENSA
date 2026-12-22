import { openSessionAnalysis } from '@/lib/selectRoutine';
import { useLayoutStore } from '@/store/layout';

/** Open the analysis setup in the right sidebar for the next power flow. */
export function openPflowPanel(): void {
  openSessionAnalysis('pflow');
}

/** Open the power flow results, where kept power flows are compared. */
export function openPflowComparePanel(): void {
  const layout = useLayoutStore.getState();
  layout.setPflowCompareOpen(true);
  layout.showResultsTab('pf');
}
