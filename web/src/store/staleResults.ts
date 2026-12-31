/**
 * Which results on the page are of another case than the one that is open.
 *
 * A change of the case is taken at any time and keeps the results of the runs before it,
 * which then belong to a case that is no longer the open one. The store holds what was done
 * to the case since it was opened (`changes`), and with each result the changes the case had
 * when the result was made (`madeOn`). A result is old while the two differ, so Undo, which
 * takes the last change off, makes it current again when it brings back the same case, and
 * Redo makes a result of the changed case current again.
 *
 * The edit journal reports every change (`take`, `replace`, `cut`), a routine that ends says
 * so (`markFresh`, wired in `store/index.ts` to where each result is kept), and the Results
 * bar says it in one line over the result (`StaleResultsNote`, in the words of
 * `lib/staleWording.ts`).
 *
 * Told from the changes and not from the `state` of the topology, which a time-domain run
 * that starts afresh takes back to `pre-setup` with no change of the case, and which not
 * every engine reports.
 */
import { create } from 'zustand';
import type { JournalOp } from './editJournal';

/** The routines whose results the Results bar shows, each in a tab of its own. */
export type ResultRoutine = 'pflow' | 'tds' | 'eig' | 'cpf' | 'se';

const EVERY: readonly ResultRoutine[] = ['pflow', 'tds', 'eig', 'cpf', 'se'];

/** One change of the case that is in effect. */
export interface CaseChange {
  /** No other change has it, also after the case was opened again. */
  id: number;
  /**
   * The edit it was, which Undo can take back. Null for what Undo does not take back and
   * nothing says in words: a snapshot, a bundle, a placement, the case file read again.
   */
  edit: JournalOp | null;
}

/** What was done to the case since it was opened, oldest first. */
export type CaseChanges = readonly CaseChange[];

/** Whether the case with the changes `a` is the case with the changes `b`. */
export function sameCase(a: CaseChanges, b: CaseChanges): boolean {
  return a.length === b.length && a.every((change, i) => change.id === b[i]?.id);
}

let lastId = 0;

function change(edit: JournalOp | null): CaseChange {
  lastId += 1;
  return { id: lastId, edit };
}

/** `changes` with `op` done on it, and what Redo could put back then. */
function after(
  changes: CaseChanges,
  undone: CaseChanges,
  op: JournalOp,
  fromFile: boolean,
): { changes: CaseChanges; undone: CaseChanges } {
  switch (op.op) {
    case 'undo': {
      const at = changes.findLastIndex((c) => c.edit !== null);
      const back = changes[at];
      // One made before the page knew of it: the case is another, and which is not known.
      if (back === undefined) return { changes: [...changes, change(null)], undone };
      return { changes: changes.filter((c) => c !== back), undone: [...undone, back] };
    }
    case 'redo': {
      const forth = undone.at(-1) ?? change(null);
      return { changes: [...changes, forth], undone: undone.slice(0, -1) };
    }
    case 'reload':
      // A system that no file holds is built again with every edit made to it.
      return fromFile ? { changes: [change(null)], undone: [] } : { changes, undone };
    default:
      return { changes: [...changes, change(op)], undone: [] };
  }
}

export interface StaleResultsState {
  changes: CaseChanges;
  /** What Redo puts back, the last one first off the end. */
  undone: CaseChanges;
  /** The changes the case had when each result was made. */
  madeOn: Partial<Record<ResultRoutine, CaseChanges>>;
  /** The routines whose result is of another case than the open one. */
  stale: ReadonlySet<ResultRoutine>;
  /** An operation of the edit journal; `fromFile` is whether a file holds the case. */
  take: (op: JournalOp, fromFile: boolean) => void;
  /**
   * The case is another in a way no operation says: something was placed on it (the edits
   * before it can still be taken back), or with `whole` it was replaced.
   */
  replace: (whole: boolean) => void;
  /** Only `edits` could be put back on the case, after others were lost. */
  cut: (edits: readonly JournalOp[]) => void;
  /** A routine ran on the case as it stands. */
  markFresh: (routine: ResultRoutine) => void;
  /** Another case was opened: nothing was done to it, and it has no result. */
  reset: () => void;
}

export const useStaleResultsStore = create<StaleResultsState>((set) => {
  /** The case is what `next` makes of it: a result is old when that is not what it was made on. */
  const become = (next: { changes: CaseChanges; undone: CaseChanges }) =>
    set((s) => ({
      ...next,
      stale: new Set(
        EVERY.filter((routine) => {
          const made = s.madeOn[routine];
          return made === undefined
            ? s.stale.has(routine) || !sameCase(s.changes, next.changes)
            : !sameCase(made, next.changes);
        }),
      ),
    }));
  return {
    changes: [],
    undone: [],
    madeOn: {},
    stale: new Set(),
    take: (op, fromFile) => {
      const { changes, undone } = useStaleResultsStore.getState();
      become(after(changes, undone, op, fromFile));
    },
    replace: (whole) => {
      const { changes, undone } = useStaleResultsStore.getState();
      become({
        changes: whole ? [change(null)] : [...changes, change(null)],
        undone: whole ? [] : undone,
      });
    },
    cut: (edits) =>
      become(
        edits.reduce<{ changes: CaseChanges; undone: CaseChanges }>(
          (so, op) => after(so.changes, so.undone, op, false),
          { changes: [change(null)], undone: [] },
        ),
      ),
    markFresh: (routine) =>
      set((s) => ({
        madeOn: { ...s.madeOn, [routine]: s.changes },
        stale: s.stale.has(routine) ? new Set([...s.stale].filter((r) => r !== routine)) : s.stale,
      })),
    reset: () => set({ changes: [], undone: [], madeOn: {}, stale: new Set() }),
  };
});
