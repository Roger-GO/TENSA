/**
 * Command registry (Unit 9 of the v2.0 polish plan).
 *
 * Single source of truth for every action that appears in the TopBar
 * grouped menus (Workspace / Edit / Run / Export) AND in the ⌘K
 * command palette. Both surfaces consume the same registry, so a new
 * action automatically shows up in both places — and renaming an
 * action in one place renames it in the other.
 *
 * Why a hook (not a module-level constant): most commands need access
 * to React-bound state — Zustand selectors, TanStack-Query mutation
 * objects, and the active sessionId. Encoding the registry as a hook
 * lets each command's `action` close over those values without the
 * caller having to plumb dispatch maps. The trade-off is that the
 * registry re-evaluates on every render of any consumer; the cost is
 * tiny (the array is short and each entry is cheap to allocate) and
 * keeps the API consistent with the rest of the codebase's
 * Zustand-flavoured hooks.
 *
 * Group ordering: matches the TopBar menu order (workspace, edit, run,
 * export, navigation, help). Within each group, items keep the order
 * they would appear in the corresponding menu's body so the palette's
 * grouped-list view feels familiar to users who already learned the
 * topbar layout.
 *
 * Gating: each command may declare a `when()` predicate. Commands
 * whose `when()` returns `false` are filtered out by
 * `useCommandRegistry()`, which is what the shortcuts are bound from:
 * a command that cannot run has no key.
 *
 * A command a first-time user would look for before it can run (Save
 * parameter edits as case, until a controller parameter has been edited;
 * Run eigenvalue analysis, until a power flow has converged) may also
 * give an `unavailableReason`. The registry still leaves it out, but
 * `useMenuCommands()` keeps it, with the reason, for the menus and the
 * palette to draw greyed out and say what to do first: a feature that
 * is not listed reads as a feature the app does not have.
 */
import { useMemo } from 'react';
import type { ReactNode } from 'react';

import { useCaseStore } from '@/store/case';
import { useSessionStore } from '@/store/session';
import { useSnapshotStore } from '@/store/snapshot';
import { useBundleStore } from '@/store/bundle';
import { usePflowStore } from '@/store/pflow';
import { usePflowHistoryStore } from '@/store/pflowHistory';
import { useRunModeStore } from '@/store/runMode';
import { useRunsStore } from '@/store/runs';
import { useAnalyzeStore } from '@/store/analyze';
import { useSweepStore } from '@/store/sweep';
import { useCommandPaletteStore } from '@/store/commandPalette';
import { useExampleCasesStore } from '@/store/exampleCases';
import { useModelDocStore } from '@/store/modelDoc';
import { useShortcutCheatsheetStore } from '@/store/shortcutCheatsheet';
import { useHistoryStore } from '@/store/history';
import { useEditJournalStore } from '@/store/editJournal';
import { redoTarget, undoTarget, useLayoutHistoryStore } from '@/store/layoutHistory';
import { useReportDialogStore } from '@/store/reportDialog';
import { useYbusDialogStore } from '@/store/ybusDialog';
import { useNetworkMatrixStore } from '@/store/networkMatrix';
import { useCompareViewStore } from '@/store/compareView';
import {
  useAbortRun,
  useCloneRedo,
  useCloneReset,
  useCloneUndo,
  useCurrentTopology,
  useRedoEdit,
  useReloadCase,
  useTopologyRefetching,
  useUndoLastEdit,
} from '@/api/queries';
import { ProblemDetailsError } from '@/api/client';
import type { TopologySummary } from '@/api/types';
import { __requestOpenSldSearch, __requestSldCommand, useSldStore } from '@/store/sld';
import {
  ALIGN_LABEL,
  DISTRIBUTE_LABEL,
  type AlignMode,
  type DistributeAxis,
} from '@/components/sld/arrange';
import { useThemeStore } from '@/store/theme';
import { useLayoutStore } from '@/store/layout';
import { requestEigLogToggle, requestEigViewReset } from '@/lib/eigViewBus';
import { reportAbortError } from '@/lib/abortRun';
import { describeStep } from '@/lib/editSteps';
import { toast } from '@/lib/toast';
import { openPflowComparePanel } from '@/lib/openPflowPanel';
import { openRunHistory } from '@/lib/runHistory';
import { saveHtmlReport } from '@/lib/saveHtmlReport';
import { useSaveOpenCase } from '@/lib/useSaveOpenCase';
import { SHORTCUTS } from '@/lib/shortcuts';
import { engineHasOp } from '@/lib/engines';
import { hasDynamicModels, runReadinessNow, type RunRoutine } from '@/lib/useRunReadiness';
import { EIG_THEN_RELOAD } from '@/lib/runLock';
import { FIGURE_FOR_A_PAPER } from '@/lib/figureWording';
import { TIDY_KEEP_RULE } from '@/lib/tidyWording';

export type CommandGroup = 'workspace' | 'edit' | 'run' | 'export' | 'view' | 'navigation' | 'help';

/** Stable group ordering — palette renders sections in this order. */
export const COMMAND_GROUP_ORDER: readonly CommandGroup[] = [
  'workspace',
  'edit',
  'run',
  'export',
  'view',
  'navigation',
  'help',
];

export interface Command {
  /**
   * Stable, kebab-case identifier. Used as the React `key`, the
   * `data-testid` suffix (`command-palette-item-${id}`), and the
   * lookup key for tests asserting "menu and palette wire to the
   * same handler".
   */
  id: string;
  /** Human-readable label shown in the menu / palette. */
  label: string;
  /**
   * One or two sentences on what the command does, for the hover text of its menu
   * item and palette row. For the commands whose label alone leaves two of them
   * easy to confuse (the two ways to save), or does not say what it will act on (Undo).
   */
  description?: string;
  /**
   * Optional icon node. Renders before the label. Components passed
   * here should already be sized (e.g., `<Icon className="h-4 w-4" />`).
   */
  icon?: ReactNode;
  /** Group bucket — drives palette sectioning + menu derivation. */
  group: CommandGroup;
  /** Side-effect to run when the command is activated. */
  action: () => void;
  /**
   * Optional gate. Commands whose `when()` returns `false` are
   * filtered out by `useCommandRegistry()` and never surface in
   * either the menu or the palette. Defaults to `() => true`.
   */
  when?: () => boolean;
  /**
   * For a command the menus keep in view while its `when()` is false: why it cannot
   * run yet, in a sentence that says what to do first, or `null` when it should
   * simply not be listed (the case it makes no sense in). Read only while `when()`
   * is false. The palette lists it the same way, greyed out with the reason.
   */
  unavailableReason?: () => string | null;
  /**
   * Search synonyms forwarded to cmdk's fuzzy matcher. e.g. PF →
   * ["pflow", "power flow", "load flow"] so users searching for any
   * of those land on the same command.
   */
  keywords?: string[];
  /**
   * Keyboard shortcut binding string. Two roles in one field:
   *
   *  1. Display: rendered as `<kbd>` chips by `<CommandPalette />` and
   *     `<ShortcutCheatsheet />` via `formatShortcut(...)`.
   *  2. Wiring: consumed by `<GlobalShortcuts />` (Unit 10), which
   *     registers each binding with `react-hotkeys-hook`. Sequence
   *     shortcuts use the `>`-delimited syntax (e.g., `g>s`); aliases
   *     are comma-separated (e.g., `meta+k, ctrl+k`).
   */
  shortcut?: string;
  /**
   * Set when the action moves the palette to another of its own pages (Open case
   * lists the workspace's files in it) instead of finishing. The palette then
   * stays open after running it; every other command closes the palette.
   */
  keepPaletteOpen?: boolean;
  /**
   * Where the keyboard focus goes once the palette has run the command and
   * closed, for a command that shows something (a tab of the sidebar): the
   * element to focus, or `null` when it is not on the page. Left out, the
   * focus goes back to what had it before the palette opened.
   */
  focusAfter?: () => HTMLElement | null;
}

/** A command as a menu lists it: runnable, or greyed out with the reason it is not. */
export interface MenuCommand extends Command {
  /** Why the command cannot run now, or `null` when it can. */
  unavailable: string | null;
}

/**
 * Returns the active commands, ordered by `COMMAND_GROUP_ORDER` then
 * by intra-group declaration order. Filters out any command whose
 * `when()` predicate returns `false`.
 *
 * The hook subscribes to every Zustand slice referenced inside any
 * `when()` predicate so React re-renders consumers when a gate flips.
 * Selector subscriptions are intentionally narrow (e.g., we read
 * `sessionId` rather than the whole session slice) so unrelated
 * mutations don't churn the palette.
 */
export function useCommandRegistry(): readonly Command[] {
  return useCommandSets().available;
}

/**
 * Like `useCommandRegistry()`, for the top bar menus and the palette: the same commands
 * in the same order, plus the ones that cannot run yet but give an `unavailableReason`,
 * each marked with it, in the place the command is declared in.
 */
export function useMenuCommands(): readonly MenuCommand[] {
  return useCommandSets().menu;
}

interface CommandSets {
  available: readonly Command[];
  menu: readonly MenuCommand[];
}

