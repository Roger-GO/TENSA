/**
 * Whether going back to the file of the case (`useReloadCase`) loses anything: what was
 * added, changed or deleted since it was opened and is not in the file. A system built
 * from scratch has no file, and keeps its edits through a reload.
 */
import { useCaseStore } from '@/store/case';
import { hasEditsNotInFile, useEditJournalStore } from '@/store/editJournal';

export function useBackToFileLosesEdits(): boolean {
  const fromFile = useCaseStore((s) => s.selection !== null && s.selection.blank !== true);
  const undoable = useCaseStore((s) => s.topology?.undo != null);
  const edited = useEditJournalStore((s) => s.replaced || hasEditsNotInFile());
  return fromFile && (undoable || edited);
}
