/**
 * WorkspaceMenu — TopBar dropdown that groups every action that
 * mutates or persists the loaded workspace.
 *
 * Unit 9 of the v2.0 polish plan refactored this file to derive its
 * items from the shared command registry (`useCommandRegistry()`).
 * The menu and the ⌘K command palette now read from the same source —
 * adding or renaming an action in `web/src/lib/commands.ts` updates
 * both surfaces simultaneously.
 *
 * What this component still owns:
 *
 * - The local React state for the PMU placement, Profile import, Save
 *   System and Bundle Import dialogs, which the palette-dialog bridge
 *   opens. The Save System and Bundle Import dialogs are mounted here, not
 *   inside their menu item, because a Radix popover unmounts its content
 *   while closed and the palette (or Ctrl/Cmd+S) has no menu open to click.
 * - The `subscribePaletteDialog` subscription that lets the palette
 *   open those local-state dialogs without lifting their `useState`
 *   into a Zustand slice.
 *
 * Gating logic lives entirely in the command registry's `when()`
 * predicates — when those return `false`, `useCommandRegistry()`
 * filters the command out, and the menu naturally hides it. The
 * pre-Unit-9 menu rendered disabled items; the registry-driven menu
 * hides them entirely. This matches the palette's behaviour and
 * keeps the topbar tighter when no case is loaded. The exception is a
 * command that gives an `unavailableReason`, which the menu keeps,
 * greyed out with the reason under it (`useMenuCommands()`).
 */
import { useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { TopBarMenu, TopBarMenuItem, TopBarMenuSeparator } from './TopBarMenu';
import { LazyMount } from '@/components/ui/Lazy';
import { lazyNamed } from '@/lib/lazyNamed';
import { useMenuCommands, subscribePaletteDialog } from '@/lib/commands';
import { startSessionOver } from '@/api/useSessionRecovery';
import { useSessionStore } from '@/store/session';
import { useCaseStore } from '@/store/case';
import { usePflowStore } from '@/store/pflow';
import { useRunsStore } from '@/store/runs';
import { useSweepStore } from '@/store/sweep';
import { hasUnsavedEdits, useEditJournalStore } from '@/store/editJournal';
import { engineLabel } from '@/lib/engines';
import { toast } from '@/lib/toast';

const SwitchEngineConfirmDialog = lazyNamed(
  () => import('@/components/shell/SwitchEngineConfirmDialog'),
  'SwitchEngineConfirmDialog',
  'overlay',
);

const BundleImportDialog = lazyNamed(
  () => import('@/components/bundle/BundleImportDialog'),
  'BundleImportDialog',
  'overlay',
);

// The save, PMU and profile-import dialogs are separate chunks, fetched the
// first time each opens.
const SaveSystemDialog = lazyNamed(
  () => import('@/components/case/SaveSystemDialog'),
  'SaveSystemDialog',
  'overlay',
);
const ExportCaseDialog = lazyNamed(
  () => import('@/components/case/ExportCaseDialog'),
  'ExportCaseDialog',
  'overlay',
);
const PmuPlacementDialog = lazyNamed(
  () => import('@/components/pmu/PmuPlacementDialog'),
  'PmuPlacementDialog',
  'overlay',
);
const ProfileImportDialog = lazyNamed(
  () => import('@/components/profiles/ProfileImportDialog'),
  'ProfileImportDialog',
  'overlay',
);

/** Map registry id → existing testid suffix (preserves Unit-8 contract). */
const TESTID_BY_ID: Record<string, string> = {
  'workspace.open-case': 'topbar-menu-workspace-open-case',
  'workspace.add-element': 'topbar-menu-workspace-add-element',
  'workspace.add-pmu': 'topbar-menu-workspace-add-pmu',
  'workspace.import-profile': 'topbar-menu-workspace-import-profile',
  'workspace.save': 'topbar-menu-workspace-save',
  'workspace.save-system': 'topbar-menu-workspace-save-system',
  'workspace.export-case': 'topbar-menu-workspace-export-case',
  'workspace.save-snapshot': 'topbar-menu-workspace-save-snapshot',
  'workspace.load-snapshot': 'topbar-menu-workspace-load-snapshot',
  'workspace.import-bundle': 'topbar-menu-workspace-import-bundle',
  'workspace.report': 'topbar-menu-workspace-report',
  'clone.save-as': 'topbar-menu-workspace-clone-save-as',
};

/** Items for opening the current case with another home engine. */
function useOpenCaseWithEngine(): { items: ReactNode[]; dialog: ReactNode } {
  const engines = useSessionStore((s) => s.engines);
  const engine = useSessionStore((s) => s.engine);
  const caseOpen = useCaseStore((s) => s.selection !== null);
  const live = useSessionStore(
    (s) => s.sessionId !== null && !s.recoveryInProgress && !s.recoveryFailed,
  );
  const awaiting = useSessionStore((s) => s.previousEngine !== null);
  const pflowRunning = usePflowStore((s) => s.isRunning);
  const cloneEdits = useCaseStore((s) => s.cloneUndoDepth > 0 || s.cloneRedoDepth > 0);
  const journalEdits = useEditJournalStore(() => hasUnsavedEdits());
  const runStreaming = useRunsStore((s) =>
    Object.values(s.runs).some((r) => r.state === 'starting' || r.state === 'streaming'),
  );
  const sweepRunning = useSweepStore((s) =>
    Object.values(s.sweeps).some((w) => w.state === 'pending' || w.state === 'running'),
  );
  const [pending, setPending] = useState<string | null>(null);
  const [releasing, setReleasing] = useState(false);
  const anchor = useRef<HTMLSpanElement>(null);
  const blocked =
    releasing || awaiting
      ? 'Switching engine. Wait for the new session.'
      : !live
        ? 'Waiting for a session to start.'
        : pflowRunning
          ? 'Wait for power flow to finish.'
          : null;

  const release = (name: string) => {
    setReleasing(true);
    void startSessionOver(name).finally(() => setReleasing(false));
  };
  const stillAvailable = (name: string): boolean => {
    const entry = useSessionStore.getState().engines?.engines.find((e) => e.name === name);
    if (entry?.available === true) return true;
    toast.error(`Could not switch to ${engineLabel(name)}`, {
      description: entry?.unavailable_reason ?? 'The server no longer lists this engine.',
    });
    return false;
  };
  const choose = (name: string) => {
    if (blocked !== null || !stillAvailable(name)) return;
    setPending(name);
  };
  const items = caseOpen
    ? (engines?.engines ?? [])
        .filter(
          (entry) =>
            entry.available && entry.name !== engine && (entry as { home?: boolean }).home === true,
        )
        .map((entry) => (
          <TopBarMenuItem
            key={entry.name}
            testId={`topbar-menu-workspace-open-with-${entry.name}`}
            title="Open this case with another engine. This is needed only for editing and for the routines that engine alone has."
            note="Needed only for editing and for the routines this engine alone has."
            unavailableReason={blocked ?? undefined}
            onClick={() => choose(entry.name)}
          >
            {`Open this case with ${engineLabel(entry.name)}…`}
          </TopBarMenuItem>
        ))
    : [];
  return {
    items,
    dialog: (
      <span ref={anchor} className="contents">
        <LazyMount when={pending !== null} onLoadFailed={() => setPending(null)}>
          <SwitchEngineConfirmDialog
            engine={pending}
            unsavedEdits={cloneEdits || journalEdits}
            runUnderWay={runStreaming || sweepRunning}
            onCancel={() => setPending(null)}
            onConfirm={() => {
              const name = pending;
              setPending(null);
              if (name !== null && stillAvailable(name)) release(name);
            }}
            returnFocus={() =>
              anchor.current?.ownerDocument
                .querySelector<HTMLButtonElement>('[data-testid="topbar-menu-workspace-trigger"]')
                ?.focus()
            }
          />
        </LazyMount>
      </span>
    ),
  };
}

export function WorkspaceMenu() {
  const commands = useMenuCommands();
  const openWith = useOpenCaseWithEngine();
  const workspaceCommands = commands.filter((c) => c.group === 'workspace');
  // Save parameter edits as case is declared in the Edit group, because it follows the
  // edits made in Edit mode, but it is a save, and the Workspace menu is where a
  // first-time user looks for one. It is listed here too, after Save system as, greyed
  // out with its reason until there are edits to save.
  const saveEdits = commands.find((c) => c.id === 'clone.save-as');
  if (saveEdits !== undefined) {
    const exportCaseAt = workspaceCommands.findIndex((c) => c.id === 'workspace.export-case');
    workspaceCommands.splice(
      exportCaseAt >= 0 ? exportCaseAt + 1 : workspaceCommands.length,
      0,
      saveEdits,
    );
  }

  // Local dialog ownership for the Save-system / Bundle-import /
  // PMU / Profile flows. These dialogs were previously embedded as
  // their own `<Button + Dialog>` components inside this menu; for
  // Unit 9 we keep the Dialog mounted but trigger it via the
  // palette-dialog bridge so both menu items and palette commands
  // route through a single open path.
  const [pmuOpen, setPmuOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [saveOpen, setSaveOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [importBundleOpen, setImportBundleOpen] = useState(false);

  useEffect(() => {
    return subscribePaletteDialog((key) => {
      if (key === 'pmu') setPmuOpen(true);
      if (key === 'profile') setProfileOpen(true);
      if (key === 'save-system') setSaveOpen(true);
      if (key === 'export-case') setExportOpen(true);
      if (key === 'import-bundle') setImportBundleOpen(true);
    });
  }, []);

  // Menu-item handler. Items invoke the registry's `action`
  // directly; for PMU/profile the action posts to the bridge which
  // we just subscribed to above.
  const handleClick = (id: string) => {
    const cmd = workspaceCommands.find((c) => c.id === id);
    cmd?.action();
  };

  return (
    <>
      <TopBarMenu label="Workspace" testId="topbar-menu-workspace">
        {/* A flat list, not a Fragment per item: TopBarMenu closes the menu on a
            click by cloning the items that are its direct children. */}
        {workspaceCommands.flatMap((cmd, idx) => {
          // A separator before the save and import-bundle items keeps the visual
          // grouping the pre-Unit-9 menu had.
          const separated =
            idx > 0 && (cmd.id === 'workspace.save' || cmd.id === 'workspace.import-bundle');
          return [
            ...(separated ? [<TopBarMenuSeparator key={`${cmd.id}-separator`} />] : []),
            <TopBarMenuItem
              key={cmd.id}
              testId={TESTID_BY_ID[cmd.id] ?? `topbar-menu-workspace-${cmd.id}`}
              title={cmd.description}
              unavailableReason={cmd.unavailable ?? undefined}
              onClick={() => handleClick(cmd.id)}
            >
              {cmd.label}
            </TopBarMenuItem>,
          ];
        })}
        {openWith.items}
      </TopBarMenu>
      {openWith.dialog}
      <LazyMount
        when={saveOpen || exportOpen}
        onLoadFailed={() => {
          setSaveOpen(false);
          setExportOpen(false);
        }}
      >
        <SaveSystemDialog
          open={saveOpen}
          onOpenChange={setSaveOpen}
          onExport={() => {
            setSaveOpen(false);
            setExportOpen(true);
          }}
        />
        <ExportCaseDialog open={exportOpen} onOpenChange={setExportOpen} />
      </LazyMount>
      <LazyMount when={importBundleOpen} onLoadFailed={() => setImportBundleOpen(false)}>
        <BundleImportDialog open={importBundleOpen} onOpenChange={setImportBundleOpen} />
      </LazyMount>
      <LazyMount when={pmuOpen} onLoadFailed={() => setPmuOpen(false)}>
        <PmuPlacementDialog open={pmuOpen} onOpenChange={setPmuOpen} />
      </LazyMount>
      <LazyMount when={profileOpen} onLoadFailed={() => setProfileOpen(false)}>
        <ProfileImportDialog open={profileOpen} onOpenChange={setProfileOpen} />
      </LazyMount>
    </>
  );
}
