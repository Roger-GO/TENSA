/**
 * Edit journal slice. Remembers, in order, the edits the user has made to the
 * loaded system, so a session the substrate has lost (reaped while the tab slept,
 * or gone with a server restart) can be rebuilt instead of reloaded from the file.
 *
 * Recovery used to re-load the case file into the fresh session. That brings back a
 * file-backed case as it was on disk and nothing else: the elements and parameter
 * edits made since are gone, and a system built from scratch has no file at all.
 * The journal records every successful topology mutation (add, edit, delete, fill,
 * undo, redo, and the reloads that go back to the file), and
 * ``replayJournal`` re-sends them to the new session in the same order. Replaying
 * the operations through the same endpoints, rather than modelling their result,
 * is what keeps the rebuilt session the same as the lost one whatever the
 * substrate does with an operation.
 *
 * What it keeps small:
 *
 * - A reload on a file-backed case throws away everything before it (the substrate
 *   re-parses the file and empties its edit log), so ``compactJournal`` drops those
 *   entries instead of replaying work the substrate would undo. The reload a run asks
 *   for, which keeps the edits (``keep_edits``), changes no case and is not recorded.
 * - Past ``MAX_JOURNAL_ENTRIES`` the journal gives up and keeps only a flag.
 *
 * It keeps one entry per request, and does not fold two edits of one element into
 * one: the substrate takes back one request per undo, so an undo replayed after a
 * folded edit would take back both.
 *
 * What it cannot replay: PMU and profile placements, a snapshot restore and a bundle
 * import. They mark the journal not ``replayable``, and recovery falls back to
 * reloading the file as before (it still tells the user what was lost).
 *
 * The journal also answers "is there unsaved work": an entry newer than the last
 * save (``markSaved``, called when the system is written to the
 * workspace) counts, which the unload guard reads. Save asks a narrower question,
 * whether the open case's own file lacks an edit, which a write to some other file
 * does not settle (``fileSavedRevision``). A write over the open file also makes
 * that file the base the substrate rebuilds from (``markSavedInPlace``).
 *
 * Lifecycle: it belongs to the session and is cleared when the case selection
 * changes (a new case, a discarded one). A session recovery keeps the selection,
 * so the journal survives it for ``replayJournal`` to read. A reload of the page
 * is the other way a session is lost with its edits, and the journal answers it
 * the same way: every change is also written to the tab's ``sessionStorage``
 * (``JOURNAL_STORAGE_KEY``), and what was there when the page started
 * (``journalBeforeReload``) is what ``useReopenAfterReload`` replays onto the case
 * it opens again. The copy is the tab's, and ends with it. It is the user's edits
 * as the last answer of the substrate left them: a page that is going away writes
 * nothing more to it (``pageIsLeaving``), and a replay that broke off without an
 * answer cuts the journal for its own page only (``withoutKeeping``), so the page
 * that comes next still has them all to replay.
 */
import { create } from 'zustand';
import type { ParamValue } from '@/api/types';
import { heldAs } from '@/lib/fieldWords';
import { pageIsLeaving } from '@/lib/pageLeaving';
import { isSameSystem, useCaseStore } from './case';
import { useAnalysesStore } from './analyses';
import { useAnalyzeStore } from './analyze';
import { useStaleResultsStore } from './staleResults';

/** One recorded operation, in the terms of the endpoint that performed it. */
export type JournalOp =
  | { op: 'add'; model: string; params: Record<string, ParamValue> }
  | { op: 'edit'; model: string; idx: string; params: Record<string, ParamValue> }
  /** ``cascade``: the delete took with it what depended on the element. */
  | { op: 'delete'; model: string; idx: string; cascade?: boolean }
  /** ``POST /analyses/fill``: values on any number of elements, by key and field. */
  | { op: 'fill'; values: Record<string, Record<string, ParamValue>> }
  /** ``POST /undo-last-edit``: takes back the newest add, edit, delete or fill. */
  | { op: 'undo' }
  /** ``POST /redo-edit``: puts back what the last undo took back. */
  | { op: 'redo' }
  /** ``POST /reload``: back to the case file, or, for a system built here, without its run. */
  | { op: 'reload' };

/** An operation with the revision that recorded it. */
export type JournalEntry = JournalOp & { rev: number };

/**
 * The most operations the journal keeps. A build of the largest case in the
 * examples, element by element, is a few hundred; this leaves room for a long
 * session of edits and reloads on top.
 */
export const MAX_JOURNAL_ENTRIES = 2000;

