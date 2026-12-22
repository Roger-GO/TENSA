import { useLayoutStore } from '@/store/layout';

/** Open the time-domain settings in the Analysis tab of the right sidebar. */
export function openTdsPanel(): void {
  useLayoutStore.getState().showRightSidebarTab('analysis');
}
