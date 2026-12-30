/**
 * Opening a case file from the workspace: the filter that says which files are
 * cases, and the hook that loads one into the session. The sidebar's saved-cases
 * list and the palette's "Open case" page both go through it, so a case opens
 * the same way (and fails the same way) from either.
 */
import { useCallback } from 'react';
import { useLoadCase } from '@/api/queries';
import { parseWorkspacePath } from '@/api/types';
import type { SessionId, WorkspaceFile, WorkspacePath } from '@/api/types';
import { useCaseStore } from '@/store/case';
import type { CaseSelection } from '@/store/case';
import { useReloadedCaseStore } from '@/store/reloadedCase';
import { useSessionStore } from '@/store/session';
import { describeError } from '@/lib/describeError';
import { baseName, extensionOf } from '@/lib/paths';
import { sessionReady } from '@/lib/sessionReady';
import { toast } from '@/lib/toast';

type PrimaryFormat = 'xlsx' | 'raw' | 'json' | 'm' | 'veragrid';
const PRIMARY_FORMATS: ReadonlySet<PrimaryFormat> = new Set([
  'xlsx',
  'raw',
  'json',
  'm',
  'veragrid',
]);

/** True for a workspace file that is a case a session can load. */
export function isPrimaryCase(file: WorkspaceFile): file is WorkspaceFile & {
  format: PrimaryFormat;
} {
  if (!PRIMARY_FORMATS.has(file.format as PrimaryFormat)) return false;
  // Sidecar layout files (`<case>.layout.json`) are not loadable; skip.
  if (file.name.endsWith('.layout.json')) return false;
  return true;
}

/**
 * The dynamic file a `.raw` belongs with: the `.dyr` of the same name beside it, which is how
 * PSS/E keeps the two halves of a case. None for any other case, or where there is none.
 */
export function pairedDynamics(primary: string, names: readonly string[]): string[] {
  if (extensionOf(primary).toLowerCase() !== '.raw') return [];
  const pair = `${primary.slice(0, -'.raw'.length)}.dyr`.toLowerCase();
  return names.filter((name) => name.toLowerCase() === pair).slice(0, 1);
}

/** One notice at a time: a second case opened replaces the first one's. */
const OPENED_TOAST_ID = 'case-opened';

/** Counts the picks, so that one that had to wait can tell whether another came after it. */
let picks = 0;

/** Whether a case is on its way into the session, the edits a reload of the page interrupted included. */
function caseUnderWay(): boolean {
  return useCaseStore.getState().loadingPath !== null || useReloadedCaseStore.getState().reopening;
}