/** Operations that are the user's own work. A reload is not: it adds nothing to lose. */
const WORK_OPS: ReadonlySet<JournalOp['op']> = new Set([
  'add',
  'edit',
  'delete',
  'fill',
  'undo',
  'redo',
]);

/** Every operation there is: what the tab kept may hold ones an earlier version had. */
const KNOWN_OPS: ReadonlySet<string> = new Set([...WORK_OPS, 'reload']);

/**
 * Drop the entries the substrate's own behaviour makes pointless to replay. Pure.
 *
 * ``fileBacked`` is whether the case came from a file (``true``) or was built
 * blank (``false``). The rules apply to the newest entry, so ``record`` runs this
 * after pushing a reload:
 *
 * - A reload on a file-backed case re-parses the file: every entry before it is
 *   gone, and so is the reload, since a fresh load is already what it would produce.
 * - A reload that follows a reload adds nothing.
 *
 * A blank system keeps its adds across a reload (the substrate replays them), so
 * only the repeated reload goes.
 */
export function compactJournal(
  entries: readonly JournalEntry[],
  fileBacked: boolean,
): JournalEntry[] {
  const last = entries[entries.length - 1];
  if (last === undefined || (fileBacked && last.op === 'reload')) return [];
  // Collapse a run of reloads into its newest.
  return entries.filter((e, i) => !(e.op === 'reload' && entries[i + 1]?.op === 'reload'));
}

/** True when ``op`` is the user's own work rather than bookkeeping. */
export function isWorkOp(op: JournalOp): boolean {
  return WORK_OPS.has(op.op);
}

/**
 * The params of the element ``idx`` of ``model`` that were changed since the
 * case was opened and still are: the ones every ``edit`` of it names that no
 * undo has taken back. Read off the journal the way the substrate keeps its two
 * stacks (an undo takes the newest add, edit or delete off, a redo puts it
 * back, a new one empties what could be redone). The Inspector marks them, so a
 * change the app made with another (the ``Vn`` that follows a device to another
 * bus) can still be seen once its notice is gone. Pure.
 */
export function editedParams(
  entries: readonly JournalEntry[],
  model: string,
  idx: string,
): string[] {
  const done: JournalEntry[] = [];
  let undone: JournalEntry[] = [];
  for (const entry of entries) {
    if (entry.op === 'add' || entry.op === 'edit' || entry.op === 'delete' || entry.op === 'fill') {
      done.push(entry);
      undone = [];
    } else if (entry.op === 'undo') {
      const back = done.pop();
      if (back !== undefined) undone.push(back);
    } else if (entry.op === 'redo') {
      const forth = undone.pop();
      if (forth !== undefined) done.push(forth);
    }
  }
  const names = new Set<string>();
  for (const entry of done) {
    if (entry.op !== 'edit' || String(entry.idx) !== idx) continue;
    if (entry.model !== model && heldAs(entry.model) !== model) continue;
    for (const name of Object.keys(entry.params)) names.add(name);
  }
  return [...names];
}

export interface EditJournalState {
  /** Recorded operations, oldest first, already compacted. */
  entries: JournalEntry[];
  /** Counts every change, so an entry's ``rev`` orders it against a save. */
  revision: number;
  /** ``revision`` when the system was last written to the workspace. */
  savedRevision: number;
  /**
   * ``revision`` when the system was last written over the open case's own file, or
   * 0 for the file as it was opened. A save under another name moves
   * ``savedRevision`` and not this.
   */
  fileSavedRevision: number;
  /**
   * False once something the journal cannot replay has happened (see the file
   * comment) or it outgrew ``MAX_JOURNAL_ENTRIES``. Recovery then reloads the file
   * instead. ``entries`` stops growing; ``opaqueRevision`` keeps the "unsaved work"
   * answer.
   */
  replayable: boolean;
  /** ``revision`` of the latest work the journal could not record, or 0. */
  opaqueRevision: number;
  /**
   * True after a snapshot restore or a bundle import replaced the system, until a
   * reload puts the open case's file back or another case is chosen. The system is
   * then not the open file plus the user's edits, so a save must not write it over
   * that file.
   */
  replaced: boolean;
  /** Record one successful operation. */
  record: (op: JournalOp) => void;
  /**
   * Note work the journal cannot replay (a PMU or profile placement): recovery
   * can no longer rebuild this session, and there is something to lose.
   */
  markOpaque: () => void;
  /**
   * Note that the system was replaced wholesale by a snapshot restore or a bundle
   * import. The old entries are meaningless, there is nothing unsaved yet, and
   * recovery cannot rebuild what the new system became.
   */
  markReplaced: () => void;
  /** The system was just written to the workspace, as another file. */
  markSaved: () => void;
  /**
   * The system was just written over the open case's own file. The file holds every
   * edit up to now, so the substrate (which empties its edit log for the same
   * reason) and a session recovery start from it: the entries are dropped as a
   * file-backed reload drops them, and replaying them onto the file would apply each
   * twice.
   */
  markSavedInPlace: () => void;
  /**
   * The system was just written to a file that is the open case from now on: as
   * ``markSavedInPlace``, and whatever the system was before, it is that file now.
   */
  markOpenedAsSaved: () => void;
  /** Keep only the entries recorded up to and including revision ``rev``. */
  truncateAfter: (rev: number) => void;
  reset: () => void;
}

