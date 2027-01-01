/**
 * The state of the open case that an answer about it is for: its file and the edits
 * made since. What is asked of the case is asked for again when this changes.
 */
import { useCaseStore, type CaseSelection } from '@/store/case';
import { useEditJournalStore } from '@/store/editJournal';

function revisionOf(selection: CaseSelection | null, edits: number): string {
  return `${selection?.primaryPath ?? ''}|${(selection?.addfiles ?? []).join('|')}|${edits}`;
}

export function useCaseRevision(): string {
  const selection = useCaseStore((s) => s.selection);
  const edits = useEditJournalStore((s) => s.revision);
  return revisionOf(selection, edits);
}

/** The same outside a render. */
export function caseRevisionNow(): string {
  return revisionOf(useCaseStore.getState().selection, useEditJournalStore.getState().revision);
}
