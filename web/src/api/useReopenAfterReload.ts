/**
 * Opens the case again that a reload of the page interrupted.
 *
 * A reload gives the session back (`useSessionRelease`) and the page starts
 * with a new, empty one. What the tab had open is in its `sessionStorage`:
 * the case (`store/reloadedCase.ts`) and the edits made to it since it was
 * opened or last saved (`journalBeforeReload` in `store/editJournal.ts`). Once
 * the new session is there this hook puts both back, the way
 * `useSessionRecovery` does for a session the server lost:
 *
 * - a case file is loaded again, with the dynamic files it was opened with,
 *   and the edits are replayed onto it;
 * - a system built from scratch is a new blank system with its build
 *   replayed into it.
 *
 * The disturbances scheduled for the next run come back too (`store/disturbance.ts`).
 * The drafts of the diagram and its layout are kept by the case, in the
 * browser and beside the file, so they come back with it; the drafts of a
 * system built from scratch are kept in the tab (`store/drafts.ts`). The
 * arrangement of such a system is not: no file holds it, and it is laid
 * out afresh. The results the
 * browser kept come back on their own (`store/resultsPersistence.ts`). What
 * a reload does lose is said: edits the journal could not record (a PMU or
 * profile placement, a snapshot restore, a bundle import), and a run that
 * was under way.
 *
 * A file the workspace no longer holds, or a load the server refuses, leaves
 * the page as on a first visit, with a notice that says which case it could
 * not open. A case the user opens before the reopening has started wins: the
 * mark is answered and nothing is opened over it.
 *
 * A request that ends without an answer is no refusal, and what the tab keeps
 * is left as it is for the next reload. That is above all a second reload
 * while the case is still on its way back: the browser ends the requests of
 * the page that goes, which is no reason to give the case up
 * (`lib/pageLeaving.ts`). A server that stopped answering is told apart from
 * one that refused in the same way, and the notice then says that a reload
 * tries again.
 *
 * Mounted once from `App.tsx`, beside `useSessionRecovery`.
 */
import { useEffect, useRef } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { ProblemDetailsError } from './client';
import { useLoadCase } from './queries';
import { isBusyRefusal, RELOAD_RETRY_DELAYS_MS, retryWhileBusy } from './replayJournal';
import { recreateBlankSystem, replayEditsInto, reportReplay } from './restoreEdits';
import { parseWorkspacePath } from './types';
import type { WorkspacePath } from './types';
import { baseOf, blankSelection } from '@/lib/blankSystem';
import { describeError } from '@/lib/describeError';
import { DEFAULT_ENGINE, engineLabel } from '@/lib/engines';
import { pageIsLeaving } from '@/lib/pageLeaving';
import { baseName } from '@/lib/paths';
import { toast } from '@/lib/toast';
import { useCaseStore } from '@/store/case';
import { useDisturbanceStore } from '@/store/disturbance';
import { isWorkOp, journalBeforeReload, useEditJournalStore } from '@/store/editJournal';
import type { KeptJournal } from '@/store/editJournal';
import { isOnFile, markEngine, useReloadedCaseStore } from '@/store/reloadedCase';
import { useSessionStore } from '@/store/session';
import { useStaleResultsStore } from '@/store/staleResults';

/** What the notices of a reopening start with: why anything was opened at all. */
export const RELOADED = 'The page was reloaded.';

/**
 * What else a reload of the page keeps of a case file, said with the edits that
 * were put back: the layout is written beside the file at every move, so the
 * diagram comes back as it was arranged, and a user who has just placed things
 * should not have to look to find out.
 */
const LAYOUT_KEPT =
  'The diagram is as you arranged it: its layout saves by itself beside the case file.';

/**
 * Take a reopening that failed with `err`, and say why in the words of its
 * notice. A refusal of the server ends it: the mark is dropped, and the page is
 * as on a first visit. A request that got no answer (the connection, a timeout)
 * says nothing about the case, and neither does a session
 * that stayed busy: the page stops waiting, and the mark, the edits
 * and the drafts the tab keeps stay for the next reload.
 */
