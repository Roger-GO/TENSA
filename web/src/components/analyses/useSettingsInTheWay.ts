/** The settings each analysis still waits for, for the list of them. */
import { useMemo } from 'react';
import type { AnalysisReadiness, AnalysisRoutine } from '@/api/analysisTypes';
import { chosenEnginesFrom } from '@/lib/chosenEngines';
import { engineLabel } from '@/lib/engines';
import { EMPTY_FORM, useAnalysesStore } from '@/store/analyses';
import { useSessionStore } from '@/store/session';
import { settingsInTheWay } from './options';
import { routineSetupFor } from './routineSetups';

/**
 * The names of the settings that are in the way of each analysis that has one, on the engines
 * it is set to. A form an analysis has of its own asks for what it needs itself.
 */
export function useSettingsInTheWay(
  analyses: readonly AnalysisReadiness[] | null,
): ReadonlyMap<AnalysisRoutine, readonly string[]> {
  const engines = useSessionStore((s) => s.engines);
  const chosen = useAnalysesStore((s) => s.engines);
  const carried = useAnalysesStore((s) => s.carried);
  const answered = useAnalysesStore((s) => s.answered);
  const forms = useAnalysesStore((s) => s.forms);
  return useMemo(() => {
    const choice = { engines: chosen, carried, answered };
    return new Map(
      (analyses ?? []).flatMap((entry) => {
        const on = chosenEnginesFrom(entry.routine, entry, engines, choice);
        if (routineSetupFor(entry.routine, on, engines) !== undefined) return [];
        const typed = forms[entry.routine] ?? EMPTY_FORM;
        const names = settingsInTheWay(entry, typed, on, engineLabel);
        return names.length === 0 ? [] : [[entry.routine, names] as const];
      }),
    );
  }, [analyses, engines, chosen, carried, answered, forms]);
}