function useCommandSets(): CommandSets {
  // ---- subscriptions used by gates + actions -----------------------------
  const sessionId = useSessionStore((s) => s.sessionId);
  const engine = useSessionStore((s) => s.engine);
  const engines = useSessionStore((s) => s.engines);
  const caseSelection = useCaseStore((s) => s.selection);
  const topology = useCurrentTopology();
  const topologyRefetching = useTopologyRefetching();
  const isPfRunning = usePflowStore((s) => s.isRunning);
  const lastPfRun = usePflowStore((s) => s.lastRun);
  const hasPflowHistory = usePflowHistoryStore((s) => s.snapshots.length > 0);
  // Something an HTML report would hold: a power flow (the last one, or one
  // kept), a time-domain run or the eigenvalues. Booleans, so a streamed frame
  // does not re-render consumers.
  const hasRuns = useRunsStore((s) => Object.keys(s.runs).length > 0);
  const hasEigResult = useAnalyzeStore((s) => s.eigResult !== null);
  const hasReportContent = lastPfRun !== null || hasPflowHistory || hasRuns || hasEigResult;
  const activeRoutine = useRunModeStore((s) => s.activeRoutine);
  // Whether the routine the Run menu has ticked has been run in this session, which is what
  // "again" repeats. Booleans, like the ones above.
  const hasCpfResult = useAnalyzeStore((s) => s.cpfResult !== null);
  const hasSeResult = useAnalyzeStore((s) => s.seResult !== null);
  const hasSweep = useSweepStore((s) => Object.keys(s.sweeps).length > 0);
  const activeRoutineHasRun = {
    pflow: isPfRunning || lastPfRun !== null,
    tds: hasRuns,
    eig: hasEigResult,
    cpf: hasCpfResult,
    se: hasSeResult,
    sweep: hasSweep,
  }[activeRoutine];

  // ---- store actions referenced from `action` closures ------------------
  const openAddPanel = useCaseStore((s) => s.openAddPanel);
  const openSnapshotSave = useSnapshotStore((s) => s.openSaveDialog);
  const openSnapshotLoad = useSnapshotStore((s) => s.openLoadDialog);
  const openReportDialog = useReportDialogStore((s) => s.openDialog);
  const openBundleDialog = useBundleStore((s) => s.openDialog);
  const setActiveRoutine = useRunModeStore((s) => s.setActiveRoutine);
  const setAnalyzeSubMode = useAnalyzeStore((s) => s.setSubMode);
  const setActiveCpfSubMode = useAnalyzeStore((s) => s.setActiveCpfSubMode);
  const togglePalette = useCommandPaletteStore((s) => s.togglePalette);
  const openPalettePage = useCommandPaletteStore((s) => s.openPage);
  const openExampleCasesDialog = useExampleCasesStore((s) => s.openDialog);
  const toggleCheatsheet = useShortcutCheatsheetStore((s) => s.toggleCheatsheet);
  const startRenamingRun = useHistoryStore((s) => s.startRenaming);
  // The run "Rename run" acts on: the active one, else the latest started. A
  // string, so a streamed frame does not re-render consumers.
  const renameTargetRunId = useRunsStore((s) => {
    if (s.activeRunId !== null && s.runs[s.activeRunId] !== undefined) return s.activeRunId;
    const ids = Object.keys(s.runs);
    return ids[ids.length - 1] ?? null;
  });

  // ---- mutations (Edit group) -------------------------------------------
  const reloadMutation = useReloadCase();
  const undoMutation = useUndoLastEdit();
  const redoMutation = useRedoEdit();

  // ---- save (Workspace group) --------------------------------------------
  // `target` is what Save does now: write the open file, or ask for a name.
  const { target: saveTarget, save: saveOpenCase } = useSaveOpenCase();

  // ---- abort (Run group) -------------------------------------------------
  // True while a time-domain run is starting or streaming and has not been
  // asked to stop. A boolean, so a streamed frame does not re-render consumers.
  const abortableRun = useRunsStore((s) => {
    const run = s.activeRunId === null ? undefined : s.runs[s.activeRunId];
    return (
      run !== undefined &&
      (run.state === 'starting' || run.state === 'streaming') &&
      !run.abortedLocally
    );
  });
  const abortMutation = useAbortRun();
  // The diagram is on screen: a case with buses is loaded and the full-space
  // results view is not covering it. Fit view and Reset to auto-layout act on it.
  const resultsViewActive = useLayoutStore((s) => s.resultsViewActive);

  // ---- clone-on-write edit (Unit 22) ------------------------------------
  const editMode = useCaseStore((s) => s.editMode);
  const setEditMode = useCaseStore((s) => s.setEditMode);
  const cloneInitialized = useCaseStore((s) => s.cloneInitialized);
  const cloneUndoDepth = useCaseStore((s) => s.cloneUndoDepth);
  const cloneRedoDepth = useCaseStore((s) => s.cloneRedoDepth);
  const cloneUndoMutation = useCloneUndo();
  const cloneRedoMutation = useCloneRedo();
  const cloneResetMutation = useCloneReset();

  // ---- derived gates ----------------------------------------------------
  const noTopology = topology === null;
  const committed = topology?.state === 'committed';
  const editGateDisabled = noTopology || committed || isPfRunning;
  const sessionScopeDisabled = sessionId === null || caseSelection === null;
  const reportDisabled = sessionId === null;
  const reloadDisabled = noTopology || caseSelection?.blank === true;
  // One Undo and one Redo for two histories the substrate keeps apart. Before a
  // run it records every element added, changed or deleted (the topology names
  // the newest as `undo`, and the one last taken back as `redo`). After a run,
  // Edit mode keeps the controller parameter edits in its copy of the case. A
  // parameter edit sets the case up again and so empties the first history,
  // which means an element edit, when there is one, is always the newer.
  const elementUndo = committed ? null : (topology?.undo ?? null);
  const elementRedo = committed ? null : (topology?.redo ?? null);
  const parameterUndo = cloneInitialized && cloneUndoDepth > 0;
  // An element edit made since a parameter edit was undone is a new change, and
  // a new change leaves nothing to redo: putting the parameter edit back would
  // set the case up from the copy and drop the element edit.
  const parameterRedo = cloneInitialized && cloneRedoDepth > 0 && elementUndo === null;
  // While the topology is being read again (an add or an edit asks for that),
  // `undo` and `redo` are still the ones from before it: wait for the read
  // rather than act on an edit that is no longer the newest.
  const undoRedoPending =
    topologyRefetching ||
    undoMutation.isPending ||
    redoMutation.isPending ||
    cloneUndoMutation.isPending ||
    cloneRedoMutation.isPending;
  const pfConverged = lastPfRun?.converged === true;
  // Why the eigenvalue analysis cannot be asked for yet, or `null` when it can.
  // What only a click can tell (a run that holds the system, a sweep under way)
  // is left to `runRoutine`, which says it in a notice, as for the other routines.
  const eigBlocked =
    topology !== null && !hasDynamicModels(topology)
      ? EIG_NEEDS_DYNAMIC_DATA
      : pfConverged
        ? null
        : caseSelection === null
          ? EIG_NEEDS_A_CASE
          : EIG_NEEDS_A_POWER_FLOW;
  // A case that is too large to draw has its diagram held back until it is asked for (and, above
  // a size, never): there is no canvas for the commands of the diagram to run on.
  const diagramHeld = useSldStore((s) => s.diagramHeld);
  const diagramVisible =
    topology !== null && topology.buses.length > 0 && !resultsViewActive && !diagramHeld;
  // The Sienna engine builds the network matrices of the loaded case; an ANDES
  // session has the Ybus dialog instead.
  const networkMatricesAvailable = engineHasOp(engines, engine, 'network_matrix');

  // ---- the arrangement of the diagram -----------------------------------
  // Moves, Tidy diagram and alignments have a history of their own, kept by
  // the canvas (`store/layoutHistory.ts`). Undo and Redo act on whichever of
  // the two histories holds the newest change; the canvas has to be on screen
  // to put an arrangement back.
  const layoutUndoStep = useLayoutHistoryStore((s) => s.past[s.past.length - 1] ?? null);
  const layoutRedoStep = useLayoutHistoryStore((s) => s.future[s.future.length - 1] ?? null);
  const journalEntries = useEditJournalStore((s) => s.entries);
  const journalRevision = useEditJournalStore((s) => s.revision);
  const journalReplayable = useEditJournalStore((s) => s.replayable);
  const editClock = {
    entries: journalEntries,
    revision: journalRevision,
    replayable: journalReplayable,
  };
  const undoes = undoTarget(
    diagramVisible ? layoutUndoStep : null,
    elementUndo !== null || parameterUndo,
    editClock,
  );
  const redoes = redoTarget(
    diagramVisible ? layoutRedoStep : null,
    elementRedo !== null || parameterRedo,
    editClock,
  );
  const layoutUndoLabel = undoes === 'layout' ? (layoutUndoStep?.label ?? null) : null;
  const layoutRedoLabel = redoes === 'layout' ? (layoutRedoStep?.label ?? null) : null;
  const diagramLocked = useSldStore((s) => s.diagramLocked);
  const pickedCount = useSldStore((s) => s.pickedCount);
  const manualRouteCount = useSldStore((s) => s.manualRouteCount);
  const snapToGrid = useLayoutStore((s) => s.sldSnapToGrid);

  return useMemo<CommandSets>(() => {
    const handleSelectRoutine = (routine: RunRoutine, opts?: { cpfSubMode?: 'nose' | 'qv' }) => {
      setActiveRoutine(routine);
      if (routine === 'eig') {
        setAnalyzeSubMode('eig');
      } else if (routine === 'cpf') {
        setAnalyzeSubMode('cpf');
        // Default the CPF sub-tab to the nose-curve flow unless the
        // caller asked for the QV variant (``run.cpfQv``).
        setActiveCpfSubMode(opts?.cpfSubMode ?? 'nose');
      } else if (routine === 'se') {
        setAnalyzeSubMode('se');
      }
      // v3 Unit 14 auto-route — every Run command also points the
      // BottomDrawer at the matching Analysis sub-tab. Per the
      // F-DESIGN-5 resolution: write the layout fields unconditionally
      // (so opening the drawer later lands on the right sub-tab) but
      // ONLY auto-expand the drawer if it's already open. If it's
      // collapsed, flip the unread bit so the BottomDrawerToggle
      // badges a dot — the user opens the drawer at their pace and
      // the click clears the badge atomically.
      const layout = useLayoutStore.getState();
      layout.setActiveBottomDrawerTab('analysis');
      // ``sweep`` isn't an AnalysisSubTab value: it is a dialog. For it
      // we leave activeAnalysisSubTab alone (its last-set value will
      // surface when the user opens the drawer) but still flip the
      // unread bit so the user knows results arrived. The power flow's
      // tab is ``pf`` (its options and the system summary); for
      // tds/eig/cpf/se the routine name maps 1:1 to the AnalysisSubTab id.
      if (routine === 'pflow') {
        layout.setActiveAnalysisSubTab('pf');
      } else if (routine === 'tds' || routine === 'eig' || routine === 'cpf' || routine === 'se') {
        layout.setActiveAnalysisSubTab(routine);
      }
      if (layout.bottomDrawerCollapsed) {
        layout.setDrawerHasUnreadResults(true);
      }
    };

    // Select a routine and start it, which is what "Run ..." says. The run is
    // started by the routine's own Run button (`useRequestedRun`), after the
    // check that button makes: a routine that cannot run yet says why, in a
    // notice, with its tab opened on the reason and the way out of it.
    const runRoutine = (routine: RunRoutine, opts?: { cpfSubMode?: 'nose' | 'qv' }) => {
      handleSelectRoutine(routine, opts);
      const layout = useLayoutStore.getState();
      // EIG, CPF and SE are run from their tab of the drawer, which is also
      // where the result shows: a drawer at its tabs is opened for them. PF
      // and TDS run from the top bar and leave the drawer as it is.
      const inDrawer = routine === 'eig' || routine === 'cpf' || routine === 'se';
      const showTab = () => {
        if (!inDrawer || !layout.bottomDrawerCollapsed) return;
        layout.setBottomDrawerCollapsed(false);
        layout.clearDrawerUnread();
      };
      const readiness = runReadinessNow(routine);
      if (!readiness.ready) {
        showTab();
        toast.warning(`${ROUTINE_NAME[routine]} was not started`, {
          description: readiness.disabledReason ?? undefined,
          duration: 8000,
        });
        return;
      }
      showTab();
      useRunModeStore.getState().requestRun(routine);
    };

    const all: Command[] = [
      // ---- workspace -----------------------------------------------------
      // Opens the palette's Open case page (the workspace's case files), from the
      // menu, the palette itself and Ctrl/Cmd+O (which is the browser's Open File
      // otherwise; see `<GlobalShortcuts />`).
      {
        id: 'workspace.open-case',
        label: 'Open case…',
        group: 'workspace',
        keywords: ['open', 'case', 'load', 'file', 'workspace', 'switch', 'change'],
        action: () => openPalettePage('open-case'),
        when: () => sessionId !== null,
        shortcut: SHORTCUTS.openCase,
        keepPaletteOpen: true,
      },
      // The example cases of the catalog, to add to the workspace and open. It needs no
      // case and no session: adding is a request to the server, and opening says why it
      // cannot yet when there is no session.
      {
        id: 'workspace.example-cases',
        label: 'Example cases…',
        description:
          'Ready-made power systems to add to the workspace and open, with their sources, citations and licences.',
        group: 'workspace',
        keywords: [
          'example',
          'examples',
          'sample',
          'demo',
          'gallery',
          'test case',
          'benchmark',
          'ieee',
          'kundur',
          'wscc',
          'cite',
          'citation',
          'bibtex',
          'add case',
        ],
        action: () => openExampleCasesDialog(),
      },
      {
        id: 'workspace.add-element',
        label: 'Add element…',
        group: 'workspace',
        keywords: ['bus', 'line', 'generator', 'load', 'shunt', 'battery', 'storage', 'create'],
        action: () => openAddPanel(null),
        when: () => !editGateDisabled,
      },
      {
        id: 'workspace.add-pmu',
        label: 'Add PMU…',
        group: 'workspace',
        keywords: ['pmu', 'measurement', 'phasor'],
        action: () => {
          // PMU placement dialog state lives inside `<WorkspaceMenu />`
          // (local React state). The palette path opens it by flipping
          // a sentinel on the case store; `<WorkspaceMenu />` reads
          // the sentinel and toggles its local dialog. See
          // `__paletteOpenPmu` below.
          __requestPaletteDialog('pmu');
        },
        when: () => !editGateDisabled,
      },
      {
        id: 'workspace.import-profile',
        label: 'Import profile…',
        group: 'workspace',
        keywords: ['timeseries', 'profile', 'csv', 'load'],
        action: () => __requestPaletteDialog('profile'),
        when: () => !editGateDisabled,
      },
      // Save writes the open file back where that is safe (an xlsx or json case with
      // nothing else in the way, see `saveInPlaceTarget`) and otherwise asks for a name
      // and format, as the first save of a new document does: it opens the dialog of
      // Save system as, which says why. Ctrl/Cmd+S is the browser's Save Page otherwise;
      // see `<GlobalShortcuts />`.
      {
        id: 'workspace.save',
        label: 'Save',
        description: saveTarget.ok
          ? `Writes the system back to ${saveTarget.filename}, replacing it.`
          : `Asks for a name and format to save under. ${saveTarget.reason}`,
        group: 'workspace',
        keywords: ['save', 'write', 'overwrite', 'replace', 'file', 'system'],
        action: () => {
          if (saveTarget.ok) saveOpenCase();
          else __requestPaletteDialog('save-system');
        },
        when: () => sessionId !== null && topology !== null,
        shortcut: SHORTCUTS.save,
      },
      {
        id: 'workspace.save-system',
        label: 'Save system as…',
        description:
          'Writes the whole system to a new file in the workspace, in a format the engine writes (xlsx, raw, MATPOWER m or json), and leaves the case you opened as it is. To keep controller parameter edits in the format of the case, use Save parameter edits as case.',
        group: 'workspace',
        keywords: [
          'save',
          'save as',
          'export',
          'xlsx',
          'raw',
          'matpower',
          'json',
          'system',
          'new file',
        ],
        action: () => __requestPaletteDialog('save-system'),
        when: () => sessionId !== null && topology !== null,
      },
      {
        id: 'workspace.export-case',
        label: 'Export for another engine...',
        description:
          'Writes the open case into the workspace in a format another engine reads, and lists anything that format leaves out.',
        group: 'workspace',
        keywords: ['export', 'engine', 'psse', 'matpower', 'pandapower', 'veragrid', 'case'],
        action: () => __requestPaletteDialog('export-case'),
        when: () => sessionId !== null && topology !== null,
      },
      {
        id: 'workspace.save-snapshot',
        label: 'Save snapshot…',
        group: 'workspace',
        keywords: ['save', 'snapshot', 'persist', 'state'],
        action: openSnapshotSave,
        when: () => !sessionScopeDisabled,
        // Sequence shortcut "g s" (Linear-style "go to Snapshots"). The
        // plan called this binding "open Snapshots dialog"; we wire it
        // to the SAVE flow rather than the LOAD flow because Save is
        // the more frequently-invoked snapshot action in researcher
        // workflows (every TDS run typically wants a checkpoint).
        shortcut: 'g>s',
      },
      {
        id: 'workspace.load-snapshot',
        label: 'Load snapshot…',
        group: 'workspace',
        keywords: ['load', 'snapshot', 'restore', 'reload'],
        action: openSnapshotLoad,
        when: () => !sessionScopeDisabled,
      },
      {
        id: 'workspace.import-bundle',
        label: 'Import bundle…',
        group: 'workspace',
        keywords: ['bundle', 'import', 'zip', 'reproducibility'],
        action: () => __requestPaletteDialog('import-bundle'),
        when: () => sessionId !== null,
      },
      // The Reports dialog. The Export menu lists it too, under Export HTML
      // report, since that is where a first-time user looks for a report.
      {
        id: 'workspace.report',
        label: 'Reports…',
        description:
          "ANDES's plain-text reports of the power flow, the time-domain run and the eigenvalues, to read or copy as LaTeX. Save as HTML is there too.",
        group: 'workspace',
        keywords: ['report', 'reports', 'summary', 'text', 'latex', 'pdf', 'export'],
        action: () => openReportDialog(),
        when: () => !reportDisabled,
      },

      // ---- edit ----------------------------------------------------------
      // Undo and Redo (Ctrl/Cmd+Z, Ctrl/Cmd+Shift+Z) act on whichever history
      // holds the newest change: the elements added, changed or deleted before
      // a run, else the controller parameters changed in Edit mode. Redo is on
      // Ctrl+Y as well, the key Windows gives it. Cmd+Y is left to the browser,
      // which opens its history with it.
      {
        id: 'edit.undo',
        label:
          layoutUndoLabel !== null
            ? `Undo: ${layoutUndoLabel}`
            : elementUndo !== null
              ? `Undo: ${describeStep(elementUndo)}`
              : parameterUndo
                ? 'Undo: parameter edit'
                : 'Undo',
        description:
          'Takes back your last change: a bus or device moved on the diagram, a tidy or an alignment, a draft deleted, an element added, changed or deleted before a run, or a controller parameter changed in Edit mode. A deleted element comes back with everything that was deleted with it.',
        group: 'edit',
        keywords: [
          'undo',
          'revert',
          'last',
          'add',
          'addition',
          'delete',
          'change',
          'parameter',
          'move',
          'drag',
          'tidy',
          'layout',
        ],
        action: () => {
          if (layoutUndoLabel !== null) {
            __requestSldCommand('undo-layout');
            return;
          }
          if (sessionId === null) return;
          if (elementUndo !== null) {
            // ``mutateAsync``: the note has to be left also when the palette
            // that ran the command has closed by the time the answer is back.
            void undoMutation
              .mutateAsync(sessionId)
              .then(noteUndone, (err: unknown) => noteRefused('Could not undo', err));
          } else if (parameterUndo) {
            cloneUndoMutation.mutate(sessionId);
          }
        },
        when: () =>
          layoutUndoLabel !== null ||
          (sessionId !== null && !undoRedoPending && (elementUndo !== null || parameterUndo)),
        // Listed greyed out while there is nothing to undo, saying what Undo takes back.
        unavailableReason: () => {
          if (sessionId === null || topology === null || undoRedoPending) return null;
          if (!committed) {
            return 'Nothing to undo yet. Move something on the diagram, or add, change or delete an element first.';
          }
          if (cloneInitialized) return 'No controller parameter has been changed yet.';
          return editMode === 'edit'
            ? 'Nothing to undo since the run. Change a controller parameter in the Inspector first.'
            : 'Nothing to undo since the run. Switch to Edit mode to change a controller parameter.';
        },
        shortcut: 'ctrl+z, meta+z',
      },
      {
        id: 'edit.redo',
        label:
          layoutRedoLabel !== null
            ? `Redo: ${layoutRedoLabel}`
            : elementRedo !== null
              ? `Redo: ${describeStep(elementRedo)}`
              : parameterRedo
                ? 'Redo: parameter edit'
                : 'Redo',
        description: 'Puts back the change you just took back with Undo.',
        group: 'edit',
        keywords: ['redo', 'reapply', 'undo', 'again'],
        action: () => {
          if (layoutRedoLabel !== null) {
            __requestSldCommand('redo-layout');
            return;
          }
          if (sessionId === null) return;
          if (elementRedo !== null) {
            void redoMutation
              .mutateAsync(sessionId)
              .then(noteRedone, (err: unknown) => noteRefused('Could not redo', err));
          } else if (parameterRedo) {
            cloneRedoMutation.mutate(sessionId);
          }
        },
        when: () =>
          layoutRedoLabel !== null ||
          (sessionId !== null && !undoRedoPending && (elementRedo !== null || parameterRedo)),
        shortcut: 'ctrl+shift+z, meta+shift+z, ctrl+y',
      },
      {
        id: 'edit.reload',
        label: 'Reload from file',
        group: 'edit',
        keywords: ['reload', 'reset', 'discard', 'edits'],
        action: () => __requestPaletteDialog('reload-confirm'),
        when: () => sessionId !== null && !reloadDisabled && !reloadMutation.isPending,
      },

      // ---- clone-on-write edit (Unit 22) --------------------------------
      // Edit/Run mode toggle — flips the inspector between read-only (Run)
      // and clone-editable (Edit). Mirrors the EditModeToggle button so the
      // shortcut + click paths are interchangeable. Always surfaced when a
      // session exists (the toggle itself no-ops on a non-controller).
      {
        id: 'inspector.toggle-edit-mode',
        label:
          editMode === 'edit'
            ? 'Switch to Run mode'
            : 'Switch to Edit mode (controller parameters)',
        description:
          editMode === 'edit'
            ? 'Edit mode is on: controller parameters (exciters, governors) can be changed in the Inspector. Switch to Run mode to lock them.'
            : 'Unlocks the controller parameters (exciters, governors) in the Inspector, and keeps your changes in a copy of the case, so the file you opened stays as it was. Bus, line, generator and load values are edited with the pencil beside them before the case is run, in either mode.',
        group: 'edit',
        keywords: ['edit', 'run', 'mode', 'toggle', 'inspector', 'controller', 'parameter'],
        action: () => setEditMode(editMode === 'edit' ? 'run' : 'edit'),
        when: () => sessionId !== null,
      },
      {
        id: 'clone.save-as',
        label: 'Save parameter edits as case…',
        description:
          'Writes the case files with your controller parameter edits to the workspace under a new name, in the format of the case you opened. The original case is not changed.',
        group: 'edit',
        keywords: ['save', 'save as', 'custom', 'case', 'clone', 'workspace', 'tuned', 'parameter'],
        action: () => __requestPaletteDialog('save-as-custom'),
        when: () => sessionId !== null && cloneInitialized,
        // Listed greyed out, in the Edit menu and beside the other saves in the
        // Workspace menu, until Edit mode has made the copy that holds the edits.
        unavailableReason: () => {
          if (sessionId === null || topology === null) return null;
          return editMode === 'edit'
            ? 'Nothing to save yet. Change a controller parameter in the Inspector first.'
            : 'Nothing to save yet. Switch to Edit mode and change a controller parameter first.';
        },
        shortcut: 'ctrl+shift+s, meta+shift+s',
      },
      {
        id: 'clone.reset',
        label: 'Discard all parameter edits',
        group: 'edit',
        keywords: ['discard', 'reset', 'clone', 'edits', 'revert', 'original'],
        action: () => {
          if (sessionId !== null) cloneResetMutation.mutate(sessionId);
        },
        // No shortcut — destructive, menu/palette-only per the plan.
        when: () => sessionId !== null && cloneInitialized && !cloneResetMutation.isPending,
      },

      // ---- run -----------------------------------------------------------
      // Run commands always surface: the Run menu and the palette list
      // every routine whatever the session holds, and one that cannot
      // run yet says why when it is chosen (`runRoutine`). EIG is the
      // one that is greyed out instead, with the reason under its name
      // (`eigBlocked`): it has a prerequisite the others do not share,
      // a converged power flow of a case with dynamic-model data, and
      // it used to be left out of both lists until then, which read as
      // the app having no eigenvalue analysis.
      // Per-routine sequence shortcuts: `r p` (Run PFlow), `r t` (Run
      // TDS), `r e` (Run EIG), `r c` (Run CPF), `r s` (Run SE),
      // `r w` (Run sWeep — `w` since `s` is already taken). Each one
      // starts its routine (`runRoutine`); the sweep and the QV curve
      // need something picked first, so theirs open the dialog and the
      // tab, and their labels end in an ellipsis and do not say Run.
      ...(
        [
          ['pflow', 'r>p'],
          ['tds', 'r>t'],
          ['eig', 'r>e'],
          ['cpf', 'r>c'],
          ['se', 'r>s'],
          ['sweep', 'r>w'],
        ] as const
      ).map<Command>(([routine, shortcut]) => ({
        id: `run.${routine}`,
        label: ROUTINE_COMMAND_LABEL[routine],
        description: ROUTINE_COMMAND_HINT[routine],
        group: 'run',
        // ``run.cpf`` routes to the CPF nose-curve flow, whose form holds
        // the direction, the Q-limit switch and the lower branch, so we
        // surface those as search synonyms: a user searching for the
        // generation direction or for Q limits lands here.
        keywords:
          routine === 'cpf'
            ? [
                ...keywordsForRoutine(routine),
                'direction',
                'load',
                'gen',
                'generation',
                'custom',
                'q limits',
                'reactive limits',
                'lower branch',
              ]
            : keywordsForRoutine(routine),
        action: () => {
          if (routine === 'sweep') {
            handleSelectRoutine(routine);
            __requestPaletteDialog('sweep');
            return;
          }
          runRoutine(routine);
        },
        when: routine === 'eig' ? () => eigBlocked === null : undefined,
        unavailableReason: routine === 'eig' ? () => eigBlocked : undefined,
        shortcut,
      })),
      // v3.1 Unit 13 — CPF QV-curve command. Routes to the CPF sub-tab
      // and flips the CPF sub-mode to ``qv`` so the QV bus-picker +
      // chart mount. Shipped with the feature for palette
      // discoverability (per the retired-Unit-17 note). It opens the tab
      // and runs nothing: the curve is of a bus, which is picked there.
      {
        id: 'run.cpfQv',
        label: 'CPF QV curve of a bus…',
        description:
          'Opens Analysis, then CPF, on the QV curve. Pick the bus there and press Run: nothing is run before that.',
        group: 'run',
        keywords: ['cpf', 'qv', 'qv curve', 'reactive', 'voltage stability', 'bus', 'q margin'],
        action: () => {
          handleSelectRoutine('cpf', { cpfSubMode: 'qv' });
          const layout = useLayoutStore.getState();
          if (layout.bottomDrawerCollapsed) {
            layout.setBottomDrawerCollapsed(false);
            layout.clearDrawerUnread();
          }
        },
      },
      // Esc. Stops the streaming time-domain run the way the Abort button does.
      // Only offered while a run can be stopped, so Esc does nothing otherwise,
      // and `<GlobalShortcuts />` leaves an Esc that a dialog, menu or popover
      // already used to close itself.
      {
        id: 'run.abort',
        label: 'Abort run',
        group: 'run',
        keywords: ['abort', 'cancel', 'stop', 'halt', 'interrupt', 'tds', 'run'],
        action: () => {
          // ``mutateAsync``: an error is reported even when the palette, whose
          // registry this action came from, has closed by the time it arrives.
          if (sessionId !== null) abortMutation.mutateAsync(sessionId).catch(reportAbortError);
        },
        when: () => abortableRun && sessionId !== null && !abortMutation.isPending,
        shortcut: SHORTCUTS.abortRun,
      },

      // ---- export --------------------------------------------------------
      {
        id: 'export.bundle',
        label: 'Export bundle…',
        group: 'export',
        keywords: ['bundle', 'export', 'zip', 'reproducibility', 'share'],
        action: openBundleDialog,
        when: () => !sessionScopeDisabled,
      },
      {
        id: 'export.snapshot',
        label: 'Save snapshot…',
        group: 'export',
        keywords: ['save', 'snapshot', 'persist', 'state'],
        action: openSnapshotSave,
        when: () => !sessionScopeDisabled,
      },
      // One file with what the study came to: the power flow tables, the
      // comparison of two power flows, the charts of the plotted runs and
      // ANDES's own reports. Offered once there is a result to put in it, which
      // can be before a case is opened (the runs kept from an earlier visit).
      {
        id: 'export.html-report',
        label: 'Export HTML report',
        description:
          "One file with the power flow tables, the comparison of two power flows, the charts of the plotted runs and ANDES's own reports. It opens in any browser and prints.",
        group: 'export',
        keywords: ['report', 'html', 'print', 'pdf', 'document', 'results', 'tables', 'charts'],
        action: () => void saveHtmlReport(),
        when: () => hasReportContent,
        unavailableReason: () =>
          sessionScopeDisabled
            ? null
            : 'Nothing to report yet. Run a power flow or a time-domain simulation first.',
      },
      // The diagram drawn for a paper. The canvas holds what it is drawn from
      // (the arrangement, the routes, the measured symbols), so the command
      // goes through the bridge in `store/sld.ts`; the same dialog opens from
      // the Figure button over the diagram and from its right-click menu.
      {
        id: 'export.figure',
        label: FIGURE_FOR_A_PAPER,
        description:
          'The publication look of the single-line diagram: drawn for print, black and white or in colour, with the labels you choose, saved as SVG, PDF or PNG.',
        group: 'export',
        keywords: [
          'figure',
          'diagram',
          'sld',
          'single-line',
          'one-line',
          'svg',
          'pdf',
          'png',
          'image',
          'picture',
          'paper',
          'publication',
          'print',
          'journal',
          'black and white',
          'monochrome',
          'vector',
          'dpi',
          'monochrome',
        ],
        action: () => __requestSldCommand('figure'),
        when: () => diagramVisible,
        unavailableReason: () =>
          sessionScopeDisabled
            ? null
            : resultsViewActive
              ? 'The diagram is hidden by the results view. Show the diagram first.'
              : diagramHeld
                ? 'The diagram of this case is not drawn, so there is nothing to make a figure of.'
                : 'The diagram has no buses yet, so there is nothing to draw.',
      },
      // The bus admittance matrix of the loaded case, read on demand: the dialog
      // says what the read does (it sets the system up) before anything is asked
      // of the server, and builds the CSV and MATLAB downloads in the browser.
      {
        id: 'export.ybus',
        label: 'Admittance matrix (Ybus)…',
        description:
          'The bus admittance matrix of the loaded case, as sparse triplets: read it, filter and sort it, and download it as CSV or as a MATLAB file.',
        group: 'export',
        keywords: ['ybus', 'admittance', 'matrix', 'sparse', 'matlab', 'csv', 'network'],
        action: () => useYbusDialogStore.getState().openDialog(),
        when: () => sessionId !== null && topology !== null,
        unavailableReason: () =>
          sessionScopeDisabled ? null : 'Open a case first: the matrix is of the loaded case.',
      },

      // ---- view ----------------------------------------------------------
      // v3 Unit 2 — IDE-style pane toggles. Each command mirrors a
      // TopBar icon button; both surfaces call the same layout-store
      // action so click + shortcut paths are interchangeable. The
      // ⌘B / ⌘J / ⌘\ choices match VS Code's defaults so users
      // muscle-memorying from another editor land where they expect.
      {
        id: 'view.toggleLeftSidebar',
        label: 'Toggle left sidebar',
        group: 'view',
        keywords: ['sidebar', 'left', 'panel', 'toggle', 'show', 'hide', 'cases'],
        action: () => {
          useLayoutStore.getState().toggleLeftSidebar();
        },
        shortcut: SHORTCUTS.toggleLeftSidebar,
      },
      // The two tabs of the left sidebar. Each always opens: it shows the
      // sidebar when that is hidden, and leaves the results view, which has
      // no sidebar.
      {
        id: 'view.openProject',
        label: 'Open Project',
        description:
          'The left sidebar on its Project tab: the open case, its disturbances, the saved cases and the snapshots.',
        group: 'view',
        keywords: ['project', 'case', 'saved', 'recent', 'snapshots', 'disturbances', 'sidebar'],
        action: () => {
          const layout = useLayoutStore.getState();
          layout.setResultsViewActive(false);
          layout.showLeftSidebarTab('project');
        },
        focusAfter: () => document.querySelector('[data-testid="left-sidebar-tab-project"]'),
      },
      {
        id: 'view.openComponents',
        label: 'Open Components',
        description:
          'The left sidebar on its Components tab: the searchable list of what can be added to a system.',
        group: 'view',
        keywords: ['components', 'library', 'palette', 'catalog', 'models', 'add', 'sidebar'],
        action: () => {
          const layout = useLayoutStore.getState();
          layout.setResultsViewActive(false);
          layout.showLeftSidebarTab('components');
        },
        focusAfter: () => document.querySelector('[data-testid="left-sidebar-tab-components"]'),
      },
      {
        id: 'view.toggleBottomDrawer',
        label: 'Toggle bottom drawer',
        group: 'view',
        keywords: ['drawer', 'bottom', 'panel', 'toggle', 'show', 'hide', 'results', 'data'],
        action: () => {
          // Toggle + clear unread atomically so opening the drawer
          // via ⌘J dismisses the unread-results dot the same way a
          // mouse click on the BottomDrawerToggle does.
          const { toggleBottomDrawer, clearDrawerUnread } = useLayoutStore.getState();
          toggleBottomDrawer();
          clearDrawerUnread();
        },
        shortcut: SHORTCUTS.toggleBottomDrawer,
      },
      {
        id: 'view.toggleRightInspector',
        label: 'Toggle inspector',
        group: 'view',
        keywords: ['inspector', 'right', 'panel', 'toggle', 'show', 'hide', 'properties'],
        action: () => {
          useLayoutStore.getState().toggleRightInspector();
        },
        shortcut: SHORTCUTS.toggleRightInspector,
      },
      // v3.1 Unit 11 — Activity panel. Opens/expands the BottomDrawer onto
      // the Activity tab (Active sub-tab) so the user can watch in-flight
      // jobs + the failure/retry history. ⌘⇧J mirrors the ⌘J drawer toggle
      // but is unconditional-open (it always reveals Activity rather than
      // toggling the drawer shut). Clearing the unread bit matches the ⌘J
      // path so the BottomDrawerToggle badge dismisses on open.
      {
        id: 'view.toggleActivityPanel',
        label: 'Open Activity panel',
        group: 'view',
        keywords: ['activity', 'jobs', 'running', 'progress', 'panel', 'drawer', 'tasks'],
        action: () => {
          const layout = useLayoutStore.getState();
          layout.setActiveBottomDrawerTab('activity');
          layout.setActivityPanelTab('active');
          layout.setBottomDrawerCollapsed(false);
          layout.clearDrawerUnread();
        },
        shortcut: 'meta+shift+j, ctrl+shift+j',
      },
      // What ANDES said while a command ran: opens the BottomDrawer onto the
      // Messages tab (warnings and errors first). Always opens, like Activity.
      {
        id: 'view.openMessages',
        label: 'Open Messages',
        group: 'view',
        keywords: ['messages', 'warnings', 'errors', 'log', 'andes', 'console', 'output', 'drawer'],
        action: () => {
          const layout = useLayoutStore.getState();
          layout.setResultsViewActive(false);
          layout.setActiveBottomDrawerTab('messages');
          layout.setBottomDrawerCollapsed(false);
          layout.clearDrawerUnread();
        },
      },
      // Two of the power flows kept, side by side: opens the BottomDrawer onto
      // the Analysis tab's Compare sub-tab. Offered once a power flow has
      // converged; the tab says what to do while there is only one to compare.
      {
        id: 'view.comparePflow',
        label: 'Compare power flows',
        group: 'view',
        keywords: [
          'compare',
          'difference',
          'diff',
          'delta',
          'power flow',
          'pf',
          'a vs b',
          'before',
        ],
        action: openPflowComparePanel,
        when: () => hasPflowHistory,
      },
      // The PTDF, LODF, Ybus or incidence matrix of the loaded case, built by
      // the Sienna engine. Listed greyed out for an engine without the op:
      // the matrices are a feature a user would look for, and the reason says
      // where the ANDES equivalent is.
      {
        id: 'analysis.network-matrices',
        label: 'Network matrices…',
        description:
          'The PTDF, LODF, Ybus or incidence matrix of the loaded case, built by the Sienna engine: a table labelled by element key, searchable, downloadable as CSV.',
        group: 'view',
        keywords: [
          'matrix',
          'matrices',
          'ptdf',
          'lodf',
          'ybus',
          'admittance',
          'incidence',
          'sienna',
          'network',
        ],
        action: () => useNetworkMatrixStore.getState().openDialog(),
        when: () => networkMatricesAvailable && topology !== null,
        unavailableReason: () => {
          if (sessionId === null) return null;
          if (!networkMatricesAvailable) {
            return 'Network matrices are built by the Sienna engine; an ANDES session has the Ybus dialog.';
          }
          return 'Open a case first: the matrix is of the loaded case.';
        },
      },
      // Two results documents side by side: two kept runs, or a results
      // document file for either side. Always offered: two files need no run.
      {
        id: 'view.compareResults',
        label: 'Compare results…',
        description:
          'Two results side by side: the operating point first, then per quantity and element the largest and RMS difference against tolerances you can change, and the eigenvalue modes matched side by side.',
        group: 'view',
        keywords: [
          'compare',
          'difference',
          'diff',
          'delta',
          'results',
          'runs',
          'tolerance',
          'eigenvalues',
          'a vs b',
        ],
        action: () => useCompareViewStore.getState().openCompareView(),
      },
      // v3.1 — full-space results view. Toggles
      // ``useLayoutStore.resultsViewActive``, which makes the AppShell
      // short-circuit the diagram + inspector + drawer and render the
      // dedicated ResultsView instead ("results in a new page, hide the
      // system and its parameters"). Mirrors the ResultsViewToggle button
      // so click + shortcut paths are interchangeable. ⌘⇧M is free —
      // ⌘M is unbound and ⌘⇧S/⌘⇧Z are taken but not the M variant.
      // Deliberately NOT auto-entered on Run; the user opts in.
      {
        id: 'view.toggle-results-view',
        label: 'Toggle results view',
        group: 'view',
        keywords: [
          'results',
          'view',
          'maximize',
          'fullscreen',
          'plot',
          'analysis',
          'page',
          'hide diagram',
        ],
        action: () => {
          useLayoutStore.getState().toggleResultsView();
        },
        shortcut: SHORTCUTS.toggleResultsView,
      },
      // The diagram's own viewport and layout, acted on through the canvas bridge
      // in `store/sld.ts` (the canvas holds the React Flow instance and the
      // layout). Both are also in the diagram's right-click menu.
      {
        id: 'view.fit',
        label: 'Fit view',
        group: 'view',
        keywords: ['fit', 'zoom', 'centre', 'center', 'frame', 'viewport', 'diagram', 'sld'],
        action: () => __requestSldCommand('fit-view'),
        when: () => diagramVisible,
      },
      {
        id: 'view.reset-layout',
        label: 'Reset to auto-layout',
        group: 'view',
        keywords: ['layout', 'reset', 'auto', 'arrange', 'positions', 'drag', 'diagram', 'sld'],
        action: () => __requestSldCommand('reset-layout'),
        when: () => diagramVisible,
      },
      // Tidy diagram routes the lines and transformers again and moves
      // nothing; Tidy and re-layout also lines the buses up on the grid and
      // puts the devices back beside them. Either is one step for Undo. They
      // are a button and a menu above the diagram too, and in its right-click
      // menu.
      {
        id: 'view.tidy',
        label: 'Tidy diagram',
        description: `Routes the lines and transformers again, all together: at right angles, clear of the buses, the devices and each other, with as few crossings as it finds. ${TIDY_KEEP_RULE} Nothing is moved, and Undo takes it back in one step.`,
        group: 'view',
        keywords: [
          'tidy',
          'clean',
          'route',
          'reroute',
          'lines',
          'crossings',
          'orthogonal',
          'arrange',
          'diagram',
          'sld',
        ],
        action: () => __requestSldCommand('tidy'),
        when: () => diagramVisible && !diagramLocked,
        unavailableReason: () =>
          diagramVisible && diagramLocked
            ? 'The diagram is locked. Unlock it with the padlock at its bottom left.'
            : null,
      },
      {
        id: 'view.tidy-relayout',
        label: 'Tidy and re-layout diagram',
        description:
          'Tidies the lines after moving things: the buses onto the grid and into line with their neighbours, and each generator, load and shunt back beside its bus. Undo takes it back in one step.',
        group: 'view',
        keywords: [
          'tidy',
          'layout',
          're-layout',
          'relayout',
          'arrange',
          'grid',
          'line up',
          'clean',
          'diagram',
          'sld',
        ],
        action: () => __requestSldCommand('tidy-relayout'),
        when: () => diagramVisible && !diagramLocked,
      },
      // A line or a transformer drawn on the diagram: the canvas then asks for
      // the two buses, by a click on each or a drag from one to the other,
      // and places the branch as a draft. The buttons over the top left
      // corner of the diagram and the right-click menu of a bus do the same.
      ...(
        [
          ['line', 'Draw line between two buses', 'A line'],
          ['transformer', 'Draw transformer between two buses', 'A transformer'],
        ] as const
      ).map<Command>(([noun, label, subject]) => ({
        id: `view.draw-${noun}`,
        label,
        description: `Asks for two buses on the diagram: click the one it starts from and then the one it goes to, or drag from one to the other. ${subject} is placed between them as a draft, dashed, and is in the system once its form in the Inspector is filled in and added.`,
        group: 'view',
        keywords: [
          'draw',
          'connect',
          'wire',
          'branch',
          'add',
          noun,
          'bus',
          'drag',
          'diagram',
          'sld',
        ],
        action: () => __requestSldCommand(`draw-${noun}`),
        when: () => diagramVisible && !diagramLocked && (topology?.buses.length ?? 0) >= 2,
        unavailableReason: () =>
          !diagramVisible
            ? null
            : diagramLocked
              ? 'The diagram is locked. Unlock it with the padlock at its bottom left.'
              : 'It runs between two buses, and this system has fewer. Add buses first.',
      })),
      // A line that was moved by hand (click it on the diagram for its
      // handles) is left alone by a tidy. This gives all of them back to the
      // automatic routing in one step, which Undo takes back.
      {
        id: 'view.reset-manual-routes',
        label:
          manualRouteCount > 0
            ? `Reset manual routes (${manualRouteCount})`
            : 'Reset manual routes',
        description:
          'Gives every line, transformer and device connector whose route was drawn by hand back to the automatic routing. Undo takes it back in one step. To draw a route by hand, click a line on the diagram and drag its runs and bends.',
        group: 'view',
        keywords: [
          'route',
          'manual',
          'by hand',
          'reset',
          'bend',
          'line',
          'reroute',
          'automatic',
          'diagram',
          'sld',
        ],
        action: () => __requestSldCommand('reset-manual-routes'),
        when: () => diagramVisible && !diagramLocked && manualRouteCount > 0,
        unavailableReason: () =>
          !diagramVisible
            ? null
            : diagramLocked
              ? 'The diagram is locked. Unlock it with the padlock at its bottom left.'
              : 'No line is routed by hand. Click a line on the diagram and drag its runs and bends to draw its route.',
      },
      {
        id: 'view.snap-to-grid',
        label: snapToGrid ? 'Snap to grid: turn off' : 'Snap to grid: turn on',
        description:
          'With snap on, a bus or device you drag or move with the arrow keys lands on the grid of the background dots.',
        group: 'view',
        keywords: ['snap', 'grid', 'align', 'drag', 'nudge', 'diagram', 'sld'],
        action: () => useLayoutStore.getState().toggleSldSnapToGrid(),
        when: () => diagramVisible,
      },
      // Align and Distribute act on the buses and devices picked together on
      // the diagram (a box drawn with Shift held, or clicks with Ctrl held),
      // so they are listed once two are picked (three for Distribute).
      ...(['left', 'centre', 'right', 'top', 'middle', 'bottom'] as const).map<Command>(
        (mode: AlignMode) => ({
          id: `view.align-${mode}`,
          label: `${ALIGN_LABEL[mode]} (${pickedCount} picked)`,
          group: 'view',
          keywords: ['align', 'line up', mode, 'selection', 'picked', 'diagram', 'sld'],
          action: () => __requestSldCommand(`align-${mode}`),
          when: () => diagramVisible && !diagramLocked && pickedCount >= 2,
        }),
      ),
      ...(['horizontal', 'vertical'] as const).map<Command>((axis: DistributeAxis) => ({
        id: `view.distribute-${axis}`,
        label: `${DISTRIBUTE_LABEL[axis]} (${pickedCount} picked)`,
        group: 'view',
        keywords: ['distribute', 'space', 'evenly', 'gaps', axis, 'selection', 'picked', 'sld'],
        action: () => __requestSldCommand(`distribute-${axis}`),
        when: () => diagramVisible && !diagramLocked && pickedCount >= 3,
      })),
      // How the connector of a generator, load or shunt to its bus is drawn.
      // The canvas keeps the choice with the layout.
      {
        id: 'view.connectors-straight',
        label: 'Draw device connectors straight',
        group: 'view',
        keywords: ['connector', 'stub', 'straight', 'diagonal', 'line', 'diagram', 'sld'],
        action: () => __requestSldCommand('connectors-straight'),
        when: () => diagramVisible,
      },
      {
        id: 'view.connectors-elbow',
        label: 'Draw device connectors with a right angle',
        group: 'view',
        keywords: [
          'connector',
          'stub',
          'elbow',
          'right angle',
          'orthogonal',
          'bend',
          'diagram',
          'sld',
        ],
        action: () => __requestSldCommand('connectors-elbow'),
        when: () => diagramVisible,
      },

      // ---- navigation ----------------------------------------------------
      // Sequence shortcut "g h" — opens the run-history drawer.
      // Mirrors the "g s" pattern for the snapshot dialog. Always
      // surfaced (the drawer renders its own empty state if there
      // are no runs yet). It opens on the list of runs, whatever the
      // drawer was last set to show (`openRunHistory`).
      {
        id: 'navigation.history',
        label: 'Open run history',
        description:
          'The time-domain runs kept in this browser, also after the page is reloaded: pin one to plot it, rename or delete it.',
        group: 'navigation',
        keywords: ['history', 'runs', 'drawer', 'past', 'earlier', 'kept', 'pin', 'reload'],
        action: openRunHistory,
        shortcut: 'g>h',
      },
      // Opens the History drawer with the run's name ready to type, the same
      // field as the pencil on its row. Offered while there is a run to name.
      {
        id: 'navigation.rename-run',
        label: 'Rename run…',
        group: 'navigation',
        keywords: ['rename', 'name', 'label', 'title', 'run', 'history', 'legend', 'tds'],
        action: () => {
          if (renameTargetRunId !== null) startRenamingRun(renameTargetRunId);
        },
        when: () => renameTargetRunId !== null,
      },
      // Unit 11 — SLD node search. The action posts to the
      // `subscribeOpenSldSearch` channel exposed by `store/sld.ts`;
      // `SldNodeSearch` subscribes once on mount and flips its local
      // Radix Popover open state. The actual `meta+/` keybind is
      // wired inside `SldCanvas` (so it scopes to the canvas mount
      // rather than firing globally even when no case is loaded);
      // declaring the shortcut here is purely for the cheatsheet +
      // palette display.
      {
        id: 'navigation.focusSearch',
        label: 'Search nodes…',
        group: 'navigation',
        // The search finds an element by what it is, so the words for that
        // lead here too: "exciter" in the palette offers the search.
        keywords: [
          'search',
          'find',
          'node',
          'bus',
          'jump',
          'pan',
          'machine',
          'controller',
          'exciter',
          'governor',
        ],
        action: () => __requestOpenSldSearch(),
        shortcut: SHORTCUTS.searchNodes,
      },
      {
        id: 'navigation.panToBus',
        label: 'Pan to bus…',
        group: 'navigation',
        keywords: ['pan', 'goto', 'bus', 'centre', 'center', 'jump'],
        action: () => __requestOpenSldSearch(),
      },
      // Unit 15 — EIG scatter view controls. The action posts to the
      // ``eigViewBus`` micro-bus; ``EIGScatter`` subscribes once on
      // mount and reacts. They change the plot of an eigenvalue result, so
      // they are greyed out with the way to get one until there is one. When
      // the EIG sub-mode isn't mounted the commands fire a no-op. They sit in
      // the navigation bucket because the equivalent "view" group would be a
      // single-member section in the palette.
      {
        id: 'navigation.eig-reset-zoom',
        label: 'Reset EIG zoom',
        group: 'navigation',
        keywords: ['eig', 'eigenvalue', 'zoom', 'reset', 'view', 'scatter'],
        action: requestEigViewReset,
        when: () => hasEigResult,
        unavailableReason: () => EIG_VIEW_NEEDS_A_RESULT,
      },
      {
        id: 'navigation.eig-toggle-log',
        label: 'Toggle EIG log scale',
        group: 'navigation',
        keywords: ['eig', 'eigenvalue', 'log', 'scale', 'axis', 'scatter'],
        action: requestEigLogToggle,
        when: () => hasEigResult,
        unavailableReason: () => EIG_VIEW_NEEDS_A_RESULT,
      },

      // ---- run controls --------------------------------------------------
      // ⌘Enter / Ctrl+Enter — run whichever routine is currently
      // marked active in the Run menu. Re-uses the same path that the
      // per-routine commands do (`runRoutine`), so it starts the routine
      // and the analyze sub-mode + drawer tab align after the dispatch.
      // There is always SOME active routine (defaults to PFlow), but "again"
      // is of a run: until the routine has run it is greyed out and says so,
      // and the Run menu (which lists every routine) starts it the first time.
      {
        id: 'run.active-routine',
        label: `Run again: ${ROUTINE_NAME[activeRoutine]}`,
        description:
          'Starts the routine that was last chosen in the Run menu or the palette (the ticked one), as its own command does.',
        group: 'run',
        keywords: ['run', 'active', 'go', 'again', 'repeat', activeRoutine],
        action: () => {
          if (activeRoutine === 'sweep') {
            handleSelectRoutine(activeRoutine);
            __requestPaletteDialog('sweep');
            return;
          }
          runRoutine(activeRoutine);
        },
        when: () => activeRoutineHasRun,
        unavailableReason: () => runAgainNeedsARun(activeRoutine),
        shortcut: 'meta+enter, ctrl+enter',
      },

      // ---- help ----------------------------------------------------------
      // Palette open/close — registered so the binding shows up in
      // the cheatsheet. The actual ⌘K hotkey is wired separately at
      // AppShell with `enableOnFormTags: ['INPUT', 'TEXTAREA']` so it
      // fires inside text inputs (the one global shortcut that does);
      // the binding here uses the project default and so won't
      // double-fire from inside an input — `<GlobalShortcuts />` and
      // the AppShell registration target the same key but the latter
      // is the one that wins inside form tags.
      {
        id: 'help.command-palette',
        label: 'Open command palette',
        group: 'help',
        keywords: ['palette', 'search', 'commands', 'k'],
        action: togglePalette,
        shortcut: SHORTCUTS.commandPalette,
      },
      {
        id: 'help.shortcuts',
        label: 'Show keyboard shortcuts',
        group: 'help',
        keywords: ['shortcuts', 'cheatsheet', 'help', 'keys'],
        action: toggleCheatsheet,
        shortcut: SHORTCUTS.cheatsheet,
      },
      // ANDES's own documentation of every model it ships. It needs only a
      // session, like the catalogue it lists. Read via getState, as the theme
      // toggle does, so the registry's subscription set is unchanged.
      {
        id: 'help.model-doc',
        label: 'Model documentation...',
        description:
          "Every model ANDES ships, by group, with ANDES's own documentation of each: parameters, variables and equations.",
        group: 'help',
        keywords: [
          'model',
          'documentation',
          'docs',
          'help',
          'andes',
          'parameters',
          'equations',
          'reference',
        ],
        action: () => useModelDocStore.getState().openDialog(),
        when: () => sessionId !== null,
      },
      // Dark-mode cycle (Unit 12). Cycles light → dark → system →
      // light via the theme slice. We read the action via
      // ``useThemeStore.getState().cycleTheme()`` so the closure
      // doesn't need a hook subscription — the slice's cycleTheme
      // identity is stable, but reading via getState keeps the
      // action call site uniform with the other store-driven
      // commands and avoids needing to add the theme store to
      // ``useCommandRegistry``'s subscription set (the registry
      // doesn't need to re-render when the theme changes).
      {
        id: 'help.dark-mode',
        label: 'Toggle dark mode',
        group: 'help',
        keywords: ['dark', 'light', 'theme', 'mode', 'system'],
        action: () => {
          useThemeStore.getState().cycleTheme();
        },
        // Not Ctrl/Cmd+D: that is the browser's Bookmark.
        shortcut: SHORTCUTS.toggleTheme,
      },
    ];

    // ---- filter + assert no duplicate IDs -----------------------------
    const seen = new Set<string>();
    for (const cmd of all) {
      if (seen.has(cmd.id)) {
        // Surface this as a hard error in dev — duplicate IDs would
        // silently break the testid contract + cmdk's own internal
        // de-duplication (cmdk requires unique `value`s per item).
        throw new Error(`Duplicate command id: ${cmd.id}`);
      }
      seen.add(cmd.id);
    }

    const menu: MenuCommand[] = [];
    const available: Command[] = [];
    for (const cmd of all) {
      if (cmd.when ? cmd.when() : true) {
        available.push(cmd);
        menu.push({ ...cmd, unavailable: null });
        continue;
      }
      const reason = cmd.unavailableReason?.() ?? null;
      if (reason !== null) menu.push({ ...cmd, unavailable: reason });
    }
    return { available, menu };
    // `caseSelection`, `isPfRunning`, `lastPfRun` aren't listed
    // directly — they feed the derived `*Disabled` / `eigBlocked`
    // gates which ARE in the deps. Re-listing the upstream sources
    // would be redundant; ESLint's exhaustive-deps rule flags them
    // as unnecessary, hence the narrower list below.
  }, [
    sessionId,
    topology,
    activeRoutine,
    openAddPanel,
    openSnapshotSave,
    openSnapshotLoad,
    openReportDialog,
    openBundleDialog,
    setActiveRoutine,
    setAnalyzeSubMode,
    setActiveCpfSubMode,
    togglePalette,
    openPalettePage,
    openExampleCasesDialog,
    toggleCheatsheet,
    startRenamingRun,
    renameTargetRunId,
    reloadMutation,
    undoMutation,
    redoMutation,
    elementUndo,
    elementRedo,
    parameterUndo,
    parameterRedo,
    undoRedoPending,
    committed,
    saveTarget,
    saveOpenCase,
    editMode,
    setEditMode,
    cloneInitialized,
    cloneUndoMutation,
    cloneRedoMutation,
    cloneResetMutation,
    editGateDisabled,
    sessionScopeDisabled,
    reportDisabled,
    reloadDisabled,
    eigBlocked,
    hasPflowHistory,
    hasReportContent,
    hasEigResult,
    activeRoutineHasRun,
    abortableRun,
    abortMutation,
    diagramVisible,
    networkMatricesAvailable,
    // Not only through `diagramVisible`: the figure says which of the three
    // reasons it has for not being there to draw.
    resultsViewActive,
    diagramHeld,
    layoutUndoLabel,
    layoutRedoLabel,
    diagramLocked,
    pickedCount,
    manualRouteCount,
    snapToGrid,
  ]);
}

