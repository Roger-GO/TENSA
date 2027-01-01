import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { RightSidebar } from '@/components/shell/RightSidebar';
import { DEFAULT_LAYOUT, useLayoutStore } from '@/store/layout';
import { useCaseStore } from '@/store/case';
import { useSldStore } from '@/store/sld';

vi.mock('@/components/analyses/AnalysisPanel', () => ({
  AnalysisPanel: () => <input aria-label="Analysis option" defaultValue="kept text" />,
}));
vi.mock('@/components/inspector/RightInspector', () => ({
  RightInspector: () => <div data-testid="inspector-stub" />,
}));

beforeEach(() => {
  useLayoutStore.setState({ ...DEFAULT_LAYOUT });
  useCaseStore.setState({ selectedElement: null });
  useSldStore.setState({ selectedNodeId: null });
});
afterEach(() => cleanup());

describe('right sidebar', () => {
  it('shows Analysis and Properties and keeps a hidden form mounted', async () => {
    const user = userEvent.setup();
    render(<RightSidebar />);
    const input = await screen.findByRole('textbox', { name: 'Analysis option' });
    await user.type(input, 'abc');
    await user.click(screen.getByTestId('right-sidebar-tab-properties'));
    expect(await screen.findByTestId('inspector-stub')).toBeInTheDocument();
    expect(input).toHaveValue('kept textabc');
    expect(screen.getByTestId('right-sidebar-tab-content-analysis')).toHaveAttribute('hidden');
  });

  it('selection shows Properties and letting it go restores the previous tab', async () => {
    render(<RightSidebar />);
    await screen.findByRole('textbox', { name: 'Analysis option' });
    act(() => useSldStore.getState().setSelectedNodeId('draft-1'));
    expect(useLayoutStore.getState().rightSidebarTab).toBe('properties');
    act(() => useSldStore.getState().setSelectedNodeId(null));
    expect(useLayoutStore.getState().rightSidebarTab).toBe('analysis');
  });

  it('an action that opens Analysis also opens a collapsed sidebar', () => {
    useLayoutStore.setState({ rightInspectorCollapsed: true });
    render(<RightSidebar />);
    act(() => useLayoutStore.getState().showRightSidebarTab('analysis'));
    expect(useLayoutStore.getState()).toMatchObject({
      rightSidebarTab: 'analysis',
      rightInspectorCollapsed: false,
    });
  });
});