function giveUp(err: unknown): { why: string; kept: boolean } {
  if (err instanceof ProblemDetailsError && !isBusyRefusal(err)) {
    useReloadedCaseStore.getState().forget();
    return { why: describeError(err), kept: false };
  }
  useReloadedCaseStore.getState().postpone();
  return { why: `${describeError(err)}.`, kept: true };
}

/**
 * Drop the case a reload interrupted and what the tab kept for it: it was
 * open under another engine, and its edits are not replayed into this one.
 * The same `forget` path as a case that cannot be put back, plus the journal
 * (whose own `reset` drops the copy the tab keeps).
 */
function forgetOtherEngine(name: string, markEngineName: string, sessionEngineName: string): void {
  useReloadedCaseStore.getState().forget();
  useEditJournalStore.getState().reset();
  toast.error(`${name} was not reopened`, {
    description: `${RELOADED} It was open under ${engineLabel(markEngineName)}, and this session is ${engineLabel(sessionEngineName)}. Open it again from the Project tab of the left sidebar.`,
    duration: 12_000,
  });
}

/** Whether `journal` holds work that no save had written out. */
function hadUnsavedWork(journal: KeptJournal): boolean {
  return (
    journal.opaqueRevision > journal.savedRevision ||
    journal.entries.some((e) => isWorkOp(e) && e.rev > journal.savedRevision)
  );
}