/** Say what an undo took back: the topology that came back names it as its `redo`. */
function noteUndone(topology: TopologySummary): void {
  if (topology.redo != null) toast.info(`Undone: ${describeStep(topology.redo)}`);
}

/** Say what a redo put back: the topology that came back names it as its `undo`. */
function noteRedone(topology: TopologySummary): void {
  if (topology.undo != null) toast.info(`Redone: ${describeStep(topology.undo)}`);
}

/** Say why the substrate refused an undo or a redo, in its own words. */
function noteRefused(title: string, err: unknown): void {
  const description =
    err instanceof ProblemDetailsError
      ? (err.detail ?? err.title)
      : err instanceof Error
        ? err.message
        : undefined;
  toast.error(title, { description });
}

/** What a routine is called in a sentence about it. */
export const ROUTINE_NAME: Record<RunRoutine, string> = {
  pflow: 'Power flow (PF)',
  tds: 'Time-domain simulation (TDS)',
  eig: 'Eigenvalue analysis (EIG)',
  cpf: 'Continuation power flow (CPF)',
  se: 'State estimation (SE)',
  sweep: 'Parameter sweep',
};

/**
 * What the command of each routine is called in the Run menu and the palette.
 * One that says Run starts the routine; the sweep opens its dialog first.
 */
