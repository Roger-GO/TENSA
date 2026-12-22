import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { act, cleanup, renderHook } from '@testing-library/react';
import type { CpfResult, EigResult, PflowResult, SeResult } from '@/api/types';
import { useResultsArrival } from '@/lib/useResultsArrival';
import { useAnalyzeStore } from '@/store/analyze';
import { DEFAULT_LAYOUT, useLayoutStore } from '@/store/layout';
import { usePflowStore } from '@/store/pflow';

const PF = { converged: true, bus_voltages: {} } as unknown as PflowResult;

beforeEach(() => {
  useLayoutStore.setState({ ...DEFAULT_LAYOUT, resultsCollapsed: true, activeResultsTab: 'plot' });
});

afterEach(() => {
  cleanup();
  useAnalyzeStore.setState({ eigResult: null, cpfResult: null, seResult: null });
  usePflowStore.setState({ lastRun: null });
  useLayoutStore.setState({ ...DEFAULT_LAYOUT });
});

describe('where a result shows as it arrives', () => {
  it.each([
    ['eig', { eigResult: {} as EigResult }],
    ['cpf', { cpfResult: {} as CpfResult }],
    ['se', { seResult: {} as SeResult }],
  ] as const)('opens a closed Results bar on %s, which shows nowhere else', (tab, result) => {
    renderHook(() => useResultsArrival());
    act(() => useAnalyzeStore.setState(result));
    expect(useLayoutStore.getState().activeResultsTab).toBe(tab);
    expect(useLayoutStore.getState().resultsCollapsed).toBe(false);
  });

  it('leaves a closed bar closed for a power flow, and marks it', () => {
    renderHook(() => useResultsArrival());
    act(() => usePflowStore.setState({ lastRun: PF }));
    const layout = useLayoutStore.getState();
    expect(layout.resultsCollapsed).toBe(true);
    expect(layout.drawerHasUnreadResults).toBe(true);
    expect(layout.activeResultsTab).toBe('pf');
  });

  it('brings the power flow forward in an open bar, with no mark', () => {
    useLayoutStore.setState({ resultsCollapsed: false });
    renderHook(() => useResultsArrival());
    act(() => usePflowStore.setState({ lastRun: PF }));
    expect(useLayoutStore.getState().activeResultsTab).toBe('pf');
    expect(useLayoutStore.getState().drawerHasUnreadResults).toBe(false);
  });

  it('does nothing for a result that is cleared, or once the shell is gone', () => {
    usePflowStore.setState({ lastRun: PF });
    const { unmount } = renderHook(() => useResultsArrival());
    act(() => usePflowStore.setState({ lastRun: null }));
    unmount();
    act(() => useAnalyzeStore.setState({ eigResult: {} as EigResult }));
    const layout = useLayoutStore.getState();
    expect(layout.activeResultsTab).toBe('plot');
    expect(layout.resultsCollapsed).toBe(true);
    expect(layout.drawerHasUnreadResults).toBe(false);
  });
});
