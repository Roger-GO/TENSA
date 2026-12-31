/**
 * Start a routine from anywhere, on the engines last chosen for it: the Run menu, the
 * palette, and the line over a result that is of the case before its last change.
 *
 * The run is started by the Run button of its setup (`useRequestedRun`), after the check
 * that button makes: a routine that cannot run yet says why, in a notice, with the
 * Analysis tab opened on the reason and the way out of it.
 */
import { chosenEnginesNow, engineForOpNow, runsAsStudy } from '@/lib/chosenEngines';
import { openAnalysis } from '@/lib/selectRoutine';
import { toast } from '@/lib/toast';
import { runReadinessNow, type RunRoutine } from '@/lib/useRunReadiness';
import { useAnalysesStore } from '@/store/analyses';
import { useAnalyzeStore } from '@/store/analyze';
import { useLayoutStore } from '@/store/layout';
import { useRunModeStore } from '@/store/runMode';
import { useSessionStore } from '@/store/session';

/** What a routine is called in a sentence about it. */
export const ROUTINE_NAME: Record<RunRoutine, string> = {
  pflow: 'Power flow (PF)',
  tds: 'Time-domain simulation (TDS)',
  eig: 'Eigenvalue analysis (EIG)',
  cpf: 'Continuation power flow (CPF)',
  se: 'State estimation (SE)',
  sweep: 'Parameter sweep',
};

/** Open the Analysis tab on a routine, and run nothing. */
export function chooseRoutine(routine: RunRoutine, cpfSubMode: 'nose' | 'qv' = 'nose'): void {
  useRunModeStore.getState().setActiveRoutine(routine);
  if (routine === 'cpf') {
    useAnalyzeStore.getState().setActiveCpfSubMode(cpfSubMode);
    // The QV curve is a run not every engine with a nose curve has.
    const engine = cpfSubMode === 'qv' ? engineForOpNow('cpf', 'run_cpf_qv') : null;
    if (engine !== null) useAnalysesStore.getState().setEngines('cpf', [engine]);
  }
  if (routine !== 'sweep') openAnalysis(routine);
}

/**
 * Choose a routine and start it, or say why it cannot start; whether it was started.
 * `again` is for a result that is old: a state estimation whose measurements went with the
 * change of the case then makes them again first.
 */
export function startRoutine(routine: RunRoutine, again = false): boolean {
  chooseRoutine(routine);
  useLayoutStore.getState().showRightSidebarTab('analysis');
  const asStudy =
    routine !== 'sweep' &&
    runsAsStudy(routine, chosenEnginesNow(routine), useSessionStore.getState().engines);
  // A state estimation that is run as a study makes its measurements itself.
  const readiness = runReadinessNow(routine, again || asStudy);
  if (readiness.ready) {
    useRunModeStore.getState().requestRun(routine, again);
    return true;
  }
  toast.warning(`${ROUTINE_NAME[routine]} was not started`, {
    description: readiness.disabledReason ?? undefined,
    duration: 8000,
  });
  return false;
}