const INITIAL = {
  entries: [] as JournalEntry[],
  revision: 0,
  savedRevision: 0,
  fileSavedRevision: 0,
  replayable: true,
  opaqueRevision: 0,
  replaced: false,
};

/** The case is another by now than the one the results on the page may be of. */
function followChange(): void {
  useAnalysesStore.getState().followCase();
  // The measurements of the state estimation are of the case before too, and the
  // session drops them with it.
  useAnalyzeStore.getState().dropSeMeasurements('change');
}

export const useEditJournalStore = create<EditJournalState>((set, get) => ({
  ...INITIAL,
  record: (op) => {
    const selection = useCaseStore.getState().selection;
    const fromFile = selection !== null && selection.primaryPath !== null;
    useStaleResultsStore.getState().take(op, fromFile);
    followChange();
    const state = get();
    const rev = state.revision + 1;
    // A reload is the open file again, whatever replaced the system before it.
    const replaced = op.op === 'reload' ? false : state.replaced;
    if (!state.replayable) {
      // Nothing to replay any more; keep only whether there is unsaved work.
      set({
        revision: rev,
        opaqueRevision: isWorkOp(op) ? rev : state.opaqueRevision,
        replaced,
      });
      return;
    }
    let entries = [...state.entries, { ...op, rev }];
    if (op.op === 'reload') {
      entries = compactJournal(entries, fromFile);
    }
    if (entries.length > MAX_JOURNAL_ENTRIES) {
      set({ entries: [], revision: rev, replayable: false, opaqueRevision: rev, replaced });
      return;
    }
    set({ entries, revision: rev, replaced });
  },
  markOpaque: () => {
    useStaleResultsStore.getState().replace(false);
    followChange();
    const rev = get().revision + 1;
    set({ entries: [], revision: rev, replayable: false, opaqueRevision: rev });
  },
  markReplaced: () => {
    useStaleResultsStore.getState().replace(true);
    followChange();
    const rev = get().revision + 1;
    set({
      entries: [],
      revision: rev,
      savedRevision: rev,
      replayable: false,
      opaqueRevision: 0,
      replaced: true,
    });
  },
  markSaved: () => set((s) => ({ savedRevision: s.revision })),
  markSavedInPlace: () =>
    set((s) => {
      const rev = s.revision + 1;
      return { entries: [], revision: rev, savedRevision: rev, fileSavedRevision: rev };
    }),
  markOpenedAsSaved: () => {
    get().markSavedInPlace();
    set({ replayable: true, opaqueRevision: 0, replaced: false });
  },
  truncateAfter: (rev) => {
    const held = get().entries;
    const entries = held.filter((e) => e.rev <= rev);
    set({ entries });
    if (entries.length === held.length) return;
    // The case has only these of its edits now.
    useStaleResultsStore.getState().cut(entries);
    followChange();
  },
  reset: () => {
    set({ ...INITIAL, entries: [] });
    useStaleResultsStore.getState().reset();
  },
}));

/**
 * True when the user has made changes that no save has written out and that a
 * lost session would take with it: an edit newer than the last save, or work the
 * journal could not record.
 */
export function hasUnsavedEdits(): boolean {
  return hasWorkAfter(useEditJournalStore.getState().savedRevision);
}

/**
 * True when the open case's own file lacks work the user has done: an edit newer than
 * the last write over that file, or work the journal could not record. A save under
 * another name does not count, because the open file is not what it wrote.
 */
export function hasEditsNotInFile(): boolean {
  return hasWorkAfter(useEditJournalStore.getState().fileSavedRevision);
}

function hasWorkAfter(revision: number): boolean {
  const { entries, opaqueRevision } = useEditJournalStore.getState();
  return opaqueRevision > revision || entries.some((e) => isWorkOp(e) && e.rev > revision);
}

// ---- kept across a reload of the page ----------------------------------------

