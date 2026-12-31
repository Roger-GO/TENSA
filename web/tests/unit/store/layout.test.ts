import { beforeEach, describe, expect, it } from 'vitest';
import {
  BOTTOM_DRAWER_TABS,
  DEFAULT_LAYOUT,
  LAYOUT_STORAGE_KEY,
  RESULTS_TABS,
  RIGHT_SIDEBAR_TABS,
  isBottomDrawerTab,
  isResultsTab,
  isRightSidebarTab,
  useLayoutStore,
} from '@/store/layout';

beforeEach(() => {
  window.localStorage.clear();
  useLayoutStore.setState({ ...DEFAULT_LAYOUT });
});

describe('layout defaults and tab lists', () => {
  it('has the System, Results and right-sidebar tabs in their display order', () => {
    expect(BOTTOM_DRAWER_TABS).toEqual([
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
    ]);
    expect(RESULTS_TABS).toEqual([
      'plot',
      'pf',
      'eig',
      'cpf',
      'se',
      'engines',
      'violations',
      'activity',
      'messages',
    ]);
    expect(RIGHT_SIDEBAR_TABS).toEqual(['analysis', 'properties']);
    expect(RESULTS_TABS.every(isResultsTab)).toBe(true);
    expect(BOTTOM_DRAWER_TABS.every(isBottomDrawerTab)).toBe(true);
    expect(RIGHT_SIDEBAR_TABS.every(isRightSidebarTab)).toBe(true);
    expect(isResultsTab('compare')).toBe(false);
    expect(isBottomDrawerTab('analysis')).toBe(false);
    expect(isRightSidebarTab('inspector')).toBe(false);
  });

  it('starts Results collapsed on Power flow and the sidebar on Analysis', () => {
    expect(useLayoutStore.getState()).toMatchObject({
      activeResultsTab: 'pf',
      resultsCollapsed: true,
      resultsHeightPct: 35,
      rightSidebarTab: 'analysis',
      drawerHasUnreadResults: false,
    });
  });
});

describe('layout actions', () => {
  it('shows a result, opens its bar and clears its unread mark', () => {
    useLayoutStore.setState({ drawerHasUnreadResults: true });
    useLayoutStore.getState().showResultsTab('eig');
    expect(useLayoutStore.getState()).toMatchObject({
      activeResultsTab: 'eig',
      resultsCollapsed: false,
      drawerHasUnreadResults: false,
    });
  });

  it('toggles Results independently of System', () => {
    useLayoutStore.getState().toggleResults();
    expect(useLayoutStore.getState()).toMatchObject({
      resultsCollapsed: false,
      bottomDrawerCollapsed: false,
    });
    useLayoutStore.getState().toggleResults();
    expect(useLayoutStore.getState().resultsCollapsed).toBe(true);
    expect(useLayoutStore.getState().bottomDrawerCollapsed).toBe(false);
  });

  it('shows Analysis or Properties and opens the right sidebar', () => {
    useLayoutStore.setState({ rightInspectorCollapsed: true });
    useLayoutStore.getState().showRightSidebarTab('properties');
    expect(useLayoutStore.getState()).toMatchObject({
      rightSidebarTab: 'properties',
      rightInspectorCollapsed: false,
    });
    useLayoutStore.getState().setRightSidebarTab('analysis');
    expect(useLayoutStore.getState().rightSidebarTab).toBe('analysis');
  });

  it('opening Results takes height from System first and leaves the diagram 20 percent', () => {
    useLayoutStore.setState({
      resultsCollapsed: true,
      resultsHeightPct: 60,
      bottomDrawerHeightPct: 35,
    });
    useLayoutStore.getState().showResultsTab('pf');
    expect(useLayoutStore.getState().resultsHeightPct).toBe(60);
    expect(useLayoutStore.getState().bottomDrawerHeightPct).toBe(20);
    expect(
      useLayoutStore.getState().resultsHeightPct + useLayoutStore.getState().bottomDrawerHeightPct,
    ).toBe(80);
  });

  it('opening System takes height from Results first', () => {
    useLayoutStore.setState({
      bottomDrawerCollapsed: true,
      resultsHeightPct: 60,
      bottomDrawerHeightPct: 35,
    });
    useLayoutStore.getState().setBottomDrawerCollapsed(false);
    expect(useLayoutStore.getState().resultsHeightPct).toBe(45);
    expect(useLayoutStore.getState().bottomDrawerHeightPct).toBe(35);
  });
});

describe('layout persistence', () => {
  it('round-trips the new fields', async () => {
    useLayoutStore.getState().showResultsTab('messages');
    useLayoutStore.getState().showRightSidebarTab('properties');
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState()).toMatchObject({
      activeResultsTab: 'messages',
      resultsCollapsed: false,
      rightSidebarTab: 'properties',
    });
  });

  it('migrates the old analysis tabs and ignores unknown stored values', async () => {
    window.localStorage.setItem(
      LAYOUT_STORAGE_KEY,
      JSON.stringify({
        state: {
          activeAnalysisSubTab: 'tds',
          activeBottomDrawerTab: 'analysis',
          rightSidebarTab: 'unknown',
          resultsHeightPct: 'tall',
        },
        version: 0,
      }),
    );
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState()).toMatchObject({
      activeResultsTab: 'plot',
      activeBottomDrawerTab: 'buses',
      rightSidebarTab: 'analysis',
      resultsHeightPct: 35,
    });
  });

  it('migrates Activity from the old System tab list', async () => {
    window.localStorage.setItem(
      LAYOUT_STORAGE_KEY,
      JSON.stringify({ state: { activeBottomDrawerTab: 'activity' }, version: 0 }),
    );
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState()).toMatchObject({
      activeResultsTab: 'activity',
      activeBottomDrawerTab: 'buses',
    });
  });

  it('falls back to defaults for malformed JSON', async () => {
    window.localStorage.setItem(LAYOUT_STORAGE_KEY, 'not-json{');
    await useLayoutStore.persist.rehydrate();
    expect(useLayoutStore.getState()).toMatchObject({
      activeResultsTab: 'pf',
      resultsCollapsed: true,
      rightSidebarTab: 'analysis',
    });
  });
});
