/**
 * The shell layout, kept in localStorage under ``tensa:layout-v1``.
 *
 * The System bar holds the element tables. The Results bar holds everything a
 * run answers, and the right sidebar holds analysis setup and the inspector.
 * Stored values are checked while reading: an unknown tab or an invalid number
 * falls back to that field's default.
 */
import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';
import type { JobKind } from '@/store/jobs';

export type BottomDrawerTab =
  | 'buses'
  | 'lines'
  | 'transformers'
  | 'generators'
  | 'loads'
  | 'shunts'
  | 'machines'
  | 'exciters'
  | 'governors'
  | 'others';

export const BOTTOM_DRAWER_TABS: readonly BottomDrawerTab[] = [
  'buses',
  'lines',
  'transformers',
  'generators',
  'loads',
  'shunts',
  'machines',
  'exciters',
  'governors',
  'others',
] as const;

export type ResultsTab =
  'plot' | 'pf' | 'eig' | 'cpf' | 'se' | 'engines' | 'violations' | 'activity' | 'messages';

export const RESULTS_TABS: readonly ResultsTab[] = [
  'plot',
  'pf',
  'eig',
  'cpf',
  'se',
  'engines',
  'violations',
  'activity',
  'messages',
] as const;

export type RightSidebarTab = 'analysis' | 'properties';
export const RIGHT_SIDEBAR_TABS: readonly RightSidebarTab[] = ['analysis', 'properties'] as const;

export type LeftSidebarTab = 'project' | 'components';
export const LEFT_SIDEBAR_TABS: readonly LeftSidebarTab[] = ['project', 'components'] as const;

export function isLeftSidebarTab(value: unknown): value is LeftSidebarTab {
  return (LEFT_SIDEBAR_TABS as readonly unknown[]).includes(value);
}
export function isBottomDrawerTab(value: unknown): value is BottomDrawerTab {
  return (BOTTOM_DRAWER_TABS as readonly unknown[]).includes(value);
}
export function isResultsTab(value: unknown): value is ResultsTab {
  return (RESULTS_TABS as readonly unknown[]).includes(value);
}
export function isRightSidebarTab(value: unknown): value is RightSidebarTab {
  return (RIGHT_SIDEBAR_TABS as readonly unknown[]).includes(value);
}

export type ActivityPanelTab = 'active' | 'history';
export const ACTIVITY_PANEL_TABS: readonly ActivityPanelTab[] = ['active', 'history'] as const;
export type HistoryKindFilter = 'runs' | 'all' | JobKind;

export interface LayoutState {
  leftSidebarCollapsed: boolean;
  setLeftSidebarCollapsed: (collapsed: boolean) => void;
  toggleLeftSidebar: () => void;
  leftSidebarWidthPct: number;
  setLeftSidebarWidthPct: (pct: number) => void;
  leftSidebarTab: LeftSidebarTab;
  setLeftSidebarTab: (tab: LeftSidebarTab) => void;
  showLeftSidebarTab: (tab: LeftSidebarTab) => void;

  bottomDrawerCollapsed: boolean;
  setBottomDrawerCollapsed: (collapsed: boolean) => void;
  toggleBottomDrawer: () => void;
  bottomDrawerHeightPct: number;
  setBottomDrawerHeightPct: (pct: number) => void;
  activeBottomDrawerTab: BottomDrawerTab;
  setActiveBottomDrawerTab: (tab: BottomDrawerTab) => void;

  activeResultsTab: ResultsTab;
  setActiveResultsTab: (tab: ResultsTab) => void;
  resultsCollapsed: boolean;
  setResultsCollapsed: (collapsed: boolean) => void;
  toggleResults: () => void;
  resultsHeightPct: number;
  setResultsHeightPct: (pct: number) => void;
  showResultsTab: (tab: ResultsTab) => void;
  /** Whether the comparison inside Power flow results is expanded. */
  pflowCompareOpen: boolean;
  setPflowCompareOpen: (open: boolean) => void;
  drawerHasUnreadResults: boolean;
  setDrawerHasUnreadResults: (has: boolean) => void;
  clearDrawerUnread: () => void;

  rightInspectorCollapsed: boolean;
  setRightInspectorCollapsed: (collapsed: boolean) => void;
  toggleRightInspector: () => void;
  rightInspectorWidthPct: number;
  setRightInspectorWidthPct: (pct: number) => void;
  rightSidebarTab: RightSidebarTab;
  setRightSidebarTab: (tab: RightSidebarTab) => void;
  showRightSidebarTab: (tab: RightSidebarTab) => void;

