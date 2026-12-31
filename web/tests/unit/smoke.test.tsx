import { render, screen, act, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from '@/App';
import { useCaseStore } from '@/store/case';
import { useExampleCasesStore } from '@/store/exampleCases';
import { usePflowStore } from '@/store/pflow';
import { useReloadedCaseStore } from '@/store/reloadedCase';
import { useRunsStore } from '@/store/runs';
import { useSessionStore } from '@/store/session';
import { useSnapshotStore } from '@/store/snapshot';
import { parseWorkspacePath } from '@/api/types';

// The Example cases dialog is a chunk of its own, which would read the catalog from a server
// this test does not have; the test only holds that the page offers it.
vi.mock('@/components/examples/ExampleCasesDialog', () => ({ ExampleCasesDialog: () => null }));

describe('App scaffold', () => {
  afterEach(() => {
    useSnapshotStore.getState().closeDialogs();
    useCaseStore.getState().clearCase();
    useCaseStore.getState().setLoadingPath(null);
    usePflowStore.getState().clearPflow();
    useRunsStore.getState().clearRuns();
    useReloadedCaseStore.setState({ closed: null });
    // There is no server here, which the page of the test before may have come to say.
    useSessionStore.setState({ startFailed: null, recoveryFailed: false });
  });

  it('mounts the AppShell with the top bar landmark', () => {
    render(<App />);
    // The shell exposes its top bar as a banner landmark; presence of
    // this landmark confirms the AppShell mounted end-to-end.
    expect(screen.getByRole('banner', { name: /top bar/i })).toBeInTheDocument();
  });

  it('wires the cross-slice store cascade: another case drops the previous case PF result', () => {
    // Regression: nothing in the app imported the store entrypoint that wires
    // the cascade, so it never ran. Loading a second case left the first
    // case's PF and EIG results in place, enabling Run EIG on a case that had
    // never had a power flow. Importing ``App`` has to be enough to wire it.
    useCaseStore.getState().setCase({ primaryPath: parseWorkspacePath('a.xlsx'), addfiles: [] });
    usePflowStore.getState().setLastRun({
      engine: 'andes',
      run_id: 'pf-1',
      converged: true,
      iterations: 3,
      mismatch: 1e-8,
      bus_voltages: {},
      bus_angles: {},
      line_flows: {},
      generator_outputs: {},
      load_consumption: {},
    });
    useCaseStore.getState().setCase({ primaryPath: parseWorkspacePath('b.xlsx'), addfiles: [] });
    expect(usePflowStore.getState().lastRun).toBeNull();
  });

  it('says a case is loading, rather than "No case loaded", while its load runs', () => {
    useCaseStore.getState().setLoadingPath(parseWorkspacePath('wscc9.xlsx'));
    render(<App />);
    expect(screen.getAllByText(/Loading wscc9\.xlsx/).length).toBeGreaterThan(0);
    expect(screen.queryByText('No case loaded')).not.toBeInTheDocument();
  });

  it('says on the "No case loaded" page what the browser kept, as after a reload', () => {
    // A reload starts with no case and nothing plotted. A run the browser kept
    // is named where the eye lands, so the page does not read as a loss.
    useRunsStore.getState().startRun({ runId: 'kept', tf: 1, columnNames: ['Bus_1_v'] });
    useRunsStore.getState().markRunDone('kept', 1, true);
    useRunsStore.getState().clearActiveRun();
    render(<App />);
    const page = screen
      .getAllByTestId('empty-state')
      .find((el) => el.getAttribute('data-empty-state-key') === 'app-shell-no-case')!;
    expect(within(page).getByText('No case loaded')).toBeInTheDocument();
    expect(within(page).getByTestId('kept-results-note')).toHaveTextContent(
      'Kept in this browser: 1 time-domain run.',
    );
    expect(within(page).getByRole('button', { name: 'Open run history' })).toBeInTheDocument();
  });

  it('names on the "No case loaded" page the tabs of the sidebar that the ways in are on', () => {
    render(<App />);
    const page = screen
      .getAllByTestId('empty-state')
      .find((el) => el.getAttribute('data-empty-state-key') === 'app-shell-no-case')!;
    expect(page).toHaveTextContent('Pick a case file in the Project tab of the left sidebar');
    expect(page).toHaveTextContent('press New system in the Project tab');
    expect(page).toHaveTextContent('click or drag a component from the Components tab');
    // The sidebar has the tabs the page names, and is on the one with the case files.
    expect(screen.getByRole('tab', { name: 'Project' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tab', { name: 'Components' })).toBeInTheDocument();
  });

  it('offers the example cases on the "No case loaded" page, and the button opens their dialog', async () => {
    useExampleCasesStore.setState({ dialogOpen: false });
    render(<App />);
    const page = screen
      .getAllByTestId('empty-state')
      .find((el) => el.getAttribute('data-empty-state-key') === 'app-shell-no-case')!;
    await userEvent
      .setup()
      .click(within(page).getByRole('button', { name: 'Browse example cases' }));
    expect(useExampleCasesStore.getState().dialogOpen).toBe(true);
    useExampleCasesStore.setState({ dialogOpen: false });
  });

  it('says after a reload that the case it had open is being opened again, not "No case loaded"', async () => {
    // A reload starts an empty session, and the page opens the case the tab
    // had open by itself. Until the session is there it says so.
    // The session is still on its way: a refused one is said in place of the case.
    vi.stubGlobal('fetch', () => new Promise(() => {}));
    useReloadedCaseStore.setState({ closed: { primaryPath: 'kundur_full.xlsx', addfiles: [] } });
    try {
      render(<App />);
      const page = await waitFor(() => {
        const found = screen
          .getAllByTestId('empty-state')
          .find((el) => el.getAttribute('data-empty-state-key') === 'app-shell-case-loading');
        expect(found).toBeDefined();
        return found!;
      });
      expect(page).toHaveTextContent('Loading kundur_full.xlsx');
      expect(page).toHaveTextContent(
        'The page was reloaded: the case it had open is opened again, with the edits made to it.',
      );
      expect(screen.queryByText('No case loaded')).not.toBeInTheDocument();
    } finally {
      vi.unstubAllGlobals();
      useReloadedCaseStore.setState({ closed: null });
      useCaseStore.getState().setLoadingPath(null);
    }
  });

  it('says so for a system built from scratch too, which has no file to load', async () => {
    useReloadedCaseStore.setState({ closed: { primaryPath: null, addfiles: [], blank: true } });
    try {
      render(<App />);
      const page = screen
        .getAllByTestId('empty-state')
        .find((el) => el.getAttribute('data-empty-state-key') === 'app-shell-case-reopening')!;
      expect(page).toHaveTextContent('Opening your system again');
    } finally {
      useReloadedCaseStore.setState({ closed: null });
    }
  });

  it('wires the mark a reload reads: it follows the open case, and goes when the case is closed', () => {
    // As for the cascade above: importing ``App`` has to be enough.
    useCaseStore
      .getState()
      .setCase({ primaryPath: parseWorkspacePath('kundur_full.xlsx'), addfiles: [] });
    expect(JSON.parse(window.sessionStorage.getItem('tensa:open-case-v1')!)).toEqual({
      primaryPath: 'kundur_full.xlsx',
      addfiles: [],
    });
    useCaseStore.getState().clearCase();
    expect(window.sessionStorage.getItem('tensa:open-case-v1')).toBeNull();
  });

  it('has no such note while nothing is kept', () => {
    render(<App />);
    expect(screen.getByText('No case loaded')).toBeInTheDocument();
    expect(screen.queryByTestId('kept-results-note')).not.toBeInTheDocument();
  });

  it('renders the snapshot save dialog when its store flag opens', async () => {
    // Regression: SaveSnapshotDialog/LoadSnapshotDialog were mounted only
    // inside SnapshotMenu, which a v3 refactor stopped rendering. The
    // Workspace menu's "Save snapshot…" flipped saveDialogOpen but nothing
    // consumed it, so the action (and Sweep, which needs a snapshot) was a
    // silent no-op. Assert the dialog mounts at the app root.
    render(<App />);
    act(() => {
      useSnapshotStore.getState().openSaveDialog();
    });
    // The dialog is a lazily loaded chunk, fetched when the flag first opens.
    expect(await screen.findByTestId('save-snapshot-name-input')).toBeInTheDocument();
  });
});
