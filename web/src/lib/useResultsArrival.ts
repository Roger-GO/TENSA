import { useEffect } from 'react';
import { useAnalyzeStore } from '@/store/analyze';
import { useLayoutStore, type ResultsTab } from '@/store/layout';
import { isSolvedPflow, usePflowStore } from '@/store/pflow';

/**
 * Where a result shows once it is there. An eigenvalue analysis, a continuation power flow
 * and a state estimation show nowhere but in the Results bar, so the bar opens on theirs. A
 * power flow shows on the diagram: it brings its tab forward in an open bar and marks a
 * closed one, which stays closed. (A time-domain run opens its plot as it starts, see
 * `RunButton`.)
 */
export function useResultsArrival(): void {
  useEffect(() => {
    const show = (tab: ResultsTab) => useLayoutStore.getState().showResultsTab(tab);
    const stopAnalyze = useAnalyzeStore.subscribe((now, before) => {
      if (now.eigResult !== before.eigResult && now.eigResult !== null) {
        // One an engine found before, picked again, brings nothing forward.
        if (before.eigByEngine[now.eigResult.engine] !== now.eigResult) show('eig');
      }
      if (now.eigSweepResult !== before.eigSweepResult && now.eigSweepResult !== null) show('eig');
      if (now.cpfResult !== before.cpfResult && now.cpfResult !== null) show('cpf');
      if (now.seResult !== before.seResult && now.seResult !== null) show('se');
    });
    const stopPflow = usePflowStore.subscribe((now, before) => {
      if (now.lastRun === before.lastRun || now.lastRun === null) return;
      // The operating point read after a time-domain run is not a result of its own.
      if (!isSolvedPflow(now.lastRun)) return;
      if (before.byEngine[now.lastRun.engine] === now.lastRun) return;
      const layout = useLayoutStore.getState();
      layout.setActiveResultsTab('pf');
      if (layout.resultsCollapsed) layout.setDrawerHasUnreadResults(true);
    });
    return () => {
      stopAnalyze();
      stopPflow();
    };
  }, []);
}