const ROUTINE_COMMAND_LABEL: Record<RunRoutine, string> = {
  pflow: 'Run power flow (PF)',
  tds: 'Run time-domain simulation (TDS)',
  eig: 'Run eigenvalue analysis (EIG)',
  cpf: 'Run continuation power flow (CPF)',
  se: 'Run state estimation (SE)',
  sweep: 'Parameter sweep…',
};

/**
 * Why Run eigenvalue analysis is greyed out in the Run menu and the palette, each
 * with what to do first.
 */
export const EIG_NEEDS_A_CASE =
  'Open a case first. Eigenvalues are of a solved operating point, so a power flow comes before them.';
export const EIG_NEEDS_A_POWER_FLOW =
  'Run a power flow first: eigenvalues are of the solved operating point.';
export const EIG_NEEDS_DYNAMIC_DATA =
  'Needs dynamic-model data, and this case has none. Open it with a .dyr file, or add a GENROU or GENCLS generator.';

/**
 * Why Reset EIG zoom and Toggle EIG log scale are greyed out until the eigenvalue analysis has
 * run: they change the plot of its eigenvalues.
 */
export const EIG_VIEW_NEEDS_A_RESULT =
  'Run the eigenvalue analysis first: these change the plot of its eigenvalues, and there is none yet.';