/** Settles once no case is on its way into the session. */
async function caseSettled(): Promise<void> {
  while (caseUnderWay()) {
    await new Promise<void>((resolve) => {
      const check = (): void => {
        if (caseUnderWay()) return;
        stopCases();
        stopReopening();
        resolve();
      };
      const stopCases = useCaseStore.subscribe(check);
      const stopReopening = useReloadedCaseStore.subscribe(check);
    });
    // The load says it has ended before what follows it (recording the case) has run.
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
}

/** Whether `selection` is `primary` opened with exactly `addfiles`. */
function isOpen(
  selection: CaseSelection | null,
  primary: WorkspacePath,
  addfiles: readonly WorkspacePath[],
): boolean {
  return (
    selection !== null &&
    selection.primaryPath === primary &&
    selection.addfiles.length === addfiles.length &&
    selection.addfiles.every((path, i) => path === addfiles[i])
  );
}

export interface OpenCase {
  /**
   * Load `fileName` (a workspace-relative path) as the session's case, with the
   * dynamic files `addfiles` (workspace-relative paths, default none).
   */
  openCase: (fileName: string, addfiles?: readonly string[]) => void;
  /** True while a load is in flight. */
  isPending: boolean;
}

/**
 * Click-through for a case row:
 *   1. Parse the workspace path (defensive: the substrate also validates `..`
 *      segments).
 *   2. Same-file no-op guard: skip the load when it is the case already open,
 *      so a click does not tear down the PF results, snapshots and disturbance
 *      log just to land back at the same case, and when that file is being
 *      opened at this moment.
 *   3. Wait for the session, for a click made before the page has one
 *      (`sessionReady`): the case reads as loading meanwhile, and of two picks
 *      the last one counts. A pick made while another case is on its way waits
 *      for that one in the same manner, because the session takes one at a
 *      time and would refuse it.
 *   4. Dispatch the load mutation and mirror the resolved selection into the
 *      case slice once it has loaded.
 *   5. Say which file was opened. A copy of the open case draws the same
 *      diagram, and the header that names the loaded case can be scrolled out
 *      of view in the list the row was clicked in, so nothing else on screen
 *      says the click took.
 *
 * The saved-cases list and the palette open a `.raw` with the `.dyr` of its name
 * (`pairedDynamics`); a recent case, or files dropped together, pass the dynamic
 * files the case was opened with, and the card of the open case has a choice of
 * another one or of none. A pair that cannot be loaded is offered without its
 * dynamic file: an engine may not have one of its models.
 */
export function useOpenCase(): OpenCase {
  const setCase = useCaseStore((s) => s.setCase);
  const loadCase = useLoadCase();

  const openCase = useCallback(
    function open(fileName: string, addfileNames: readonly string[] = []): void {
      let primary: WorkspacePath;
      let addfiles: WorkspacePath[];
      try {
        primary = parseWorkspacePath(fileName);
        addfiles = addfileNames.map(parseWorkspacePath);
      } catch (err) {
        toast.error(`Invalid workspace path: ${describeError(err)}`);
        return;
      }
      picks += 1;
      const pick = picks;
      if (!caseUnderWay() && isOpen(useCaseStore.getState().selection, primary, addfiles)) return;
      // The same file is being opened already (a second click on its row, or
      // the reopening after a reload of the page): one load of it is enough,
      // and a second would be refused by a session that is busy with the first.
      if (useCaseStore.getState().loadingPath === primary) return;
      // ``mutateAsync``, not ``mutate`` with callbacks: those only run while the
      // component that called it is mounted, and the palette's Open case page,
      // which calls this, is gone the moment it closes. The load goes on without
      // it, and what has to follow it (recording the case, saying why it failed)
      // must not depend on it.
      const load = (sessionId: SessionId): Promise<void> =>
        loadCase
          .mutateAsync({
            sessionId,
            request: { primary_path: primary, addfiles: addfiles.length > 0 ? addfiles : null },
          })
          .then(
            () => {
              setCase({ primaryPath: primary, addfiles });
              const beside = addfiles.map(baseName).join(', ');
              toast.success(`Opened ${baseName(primary)}${beside ? ` with ${beside}` : ''}`, {
                id: OPENED_TOAST_ID,
                description: 'It is the loaded case now, named at the top of the Project tab.',
              });
            },
            (err: unknown) => {
              const message = `Load failed: ${describeError(err)}`;
              if (addfiles.length === 0) {
                toast.error(message);
                return;
              }
              toast.error(message, {
                action: {
                  label: 'Open without dynamics',
                  onClick: () => open(primary, []),
                },
              });
            },
          );
      const failed = (err: unknown): void => {
        toast.error(`Could not open ${baseName(primary)}`, { description: describeError(err) });
      };
      const { sessionId, recoveryInProgress } = useSessionStore.getState();
      if (sessionId !== null && !recoveryInProgress) {
        if (!caseUnderWay()) {
          void load(sessionId);
          return;
        }
        toast.info(`${baseName(primary)} opens next`, {
          id: OPENED_TOAST_ID,
          description: 'Another case is still being opened.',
        });
        void caseSettled().then(() => {
          // Another case was picked since, or this one is open already.
          if (pick !== picks || isOpen(useCaseStore.getState().selection, primary, addfiles)) {
            toast.dismiss(OPENED_TOAST_ID);
            return;
          }
          return sessionReady().then(load, failed);
        });
        return;
      }
      const cases = useCaseStore.getState();
      cases.setLoadingPath(primary);
      /** Another case was picked while this one waited. */
      const overtaken = () => useCaseStore.getState().loadingPath !== primary;
      sessionReady().then(
        (ready) => (overtaken() ? undefined : load(ready)),
        (err: unknown) => {
          if (overtaken()) return;
          cases.setLoadingPath(null);
          failed(err);
        },
      );
    },
    [loadCase, setCase],
  );

  return { openCase, isPending: loadCase.isPending };
}
