/**
 * Tests for `<GlobalShortcuts />` / `useGlobalShortcuts` (Unit 10 of
 * the v2.0 polish plan).
 *
 * Wire-up scenarios:
 *  - A command-with-shortcut registered in the registry has its
 *    `action` invoked when the keypress fires globally.
 *  - The same keypress does NOT fire while focus is on an editable
 *    element (auto-skip via the wrapper's default).
 *  - The cheatsheet store flips when `?` is pressed (edge: this
 *    binding is registered at AppShell, not via the registry — see
 *    the AppShell scenario below).
 *  - Sequence shortcut "g s" fires when both keys arrive within the
 *    1s timeout, and does NOT fire when they arrive too far apart.
 *  - Bindings managed by AppShell (meta+k, ?) are SKIPPED by
 *    `<GlobalShortcuts />` to prevent double-fire.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';

import { GlobalShortcuts } from '@/lib/useGlobalShortcuts';
import { useShortcutCheatsheetStore } from '@/store/shortcutCheatsheet';
import { useCommandPaletteStore } from '@/store/commandPalette';
import { useHistoryStore } from '@/store/history';
import { useSnapshotStore } from '@/store/snapshot';
import { useRunModeStore } from '@/store/runMode';
import { useSessionStore } from '@/store/session';
import { useCaseStore } from '@/store/case';
import { usePflowStore } from '@/store/pflow';
import { useAnalyzeStore } from '@/store/analyze';
import { useThemeStore } from '@/store/theme';
import { DEFAULT_LAYOUT, useLayoutStore } from '@/store/layout';
import { parseSessionId, parseWorkspacePath } from '@/api/types';
import type { EditStep, EigResult, TopologySummary, PflowResult } from '@/api/types';

// Undo and Redo send a request each; stand-ins show which key sent which.
let MOCK_TOPOLOGY: TopologySummary | null = null;
const undoMutate = vi.hoisted(() => vi.fn());
const redoMutate = vi.hoisted(() => vi.fn());
vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return {
    ...actual,
    useCurrentTopology: () => MOCK_TOPOLOGY,
    useUndoLastEdit: () => ({ mutateAsync: undoMutate, isPending: false }),
    useRedoEdit: () => ({ mutateAsync: redoMutate, isPending: false }),
  };
});

/** What the eigenvalue analysis leaves in the analyze store, for a test that needs a result. */
const AN_EIG_RESULT: EigResult = {
  engine: 'andes',
  eigenvalues: [],
  damping_ratios: [],
  frequencies_hz: [],
  mode_count: 0,
  state_count: 0,
  state_names: [],
  tds_initialized: false,
};

function emptyTopology(): TopologySummary {
  return {
    state: 'pre-setup',
    buses: [],
    lines: [],
    transformers: [],
    generators: [],
    loads: [],
    shunts: [],
  };
}

function withProviders(ui: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{ui}</QueryClientProvider>;
}

/**
 * Dispatch a keyboard event the same way `react-hotkeys-hook` listens
 * for one — see the wrapper-level test in `useHotkeys.test.ts` for the
 * rationale (the lib subscribes via `document.addEventListener` and
 * keys off `event.code`).
 */
function pressKey(key: string, code: string, target: EventTarget = document): void {
  const event = new KeyboardEvent('keydown', {
    key,
    code,
    bubbles: true,
    cancelable: true,
  });
  act(() => {
    target.dispatchEvent(event);
  });
}