/**
 * Why Run again is greyed out until the routine the Run menu has ticked has run: it repeats a
 * run, and the first one is started from the Run menu, which lists every routine.
 */
function runAgainNeedsARun(routine: RunRoutine): string {
  return `${ROUTINE_NAME[routine]} has not been run in this session, so there is nothing to run again. Start it from the Run menu first.`;
}

/** The hover text of each: what choosing it does, and where the result shows. */
const ROUTINE_COMMAND_HINT: Record<RunRoutine, string> = {
  pflow:
    'Solves the power flow now, as the Run button does in PF mode. The values show on the diagram and in the tables; the options are under Analysis, then PF.',
  tds: 'Starts a time-domain run now, as the Run button does in TDS mode, with the settings under Analysis, then TDS, and the disturbances of the left sidebar. The plot opens under Analysis, then Plot.',
  eig: `Opens Analysis, then EIG, and runs the eigenvalue analysis of the solved operating point. ${EIG_THEN_RELOAD}`,
  cpf: 'Opens Analysis, then CPF, and runs the continuation power flow with the options that tab shows.',
  se: 'Opens Analysis, then SE, and runs the state estimation on the measurements generated there.',
  sweep:
    'Opens the parameter sweep dialog, where the parameter and its values are chosen. Nothing is run before that.',
};