export function useReopenAfterReload(): void {
  const closed = useReloadedCaseStore((s) => s.closed);
  const sessionId = useSessionStore((s) => s.sessionId);
  // The server gives this page no session, for now or for good.
  const noSession = useSessionStore((s) => s.recoveryFailed || s.startFailed !== null);
  const loadCase = useLoadCase();
  const queryClient = useQueryClient();
  const started = useRef(false);

  // Until the session is there the page says what it is about to do, where it
  // says "No case loaded" on a first visit.
  useEffect(() => {
    if (closed === null || started.current) return;
    const cases = useCaseStore.getState();
    if (cases.selection !== null) return;
    if (noSession) {
      // No server to open it on: the page says that, and not that it is loading.
      if (cases.loadingPath !== null) cases.setLoadingPath(null);
      return;
    }
    if (cases.loadingPath === null && isOnFile(closed)) cases.setLoadingPath(closed.primaryPath);
  }, [closed, noSession]);

  useEffect(() => {
    if (closed === null || sessionId === null || started.current) return;
    started.current = true;
    if (useCaseStore.getState().selection !== null) return;
    const picked = useCaseStore.getState().loadingPath;
    if (picked !== null && !(isOnFile(closed) && picked === closed.primaryPath)) {
      // The user picked another case while the page waited for its session.
      useReloadedCaseStore.getState().postpone();
      return;
    }
    // A case opened under one engine is not reopened into a session of another.
    const sessionEngine = useSessionStore.getState().engine ?? DEFAULT_ENGINE;
    const caseEngine = markEngine(closed);
    if (caseEngine !== sessionEngine) {
      useCaseStore.getState().setLoadingPath(null);
      forgetOtherEngine(
        isOnFile(closed) ? baseName(closed.primaryPath) : 'The system you were building',
        caseEngine,
        sessionEngine,
      );
      return;
    }
    const journal = journalBeforeReload();
    const entries = journal !== null && journal.replayable ? journal.entries : [];
    // What the journal could not record cannot be replayed: said once the case is open.
    const lost =
      journal !== null && !journal.replayable && (journal.replaced || hadUnsavedWork(journal));
    // Put the journal back as the tab kept it, and its edits into the session.
    const restoreEdits = async (target: string, also?: string): Promise<void> => {
      if (journal === null || entries.length === 0) return;
      const { incomplete: _, ...kept } = journal;
      useEditJournalStore.setState({ ...kept, entries: [...entries] });
      // The results made from here on are of the case with these edits.
      useStaleResultsStore.getState().cut(entries);
      const outcome = await replayEditsInto(sessionId, queryClient, entries);
      reportReplay(outcome, entries, target, RELOADED, also);
    };

    // Edit mode of an earlier version wrote controller parameters to a copy of the
    // case, which there is none of now: those changes are left out, and said once.
    const sayWhatWasLeftOut = (target: string): void => {
      if (journal?.incomplete !== true) return;
      toast.warning('Some edits could not be restored', {
        description: `${RELOADED} The controller parameters changed in Edit mode of an earlier version of TENSA are not in ${target}. Change them again in the Inspector.`,
        duration: 12_000,
      });
    };

    useReloadedCaseStore.getState().setReopening(true);
    void (async () => {
      if (!isOnFile(closed)) {
        try {
          await recreateBlankSystem(sessionId, queryClient, closed);
        } catch (err) {
          // Ended by the page going away: what the tab keeps is for the next page.
          if (pageIsLeaving()) return;
          const { why, kept } = giveUp(err);
          toast.error('The system you were building could not be opened again', {
            description: `${RELOADED} ${why}${kept ? ' Reload the page to try again.' : ''}`,
            duration: 12_000,
          });
          return;
        }
        // Opening it resets the journal (a new selection), so the edits go in after.
        useCaseStore.getState().setCase(blankSelection(baseOf(closed)));
        // The disturbances too: they are of the system before, and it comes back but for `lost`.
        if (!lost) useDisturbanceStore.getState().restoreAfterReload();
        if (lost) {
          toast.warning('The system was not rebuilt', {
            description: `${RELOADED} It held changes that cannot be replayed (a PMU or profile placement, a snapshot restore or a bundle import), so a new, empty system was started.`,
            duration: 12_000,
          });
          return;
        }
        await restoreEdits('a new blank system');
        sayWhatWasLeftOut('the new system');
        return;
      }

      const name = baseName(closed.primaryPath);
      let primary: WorkspacePath;
      let addfiles: WorkspacePath[];
      try {
        primary = parseWorkspacePath(closed.primaryPath);
        addfiles = closed.addfiles.map(parseWorkspacePath);
      } catch (err) {
        // A mark that names no file of a workspace: no reload can open it.
        useCaseStore.getState().setLoadingPath(null);
        useReloadedCaseStore.getState().forget();
        toast.error(`Could not reopen ${name}`, {
          description: `${RELOADED} ${describeError(err)}. Pick a case in the Project tab of the left sidebar.`,
          duration: 12_000,
        });
        return;
      }
      try {
        await retryWhileBusy(
          () =>
            loadCase.mutateAsync({
              sessionId,
              request: { primary_path: primary, addfiles: addfiles.length > 0 ? addfiles : null },
            }),
          RELOAD_RETRY_DELAYS_MS,
        );
        useCaseStore.getState().setCase({ primaryPath: primary, addfiles });
        useDisturbanceStore.getState().restoreAfterReload();
      } catch (err) {
        // Ended by the page going away: what the tab keeps is for the next page.
        if (pageIsLeaving()) return;
        useCaseStore.getState().setLoadingPath(null);
        const { why, kept } = giveUp(err);
        toast.error(`Could not reopen ${name}`, {
          description: `${RELOADED} ${why} ${kept ? 'Reload the page to try again, or pick' : 'Pick'} a case in the Project tab of the left sidebar.`,
          duration: 12_000,
        });
        return;
      }
      if (lost) {
        toast.warning(`${name} was reopened from its file`, {
          description: `${RELOADED} Changes that cannot be replayed were made before it (a PMU or profile placement, a snapshot restore or a bundle import), so the case is as its file has it.`,
          duration: 12_000,
        });
        return;
      }
      // By name: a copy saved under another name may sit beside it, and the
      // edits went into the case that was open, not into the copy.
      await restoreEdits(name, LAYOUT_KEPT);
      sayWhatWasLeftOut(name);
    })().finally(() => useReloadedCaseStore.getState().setReopening(false));
    // ``loadCase`` is left out: the mutation object is new at every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [closed, sessionId, queryClient]);
}