  activityPanelTab: ActivityPanelTab;
  setActivityPanelTab: (tab: ActivityPanelTab) => void;
  activityPanelCollapsed: boolean;
  setActivityPanelCollapsed: (collapsed: boolean) => void;
  toggleActivityPanel: () => void;
  selectedJobId: string | null;
  setSelectedJobId: (id: string | null) => void;
  historyKindFilter: HistoryKindFilter;
  setHistoryKindFilter: (filter: HistoryKindFilter) => void;
  resultsViewActive: boolean;
  setResultsViewActive: (active: boolean) => void;
  toggleResultsView: () => void;
  sldSnapToGrid: boolean;
  setSldSnapToGrid: (snap: boolean) => void;
  toggleSldSnapToGrid: () => void;
  drawerLoweredForDiagram: boolean;
  setDrawerLoweredForDiagram: (lowered: boolean) => void;
}

export const DEFAULT_LAYOUT: Pick<
  LayoutState,
  | 'leftSidebarCollapsed'
  | 'leftSidebarWidthPct'
  | 'leftSidebarTab'
  | 'bottomDrawerCollapsed'
  | 'bottomDrawerHeightPct'
  | 'rightInspectorCollapsed'
  | 'rightInspectorWidthPct'
  | 'rightSidebarTab'
  | 'activeBottomDrawerTab'
  | 'activeResultsTab'
  | 'resultsCollapsed'
  | 'resultsHeightPct'
  | 'pflowCompareOpen'
  | 'drawerHasUnreadResults'
  | 'activityPanelTab'
  | 'activityPanelCollapsed'
  | 'selectedJobId'
  | 'historyKindFilter'
  | 'resultsViewActive'
  | 'sldSnapToGrid'
  | 'drawerLoweredForDiagram'
> = {
  leftSidebarCollapsed: false,
  leftSidebarWidthPct: 20,
  leftSidebarTab: 'project',
  bottomDrawerCollapsed: false,
  bottomDrawerHeightPct: 35,
  rightInspectorCollapsed: false,
  rightInspectorWidthPct: 25,
  rightSidebarTab: 'analysis',
  activeBottomDrawerTab: 'buses',
  activeResultsTab: 'pf',
  resultsCollapsed: true,
  resultsHeightPct: 35,
  pflowCompareOpen: false,
  drawerHasUnreadResults: false,
  activityPanelTab: 'active',
  activityPanelCollapsed: true,
  selectedJobId: null,
  historyKindFilter: 'runs',
  resultsViewActive: false,
  sldSnapToGrid: false,
  drawerLoweredForDiagram: false,
};

export const LAYOUT_STORAGE_KEY = 'tensa:layout-v1';
const MIN_DIAGRAM_PCT = 20;
const MIN_BAR_PCT = 10;

/** Open one bar by taking height from the other first, leaving the diagram 20%. */
function openingBar(
  heights: { results: number; system: number },
  opened: 'results' | 'system',
): { results: number; system: number } {
  let { results, system } = heights;
  const excess = results + system - (100 - MIN_DIAGRAM_PCT);
  if (excess <= 0) return { results, system };
  if (opened === 'results') {
    const taken = Math.min(excess, Math.max(0, system - MIN_BAR_PCT));
    system -= taken;
    results -= excess - taken;
  } else {
    const taken = Math.min(excess, Math.max(0, results - MIN_BAR_PCT));
    results -= taken;
    system -= excess - taken;
  }
  return { results, system };
}