/**
 * Search-synonym buckets per routine. Kept beside the registry so
 * adding a new routine + its aliases is one edit.
 */
function keywordsForRoutine(routine: RunRoutine): string[] {
  switch (routine) {
    case 'pflow':
      return ['pf', 'power flow', 'load flow', 'pflow'];
    case 'tds':
      return ['tds', 'time domain', 'transient', 'simulate'];
    case 'eig':
      return ['eig', 'eigen', 'modal', 'stability', 'small signal'];
    case 'cpf':
      return ['cpf', 'continuation', 'voltage stability', 'pv curve', 'nose'];
    case 'se':
      return ['se', 'state estimation', 'estimator'];
    case 'sweep':
      return ['sweep', 'parameter', 'batch', 'monte'];
  }
}

// ---------------------------------------------------------------------------
// Palette → local-dialog bridge.
//
// A handful of dialogs (PMU placement, Profile import, Save System
// modal, Bundle import, Reload confirmation, Sweep dialog) are owned
// by `useState` inside their respective components rather than by a
// Zustand slice. To open them from the palette we expose a tiny
// pub-sub channel that any component can subscribe to. The owner
// component subscribes once on mount and toggles its local state when
// a matching event fires; the palette's `action` posts the event.
//
// This keeps the existing dialog ownership intact (no need to lift
// every dialog into Zustand) while still giving the palette a single
// uniform open path.
// ---------------------------------------------------------------------------

export type PaletteDialogKey =
  | 'pmu'
  | 'profile'
  | 'save-system'
  | 'export-case'
  | 'import-bundle'
  | 'reload-confirm'
  | 'sweep'
  | 'save-as-custom';

type Listener = (key: PaletteDialogKey) => void;

const listeners: Set<Listener> = new Set();

export function __requestPaletteDialog(key: PaletteDialogKey): void {
  for (const l of listeners) l(key);
}

/**
 * Subscribe to palette-driven dialog open requests. Returns an
 * unsubscribe function. Components owning a local dialog should
 * subscribe once on mount and toggle their `useState` when their key
 * fires.
 */
export function subscribePaletteDialog(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
