import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { act, cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { BottomDrawerToggle } from '@/components/shell/BottomDrawerToggle';
import { ResultsDrawerToggle } from '@/components/shell/ResultsDrawerToggle';
import { DEFAULT_LAYOUT, useLayoutStore } from '@/store/layout';

beforeEach(() => {
  window.localStorage.clear();
  useLayoutStore.setState({ ...DEFAULT_LAYOUT });
});
afterEach(() => cleanup());

describe('System and Results toggles', () => {
  it('toggles only the System bar', async () => {
    const user = userEvent.setup();
    render(<BottomDrawerToggle />);
    await user.click(screen.getByTestId('top-bar-toggle-drawer'));
    expect(useLayoutStore.getState()).toMatchObject({
      bottomDrawerCollapsed: true,
      resultsCollapsed: true,
      leftSidebarCollapsed: false,
      rightInspectorCollapsed: false,
    });
    await user.click(screen.getByTestId('top-bar-toggle-drawer'));
    expect(useLayoutStore.getState().bottomDrawerCollapsed).toBe(false);
  });

  it('gives each bar a picture of its own, the same open and shut', () => {
    const drawn = (testId: string) => screen.getByTestId(testId).querySelector('svg')!.innerHTML;
    render(
      <>
        <BottomDrawerToggle />
        <ResultsDrawerToggle />
      </>,
    );
    const system = drawn('top-bar-toggle-drawer');
    const results = drawn('top-bar-toggle-results');
    expect(system).not.toBe(results);
    act(() => useLayoutStore.setState({ bottomDrawerCollapsed: true, resultsCollapsed: false }));
    expect(drawn('top-bar-toggle-drawer')).toBe(system);
    expect(drawn('top-bar-toggle-results')).toBe(results);
  });

  it('shows unread results on the Results toggle and clears them when opened', async () => {
    const user = userEvent.setup();
    useLayoutStore.setState({ drawerHasUnreadResults: true, resultsCollapsed: true });
    render(<ResultsDrawerToggle />);
    expect(screen.getByTestId('top-bar-toggle-results-unread-dot')).toBeInTheDocument();
    expect(screen.getByTestId('top-bar-toggle-results').title).toContain('Ctrl+Shift+J');
    await user.click(screen.getByTestId('top-bar-toggle-results'));
    expect(useLayoutStore.getState()).toMatchObject({
      resultsCollapsed: false,
      drawerHasUnreadResults: false,
      bottomDrawerCollapsed: false,
    });
    expect(screen.queryByTestId('top-bar-toggle-results-unread-dot')).toBeNull();
  });
});
