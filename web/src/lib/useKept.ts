/**
 * What a person set in the results of one run: the lines a chart draws, a filter, the order of
 * a table, the engine that is looked at.
 *
 * The results are drawn in two places, the Results bar and the view over the whole window, and
 * neither stays mounted while the other shows. So the choice is kept here, by the run and the
 * name of what it is of, for as long as the run is the last one of its analysis. Outside the
 * results of a run (`KeptOfRun`) it is ordinary state of the component.
 */
import { createContext, useCallback, useContext, useState } from 'react';
import { create } from 'zustand';
import { useAnalysesStore } from '@/store/analyses';

/** The id of the run whose results are drawn inside. */
export const KeptOfRun = createContext<number | null>(null);

type Views = Readonly<Record<number, Readonly<Record<string, unknown>>>>;

export const useKeptStore = create<{ views: Views }>(() => ({ views: {} }));

function keep(run: number, name: string, value: unknown) {
  const live = Object.values(useAnalysesStore.getState().runs).map((entry) => entry?.id);
  useKeptStore.setState(({ views }) => ({
    views: {
      // What was set in a result that was replaced goes with it.
      ...Object.fromEntries(Object.entries(views).filter(([id]) => live.includes(Number(id)))),
      [run]: { ...views[run], [name]: value },
    },
  }));
}

/** `useState`, kept under `name` while the results of its run are to be seen. */
export function useKept<T>(name: string, initial: T): [T, (next: T) => void] {
  const run = useContext(KeptOfRun);
  const [own, setOwn] = useState(initial);
  const kept = useKeptStore((s) => (run === null ? undefined : s.views[run]?.[name]));
  const set = useCallback(
    (next: T) => (run === null ? setOwn(() => next) : keep(run, name, next)),
    [name, run],
  );
  if (run === null) return [own, set];
  return [kept === undefined ? initial : (kept as T), set];
}