export const JOURNAL_STORAGE_KEY = 'tensa:edit-journal-v1';

/** The journal as it is kept for a reload: everything of the state that is not a function. */
export type KeptJournal = Pick<
  EditJournalState,
  | 'entries'
  | 'revision'
  | 'savedRevision'
  | 'fileSavedRevision'
  | 'replayable'
  | 'opaqueRevision'
  | 'replaced'
> & {
  /**
   * True when it held operations this version does not have, which were left out: the
   * parameter edits an earlier version kept in a copy of the case.
   */
  incomplete?: boolean;
};

const isCount = (value: unknown): value is number =>
  typeof value === 'number' && Number.isInteger(value) && value >= 0;

/** What was kept reads as a journal: anything else is taken as none. */
function isKeptJournal(value: unknown): value is KeptJournal {
  if (value === null || typeof value !== 'object') return false;
  const v = value as Record<string, unknown>;
  return (
    Array.isArray(v.entries) &&
    v.entries.length <= MAX_JOURNAL_ENTRIES &&
    v.entries.every(
      (e) =>
        e !== null &&
        typeof e === 'object' &&
        typeof (e as { op?: unknown }).op === 'string' &&
        isCount((e as { rev?: unknown }).rev),
    ) &&
    isCount(v.revision) &&
    isCount(v.savedRevision) &&
    isCount(v.fileSavedRevision) &&
    isCount(v.opaqueRevision) &&
    typeof v.replayable === 'boolean' &&
    typeof v.replaced === 'boolean'
  );
}

/** Read the journal the tab kept; missing, malformed or unreadable storage reads as none. */
export function readKeptJournal(): KeptJournal | null {
  try {
    if (typeof sessionStorage === 'undefined') return null;
    const raw = sessionStorage.getItem(JOURNAL_STORAGE_KEY);
    if (raw === null) return null;
    const parsed: unknown = JSON.parse(raw);
    if (!isKeptJournal(parsed)) return null;
    const entries = parsed.entries.filter((e) => KNOWN_OPS.has(e.op));
    return entries.length === parsed.entries.length
      ? parsed
      : { ...parsed, entries, incomplete: true };
  } catch {
    return null;
  }
}

/** Keep `journal` for a reload, or nothing for one with nothing in it. Never throws. */
function writeKeptJournal(journal: KeptJournal): void {
  try {
    if (typeof sessionStorage === 'undefined') return;
    if (journal.revision === 0) sessionStorage.removeItem(JOURNAL_STORAGE_KEY);
    else sessionStorage.setItem(JOURNAL_STORAGE_KEY, JSON.stringify(journal));
  } catch {
    // Private mode, or the quota: a reload then reopens the case without its edits.
  }
}

/**
 * The journal the page that was reloaded had, read once as this module loads:
 * before the store below writes its own, empty one over it.
 */
const beforeReload = readKeptJournal();

/** The journal of the page before a reload, or `null` on a first visit. */
export function journalBeforeReload(): KeptJournal | null {
  return beforeReload;
}

/** True while a change of the journal is for this page alone (`withoutKeeping`). */
let keptAsIs = false;

/**
 * Make `change` to the journal and leave the copy the tab keeps for a reload
 * as it is.
 *
 * For what follows a request that got no answer: the page goes on with what
 * the session holds, and the edits it could not put back are still the tab's,
 * for the next reload to replay. The next change of the journal is kept as
 * usual, and with it the copy says what this page has again.
 */
export function withoutKeeping(change: () => void): void {
  keptAsIs = true;
  try {
    change();
  } finally {
    keptAsIs = false;
  }
}

useEditJournalStore.subscribe((state) => {
  // The requests of a page that is going away fail as it goes, and what
  // that leads to here (a replay cut short, a journal started over) is not
  // what the user had.
  if (keptAsIs || pageIsLeaving()) return;
  writeKeptJournal({
    entries: state.entries,
    revision: state.revision,
    savedRevision: state.savedRevision,
    fileSavedRevision: state.fileSavedRevision,
    replayable: state.replayable,
    opaqueRevision: state.opaqueRevision,
    replaced: state.replaced,
  });
});

// A different case (or none) starts a fresh journal. Wired here, not in the store
// cascade, so it holds wherever the journal is in use. A session recovery leaves the
// selection alone, so the journal outlives it.
let wiredSelection = useCaseStore.getState().selection;
useCaseStore.subscribe((state) => {
  if (state.selection !== wiredSelection) {
    const same = isSameSystem(state, wiredSelection);
    wiredSelection = state.selection;
    if (!same) useEditJournalStore.getState().reset();
  }
});