export const useLayoutStore = create<LayoutState>()(
  persist(
    (set) => ({
      ...DEFAULT_LAYOUT,
      setLeftSidebarCollapsed: (collapsed) => set({ leftSidebarCollapsed: collapsed }),
      toggleLeftSidebar: () =>
        set((state) => ({ leftSidebarCollapsed: !state.leftSidebarCollapsed })),
      setLeftSidebarWidthPct: (pct) => set({ leftSidebarWidthPct: pct }),
      setLeftSidebarTab: (tab) => set({ leftSidebarTab: tab }),
      showLeftSidebarTab: (tab) => set({ leftSidebarTab: tab, leftSidebarCollapsed: false }),

      setBottomDrawerCollapsed: (collapsed) =>
        set((state) => {
          if (collapsed) return { bottomDrawerCollapsed: true };
          const heights = openingBar(
            { results: state.resultsHeightPct, system: state.bottomDrawerHeightPct },
            'system',
          );
          return {
            bottomDrawerCollapsed: false,
            resultsHeightPct: heights.results,
            bottomDrawerHeightPct: heights.system,
          };
        }),
      toggleBottomDrawer: () =>
        set((state) => {
          if (!state.bottomDrawerCollapsed) return { bottomDrawerCollapsed: true };
          const heights = openingBar(
            { results: state.resultsHeightPct, system: state.bottomDrawerHeightPct },
            'system',
          );
          return {
            bottomDrawerCollapsed: false,
            resultsHeightPct: heights.results,
            bottomDrawerHeightPct: heights.system,
          };
        }),
      setBottomDrawerHeightPct: (pct) => set({ bottomDrawerHeightPct: pct }),
      setActiveBottomDrawerTab: (tab) => set({ activeBottomDrawerTab: tab }),

      setActiveResultsTab: (tab) => set({ activeResultsTab: tab }),
      setResultsCollapsed: (collapsed) =>
        set((state) => {
          if (collapsed) return { resultsCollapsed: true };
          const heights = openingBar(
            { results: state.resultsHeightPct, system: state.bottomDrawerHeightPct },
            'results',
          );
          return {
            resultsCollapsed: false,
            resultsHeightPct: heights.results,
            bottomDrawerHeightPct: heights.system,
            drawerHasUnreadResults: false,
          };
        }),
      toggleResults: () =>
        set((state) => {
          if (!state.resultsCollapsed) return { resultsCollapsed: true };
          const heights = openingBar(
            { results: state.resultsHeightPct, system: state.bottomDrawerHeightPct },
            'results',
          );
          return {
            resultsCollapsed: false,
            resultsHeightPct: heights.results,
            bottomDrawerHeightPct: heights.system,
            drawerHasUnreadResults: false,
          };
        }),
      setResultsHeightPct: (pct) => set({ resultsHeightPct: pct }),
      showResultsTab: (tab) =>
        set((state) => {
          const heights = openingBar(
            { results: state.resultsHeightPct, system: state.bottomDrawerHeightPct },
            'results',
          );
          return {
            activeResultsTab: tab,
            resultsCollapsed: false,
            resultsHeightPct: heights.results,
            bottomDrawerHeightPct: heights.system,
            drawerHasUnreadResults: false,
          };
        }),
      setPflowCompareOpen: (open) => set({ pflowCompareOpen: open }),
      setDrawerHasUnreadResults: (has) => set({ drawerHasUnreadResults: has }),
      clearDrawerUnread: () => set({ drawerHasUnreadResults: false }),

      setRightInspectorCollapsed: (collapsed) => set({ rightInspectorCollapsed: collapsed }),
      toggleRightInspector: () =>
        set((state) => ({ rightInspectorCollapsed: !state.rightInspectorCollapsed })),
      setRightInspectorWidthPct: (pct) => set({ rightInspectorWidthPct: pct }),
      setRightSidebarTab: (tab) => set({ rightSidebarTab: tab }),
      showRightSidebarTab: (tab) => set({ rightSidebarTab: tab, rightInspectorCollapsed: false }),

      setActivityPanelTab: (tab) => set({ activityPanelTab: tab }),
      setActivityPanelCollapsed: (collapsed) => set({ activityPanelCollapsed: collapsed }),
      toggleActivityPanel: () =>
        set((state) => ({ activityPanelCollapsed: !state.activityPanelCollapsed })),
      setSelectedJobId: (id) => set({ selectedJobId: id }),
      setHistoryKindFilter: (filter) => set({ historyKindFilter: filter }),
      setResultsViewActive: (active) => set({ resultsViewActive: active }),
      toggleResultsView: () => set((state) => ({ resultsViewActive: !state.resultsViewActive })),
      setSldSnapToGrid: (snap) => set({ sldSnapToGrid: snap }),
      toggleSldSnapToGrid: () => set((state) => ({ sldSnapToGrid: !state.sldSnapToGrid })),
      setDrawerLoweredForDiagram: (lowered) => set({ drawerLoweredForDiagram: lowered }),
    }),
    {
      name: LAYOUT_STORAGE_KEY,
      storage: createJSONStorage(() => localStorage),
      partialize: (state) => ({
        leftSidebarCollapsed: state.leftSidebarCollapsed,
        leftSidebarWidthPct: state.leftSidebarWidthPct,
        leftSidebarTab: state.leftSidebarTab,
        bottomDrawerCollapsed: state.bottomDrawerCollapsed,
        bottomDrawerHeightPct: state.bottomDrawerHeightPct,
        rightInspectorCollapsed: state.rightInspectorCollapsed,
        rightInspectorWidthPct: state.rightInspectorWidthPct,
        rightSidebarTab: state.rightSidebarTab,
        activeBottomDrawerTab: state.activeBottomDrawerTab,
        activeResultsTab: state.activeResultsTab,
        resultsCollapsed: state.resultsCollapsed,
        resultsHeightPct: state.resultsHeightPct,
        drawerHasUnreadResults: state.drawerHasUnreadResults,
        activityPanelTab: state.activityPanelTab,
        activityPanelCollapsed: state.activityPanelCollapsed,
        selectedJobId: state.selectedJobId,
        historyKindFilter: state.historyKindFilter,
        sldSnapToGrid: state.sldSnapToGrid,
        drawerLoweredForDiagram: state.drawerLoweredForDiagram,
      }),
      merge: (persisted, current) => ({ ...current, ...readPersistedLayout(persisted) }),
    },
  ),
);

