/**
 * The always-visible "why can't I run this yet" line under an Analyze Run
 * button. It renders the reason `useRunReadiness` gives and nothing at all once the routine can run. The panel
 * tests reach it through the Analyze buttons; this pins what it does itself.
 */
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { act, cleanup, render, screen } from '@testing-library/react';
import { QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { RunReadinessNote } from '@/components/analyze/RunReadinessNote';
import { makeQueryClient } from '@/api/queries';
import { parseSessionId, parseWorkspacePath } from '@/api/types';
import { useAnalyzeStore } from '@/store/analyze';
import { useCaseStore } from '@/store/case';
import { usePflowStore } from '@/store/pflow';
import { useRunsStore } from '@/store/runs';
import { useSessionStore } from '@/store/session';

function withQueryClient(node: ReactNode) {
  return <QueryClientProvider client={makeQueryClient()}>{node}</QueryClientProvider>;
}

function resetStores(): void {
  useSessionStore.setState({ sessionId: null });
  useCaseStore.setState({ selection: null, loadingPath: null, topology: null });
  usePflowStore.setState({ lastRun: null, isRunning: false, error: null });
  useAnalyzeStore.setState({ eigResult: null, seMeasurementsCount: null });
  useRunsStore.getState().clearRuns();
}

/** A case is open and the session is live, so only a routine's own prerequisites are left. */
function openCase(): void {
  useCaseStore.setState({
    selection: { primaryPath: parseWorkspacePath('ieee14.raw'), addfiles: [] },
  });
  useSessionStore.setState({ sessionId: parseSessionId('sess-1') });
}

beforeEach(resetStores);
afterEach(() => {
  cleanup();
  resetStores();
});

describe('RunReadinessNote', () => {
  it('says why the routine cannot run, under an id and test id derived from the button', () => {
    render(withQueryClient(<RunReadinessNote routine="pflow" testId="analyze-run-pflow" />));

    const note = screen.getByTestId('analyze-run-pflow-hint');
    expect(note).toHaveTextContent('No case loaded.');
    // The Run button names this id in aria-describedby.
    expect(note).toHaveAttribute('id', 'analyze-run-pflow-hint');
  });

  it('renders nothing once the routine can run', () => {
    openCase();
    const { container } = render(
      withQueryClient(<RunReadinessNote routine="pflow" testId="analyze-run-pflow" />),
    );
    expect(container).toBeEmptyDOMElement();
  });

  it('puts the routine-specific guidance after the reason, in the same line', () => {
    render(
      withQueryClient(
        <RunReadinessNote
          routine="se"
          testId="analyze-se-run"
          extra={<strong data-testid="note-extra">Then click Run state estimation.</strong>}
        />,
      ),
    );
    const note = screen.getByTestId('analyze-se-run-hint');
    expect(note).toHaveTextContent('No case loaded.');
    expect(screen.getByTestId('note-extra')).toBeInTheDocument();
    expect(note.textContent).toMatch(/No case loaded\. Then click Run state estimation\./);
  });

  it('holds an analysis back while a time-domain run is under way, and no longer once it has ended', () => {
    openCase();
    useRunsStore.getState().startRun({ runId: 'r1', tf: 5, columnNames: ['Bus_1_v'] });
    render(withQueryClient(<RunReadinessNote routine="eig" testId="analyze-run-eig" />));
    expect(screen.getByTestId('analyze-run-eig-hint')).toHaveTextContent(
      'Wait for the time-domain run to finish, or stop it.',
    );

    act(() => useRunsStore.getState().markRunDone('r1', 5, true));
    expect(screen.queryByTestId('analyze-run-eig-hint')).not.toBeInTheDocument();
  });

  it("takes the caller's class name", () => {
    render(
      withQueryClient(
        <RunReadinessNote routine="pflow" testId="analyze-run-pflow" className="mt-2" />,
      ),
    );
    expect(screen.getByTestId('analyze-run-pflow-hint').className).toContain('mt-2');
  });
});