beforeEach(() => {
  MOCK_TOPOLOGY = emptyTopology();
  for (const mutate of [undoMutate, redoMutate]) {
    mutate.mockReset();
    mutate.mockResolvedValue(emptyTopology());
  }
  useShortcutCheatsheetStore.setState({ open: false });
  useCommandPaletteStore.setState({ open: false });
  useHistoryStore.getState().reset();
  useSessionStore.setState({
    sessionId: parseSessionId('test-session'),
    recoveryInProgress: false,
    recoveryFailed: false,
    recoveryAttempts: [],
    recoveryStuckSince: null,
  });
  useCaseStore.setState({
    selection: {
      primaryPath: parseWorkspacePath('cases/ieee14.raw'),
      addfiles: [],
    },
    topology: null,
    layoutSidecar: null,
    selectedElement: null,
    addPanelOpen: false,
    addPanelKind: null,
    addPanelDirty: false,
    dragOverrides: {},
    pendingDependents: [],
  });
  useSnapshotStore.getState().reset();
  useRunModeStore.setState({ activeRoutine: 'pflow' });
  // PF converged so EIG / other PF-gated commands surface (keeps the
  // registry stable across tests).
  usePflowStore.setState({
    lastRun: {
      converged: true,
      iterations: 4,
      max_mismatch: 1e-9,
      buses: [],
    } as unknown as PflowResult,
    isRunning: false,
    error: null,
  });
  if (document.activeElement instanceof HTMLElement) {
    document.activeElement.blur();
  }
  window.localStorage.clear();
  useLayoutStore.setState({ ...DEFAULT_LAYOUT });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe('<GlobalShortcuts /> — single-key bindings', () => {
  it('opens the run-history drawer when "g h" is pressed', () => {
    render(withProviders(<GlobalShortcuts />));
    expect(useHistoryStore.getState().drawerOpen).toBe(false);
    // Sequence: g, then h within the 1s window.
    pressKey('g', 'KeyG');
    pressKey('h', 'KeyH');
    expect(useHistoryStore.getState().drawerOpen).toBe(true);
  });

  it('opens the snapshot save dialog when "g s" is pressed', () => {
    render(withProviders(<GlobalShortcuts />));
    expect(useSnapshotStore.getState().saveDialogOpen).toBe(false);
    pressKey('g', 'KeyG');
    pressKey('s', 'KeyS');
    expect(useSnapshotStore.getState().saveDialogOpen).toBe(true);
  });

  it('cycles the theme when ⌘⇧L is pressed (Unit 12)', () => {
    useThemeStore.setState({
      themePreference: 'light',
      resolvedTheme: 'light',
      persistFailed: false,
    });
    render(withProviders(<GlobalShortcuts />));
    const event = new KeyboardEvent('keydown', {
      key: 'L',
      code: 'KeyL',
      metaKey: true,
      shiftKey: true,
      bubbles: true,
      cancelable: true,
    });
    act(() => {
      document.dispatchEvent(event);
    });
    expect(useThemeStore.getState().themePreference).toBe('dark');
  });

  it('leaves ⌘D to the browser (its Bookmark key)', () => {
    useThemeStore.setState({
      themePreference: 'light',
      resolvedTheme: 'light',
      persistFailed: false,
    });
    render(withProviders(<GlobalShortcuts />));
    for (const mod of [{ metaKey: true }, { ctrlKey: true }]) {
      const event = new KeyboardEvent('keydown', {
        key: 'd',
        code: 'KeyD',
        bubbles: true,
        cancelable: true,
        ...mod,
      });
      act(() => {
        document.dispatchEvent(event);
      });
      expect(event.defaultPrevented).toBe(false);
    }
    expect(useThemeStore.getState().themePreference).toBe('light');
  });

  it('runs the active routine again when ⌘Enter is pressed, once it has run', () => {
    // The default active routine is `pflow`. After ⌘Enter, the
    // run.active-routine command's `action` calls `handleSelectRoutine`
    // which selects the routine and opens the Analysis tab of the right
    // sidebar. Switch to `eig` so the test has an observable side
    // effect. The command repeats a run, so the eigenvalue analysis has
    // one (see the test below for a key pressed before that).
    const setSubMode = vi.fn();
    const origSetSubMode = useAnalyzeStore.getState().setSubMode;
    act(() => {
      useAnalyzeStore.setState({ setSubMode });
      useLayoutStore.setState({ rightSidebarTab: 'properties', rightInspectorCollapsed: true });
      useRunModeStore.setState({ activeRoutine: 'eig' });
      useAnalyzeStore.setState({ eigResult: AN_EIG_RESULT });
    });
    try {
      render(withProviders(<GlobalShortcuts />));
      const event = new KeyboardEvent('keydown', {
        key: 'Enter',
        code: 'Enter',
        metaKey: true,
        bubbles: true,
        cancelable: true,
      });
      act(() => {
        document.dispatchEvent(event);
      });
      expect(setSubMode).toHaveBeenCalledWith('eig');
      expect(useLayoutStore.getState().rightSidebarTab).toBe('analysis');
      expect(useLayoutStore.getState().rightInspectorCollapsed).toBe(false);
    } finally {
      act(() => {
        useAnalyzeStore.setState({ setSubMode: origSetSubMode, eigResult: null });
      });
    }
  });
});

describe('<GlobalShortcuts /> — ⌘Enter before a run', () => {
  it('does nothing while the ticked routine has not run: there is nothing to run again', () => {
    const setSubMode = vi.fn();
    const origSetSubMode = useAnalyzeStore.getState().setSubMode;
    act(() => {
      useAnalyzeStore.setState({ setSubMode, eigResult: null });
      useRunModeStore.setState({ activeRoutine: 'eig', runRequest: null });
    });
    try {
      render(withProviders(<GlobalShortcuts />));
      const event = new KeyboardEvent('keydown', {
        key: 'Enter',
        code: 'Enter',
        metaKey: true,
        bubbles: true,
        cancelable: true,
      });
      act(() => {
        document.dispatchEvent(event);
      });
      expect(setSubMode).not.toHaveBeenCalled();
      expect(useRunModeStore.getState().runRequest).toBeNull();
    } finally {
      act(() => useAnalyzeStore.setState({ setSubMode: origSetSubMode }));
    }
  });
});

describe('<GlobalShortcuts /> — editable-element auto-skip', () => {
  it('does NOT open the snapshot dialog when "g s" is pressed inside an input', () => {
    render(withProviders(<GlobalShortcuts />));
    const input = document.createElement('input');
    document.body.appendChild(input);
    input.focus();
    try {
      expect(document.activeElement).toBe(input);
      pressKey('g', 'KeyG', input);
      pressKey('s', 'KeyS', input);
      expect(useSnapshotStore.getState().saveDialogOpen).toBe(false);
    } finally {
      input.remove();
    }
  });
});

describe('<GlobalShortcuts /> — sequence timeout', () => {
  it('"g s" within 500ms fires the snapshot dialog', () => {
    vi.useFakeTimers();
    render(withProviders(<GlobalShortcuts />));
    pressKey('g', 'KeyG');
    act(() => {
      vi.advanceTimersByTime(500);
    });
    pressKey('s', 'KeyS');
    expect(useSnapshotStore.getState().saveDialogOpen).toBe(true);
  });

  it('"g s" with > 1s gap does NOT fire (sequence resets)', () => {
    vi.useFakeTimers();
    render(withProviders(<GlobalShortcuts />));
    pressKey('g', 'KeyG');
    act(() => {
      vi.advanceTimersByTime(1500);
    });
    pressKey('s', 'KeyS');
    expect(useSnapshotStore.getState().saveDialogOpen).toBe(false);
  });
});

describe('<GlobalShortcuts /> — AppShell-managed bindings', () => {
  it('does NOT register `?` (cheatsheet binding lives in AppShell)', () => {
    render(withProviders(<GlobalShortcuts />));
    pressKey('?', 'Slash');
    // Without AppShell mounting its own `useHotkeys('?', ...)`, the
    // cheatsheet should stay closed — confirms `<GlobalShortcuts />`
    // skips the AppShell-managed binding.
    expect(useShortcutCheatsheetStore.getState().open).toBe(false);
  });

  it('does NOT register `meta+k` (palette binding lives in AppShell)', () => {
    render(withProviders(<GlobalShortcuts />));
    const event = new KeyboardEvent('keydown', {
      key: 'k',
      code: 'KeyK',
      metaKey: true,
      bubbles: true,
      cancelable: true,
    });
    act(() => {
      document.dispatchEvent(event);
    });
    expect(useCommandPaletteStore.getState().open).toBe(false);
  });
});

describe('<GlobalShortcuts /> — v3 Unit 2 view toggles', () => {
  it('⌘B toggles the left sidebar', () => {
    render(withProviders(<GlobalShortcuts />));
    expect(useLayoutStore.getState().leftSidebarCollapsed).toBe(false);
    const event = new KeyboardEvent('keydown', {
      key: 'b',
      code: 'KeyB',
      metaKey: true,
      bubbles: true,
      cancelable: true,
    });
    act(() => {
      document.dispatchEvent(event);
    });
    expect(useLayoutStore.getState().leftSidebarCollapsed).toBe(true);
  });

  it('⌘J toggles the System bar', () => {
    useLayoutStore.setState({ bottomDrawerCollapsed: true });
    render(withProviders(<GlobalShortcuts />));
    const event = new KeyboardEvent('keydown', {
      key: 'j',
      code: 'KeyJ',
      metaKey: true,
      bubbles: true,
      cancelable: true,
    });
    act(() => {
      document.dispatchEvent(event);
    });
    expect(useLayoutStore.getState().bottomDrawerCollapsed).toBe(false);
  });

  it('⌘\\ toggles the right inspector', () => {
    render(withProviders(<GlobalShortcuts />));
    expect(useLayoutStore.getState().rightInspectorCollapsed).toBe(false);
    const event = new KeyboardEvent('keydown', {
      key: '\\',
      code: 'Backslash',
      metaKey: true,
      bubbles: true,
      cancelable: true,
    });
    act(() => {
      document.dispatchEvent(event);
    });
    expect(useLayoutStore.getState().rightInspectorCollapsed).toBe(true);
  });

  it('does NOT fire ⌘B when focus is inside a text input', () => {
    render(withProviders(<GlobalShortcuts />));
    const input = document.createElement('input');
    document.body.appendChild(input);
    input.focus();
    try {
      expect(document.activeElement).toBe(input);
      const event = new KeyboardEvent('keydown', {
        key: 'b',
        code: 'KeyB',
        metaKey: true,
        bubbles: true,
        cancelable: true,
      });
      act(() => {
        input.dispatchEvent(event);
      });
      expect(useLayoutStore.getState().leftSidebarCollapsed).toBe(false);
    } finally {
      input.remove();
    }
  });
});

describe('<GlobalShortcuts /> — Undo and Redo', () => {
  const DELETE: EditStep = { op: 'delete', model: 'Line', idx: 'Line_4', params: [], also: 0 };

  function press(
    key: string,
    code: string,
    mods: KeyboardEventInit,
    target: EventTarget = document,
  ): KeyboardEvent {
    const event = new KeyboardEvent('keydown', {
      key,
      code,
      bubbles: true,
      cancelable: true,
      ...mods,
    });
    act(() => {
      target.dispatchEvent(event);
    });
    return event;
  }

  it('Ctrl+Z and Cmd+Z take the last change back', () => {
    MOCK_TOPOLOGY = { ...emptyTopology(), undo: DELETE };
    render(withProviders(<GlobalShortcuts />));
    press('z', 'KeyZ', { ctrlKey: true });
    press('z', 'KeyZ', { metaKey: true });
    expect(undoMutate).toHaveBeenCalledTimes(2);
    expect(redoMutate).not.toHaveBeenCalled();
  });

  it.each(['option', 'radio'])('Ctrl+Z works with the focus on an element of role %s', (role) => {
    MOCK_TOPOLOGY = { ...emptyTopology(), undo: DELETE };
    render(
      withProviders(
        <>
          <GlobalShortcuts />
          <div data-testid="picked" />
        </>,
      ),
    );
    // As a browser reflects the attribute, which is what the library reads.
    const picked = screen.getByTestId('picked');
    picked.setAttribute('role', role);
    Object.defineProperty(picked, 'role', { value: role });
    press('z', 'KeyZ', { ctrlKey: true }, picked);
    expect(undoMutate).toHaveBeenCalledTimes(1);
  });

  it('Ctrl+Shift+Z, Cmd+Shift+Z and Ctrl+Y each put it back', () => {
    MOCK_TOPOLOGY = { ...emptyTopology(), redo: DELETE };
    render(withProviders(<GlobalShortcuts />));
    press('Z', 'KeyZ', { ctrlKey: true, shiftKey: true });
    expect(redoMutate).toHaveBeenCalledTimes(1);
    press('Z', 'KeyZ', { metaKey: true, shiftKey: true });
    expect(redoMutate).toHaveBeenCalledTimes(2);
    // The Redo key of Windows, which a press out of habit reaches for.
    const event = press('y', 'KeyY', { ctrlKey: true });
    expect(redoMutate).toHaveBeenCalledTimes(3);
    expect(redoMutate).toHaveBeenLastCalledWith('test-session');
    expect(event.defaultPrevented).toBe(true);
    expect(undoMutate).not.toHaveBeenCalled();
  });

  it('leaves Cmd+Y to the browser, which opens its history with it', () => {
    MOCK_TOPOLOGY = { ...emptyTopology(), redo: DELETE };
    render(withProviders(<GlobalShortcuts />));
    const event = press('y', 'KeyY', { metaKey: true });
    expect(redoMutate).not.toHaveBeenCalled();
    expect(event.defaultPrevented).toBe(false);
  });

  it('leaves Ctrl+Y alone while there is nothing to put back', () => {
    MOCK_TOPOLOGY = { ...emptyTopology(), undo: DELETE };
    render(withProviders(<GlobalShortcuts />));
    const event = press('y', 'KeyY', { ctrlKey: true });
    expect(redoMutate).not.toHaveBeenCalled();
    expect(undoMutate).not.toHaveBeenCalled();
    expect(event.defaultPrevented).toBe(false);
  });

  it('leaves Ctrl+Y to a text field, where it redoes the typing', () => {
    MOCK_TOPOLOGY = { ...emptyTopology(), redo: DELETE };
    render(withProviders(<GlobalShortcuts />));
    const input = document.createElement('input');
    document.body.appendChild(input);
    input.focus();
    try {
      const event = press('y', 'KeyY', { ctrlKey: true }, input);
      expect(redoMutate).not.toHaveBeenCalled();
      expect(event.defaultPrevented).toBe(false);
    } finally {
      input.remove();
    }
  });
});

describe('<GlobalShortcuts /> — render shape', () => {
  it('renders nothing visible (each binder returns null)', () => {
    const { container } = render(withProviders(<GlobalShortcuts />));
    // The fragment + ShortcutBinder children all return null, so no
    // DOM is added.
    expect(container.firstChild).toBeNull();
    // No accidental text leaks.
    expect(screen.queryByText(/shortcut/i)).not.toBeInTheDocument();
  });
});
