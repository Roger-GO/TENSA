import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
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
