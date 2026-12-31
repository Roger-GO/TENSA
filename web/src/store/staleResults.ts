/**
 * Which results on the page are of the case before its last change.
 *
 * A change of the case is taken at any time and keeps the results of the runs before it,
 * which then belong to a case that is no longer the open one. The edit journal says so
 * here with every change (`markStale`), a routine that ends takes its own mark off
 * (`markFresh`, wired in `store/index.ts` to where each result is kept), and the Results
 * bar says it in one line over the result (`StaleResultsNote`).
 *
 * Told from the changes and not from the `state` of the topology, which a time-domain run
 * that starts afresh takes back to `pre-setup` with no change of the case, and which not
 * every engine reports.
 */
import { create } from 'zustand';

/** The routines whose results the Results bar shows, each in a tab of its own. */
export type ResultRoutine = 'pflow' | 'tds' | 'eig' | 'cpf' | 'se';

const EVERY: readonly ResultRoutine[] = ['pflow', 'tds', 'eig', 'cpf', 'se'];

export interface StaleResultsState {
  stale: ReadonlySet<ResultRoutine>;
  /** The case changed: whatever results there are now are of the case before. */
  markStale: () => void;
  /** A routine ran on the case as it stands. */
  markFresh: (routine: ResultRoutine) => void;
}

export const useStaleResultsStore = create<StaleResultsState>((set) => ({
  stale: new Set(),
  markStale: () => set({ stale: new Set(EVERY) }),
  markFresh: (routine) =>
    set((s) =>
      s.stale.has(routine) ? { stale: new Set([...s.stale].filter((r) => r !== routine)) } : s,
    ),
}));