function bool(value: unknown, fallback: boolean): boolean {
  return typeof value === 'boolean' ? value : fallback;
}
function pct(value: unknown, fallback: number): number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 100
    ? value
    : fallback;
}

/** Read both the current payload and the tab names used by the previous shell. */
function readPersistedLayout(persisted: unknown): Partial<LayoutState> {
  if (persisted === null || typeof persisted !== 'object') return {};
  const value = persisted as Record<string, unknown>;
  const oldSub = value.activeAnalysisSubTab;
  const migratedResults = isResultsTab(oldSub) ? oldSub : oldSub === 'tds' ? 'plot' : 'pf';
  const oldBottom = value.activeBottomDrawerTab;
  const oldResultsTab =
    oldBottom === 'activity' || oldBottom === 'messages' || oldBottom === 'violations'
      ? oldBottom
      : null;
  return {
    leftSidebarCollapsed: bool(value.leftSidebarCollapsed, DEFAULT_LAYOUT.leftSidebarCollapsed),
    leftSidebarWidthPct: pct(value.leftSidebarWidthPct, DEFAULT_LAYOUT.leftSidebarWidthPct),
    leftSidebarTab: isLeftSidebarTab(value.leftSidebarTab)
      ? value.leftSidebarTab
      : DEFAULT_LAYOUT.leftSidebarTab,
    bottomDrawerCollapsed: bool(value.bottomDrawerCollapsed, DEFAULT_LAYOUT.bottomDrawerCollapsed),
    bottomDrawerHeightPct: pct(value.bottomDrawerHeightPct, DEFAULT_LAYOUT.bottomDrawerHeightPct),
    rightInspectorCollapsed: bool(
      value.rightInspectorCollapsed,
      DEFAULT_LAYOUT.rightInspectorCollapsed,
    ),
    rightInspectorWidthPct: pct(
      value.rightInspectorWidthPct,
      DEFAULT_LAYOUT.rightInspectorWidthPct,
    ),
    rightSidebarTab: isRightSidebarTab(value.rightSidebarTab)
      ? value.rightSidebarTab
      : DEFAULT_LAYOUT.rightSidebarTab,
    activeBottomDrawerTab: isBottomDrawerTab(oldBottom)
      ? oldBottom
      : DEFAULT_LAYOUT.activeBottomDrawerTab,
    activeResultsTab: isResultsTab(value.activeResultsTab)
      ? value.activeResultsTab
      : (oldResultsTab ?? migratedResults),
    resultsCollapsed: bool(value.resultsCollapsed, DEFAULT_LAYOUT.resultsCollapsed),
    resultsHeightPct: pct(value.resultsHeightPct, DEFAULT_LAYOUT.resultsHeightPct),
    drawerHasUnreadResults: bool(
      value.drawerHasUnreadResults,
      DEFAULT_LAYOUT.drawerHasUnreadResults,
    ),
    activityPanelTab:
      value.activityPanelTab === 'history' || value.activityPanelTab === 'active'
        ? value.activityPanelTab
        : DEFAULT_LAYOUT.activityPanelTab,
    activityPanelCollapsed: bool(
      value.activityPanelCollapsed,
      DEFAULT_LAYOUT.activityPanelCollapsed,
    ),
    selectedJobId: typeof value.selectedJobId === 'string' ? value.selectedJobId : null,
    historyKindFilter:
      typeof value.historyKindFilter === 'string'
        ? (value.historyKindFilter as HistoryKindFilter)
        : DEFAULT_LAYOUT.historyKindFilter,
    // Whatever an earlier visit left: a page opens on the diagram, never on results it has not.
    resultsViewActive: false,
    sldSnapToGrid: bool(value.sldSnapToGrid, DEFAULT_LAYOUT.sldSnapToGrid),
    drawerLoweredForDiagram: bool(
      value.drawerLoweredForDiagram,
      DEFAULT_LAYOUT.drawerLoweredForDiagram,
    ),
  };
}
