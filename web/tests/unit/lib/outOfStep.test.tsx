/** Machines that lost step: read of a run on one engine, and said above its results. */
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { andesClient } from '@/api/client';
import { PlottedRunsOutOfStep } from '@/components/results/OutOfStepWarning';
import { NumericalErrorBanner } from '@/components/tds/NumericalErrorBanner';
import { RunStatusBadge } from '@/components/tds/RunStatusBadge';
import { runOutcome } from '@/lib/exportHtmlReport';
import { outOfStepText, readInStep } from '@/lib/outOfStep';
import { runFromArchive, runDataOf, runMetaOf } from '@/lib/resultsArchive';
import { useCaseStore } from '@/store/case';
import { useRunsStore } from '@/store/runs';
import { DISTURBED_SYSTEM } from '../helpers/disturbedSystem';

const found = { t: 1.23456, ahead: 'gen:1-1', behind: 'gen:9-1' };

function run(runId: string, names: string[], converged = false, shown = true) {
  useRunsStore.getState().addEndedRun({
    runId,
    engine: 'andes',
    tf: 5,
    samples: {
      t: Float64Array.from([0, 2]),
      columns: Object.fromEntries(names.map((name) => [name, Float64Array.from([0, NaN])])),
    },
    state: 'done',
    converged,
    shown,
  });
  return () => useRunsStore.getState().runs[runId]!;
}

const ANGLES = ['Gen_G1_delta', 'rotor_angle|gen:9-1'];

beforeEach(() => {
  vi.restoreAllMocks();
  useRunsStore.getState().clearRuns();
  useCaseStore.setState({ topology: DISTURBED_SYSTEM });
});

describe('readInStep', () => {
  it('sends the rotor angles alone and keeps the answer with the names of the units', async () => {
    const post = vi.spyOn(andesClient, 'post').mockResolvedValue({ out_of_step: found });
    const now = run('r1', [...ANGLES, 'Gen_G1_omega', 'voltage|bus:7']);
    const asked = readInStep('s1', 'r1');
    expect(now().outOfStep).toBe('asked');
    await asked;
    expect(post.mock.calls[0]![0]).toBe('/sessions/s1/tds/in-step');
    expect(post.mock.calls[0]![1]?.body).toEqual({
      engine: 'andes',
      traces: {
        t: [0, 2],
        variables: ANGLES.map((name) => ({ name, values: [0, null] })),
        truncated: false,
      },
    });
    // The case gives the first a name; the second is none of its elements.
    expect(now().outOfStep).toEqual({
      t: found.t,
      ahead: expect.stringMatching(/^generator /),
      behind: 'gen:9-1',
    });
  });

  it('asks nothing of a run with fewer than two rotor angles', async () => {
    const post = vi.spyOn(andesClient, 'post');
    run('r1', [ANGLES[0]!]);
    await readInStep('s1', 'r1');
    expect(post).not.toHaveBeenCalled();
  });

  it('leaves a run as it was where the server does not answer', async () => {
    vi.spyOn(console, 'warn').mockImplementation(() => undefined);
    vi.spyOn(andesClient, 'post').mockRejectedValue(new Error('gone'));
    const now = run('r1', ANGLES);
    await readInStep('s1', 'r1');
    expect(now().outOfStep).toBeNull();
  });
});

describe('what the page says', () => {
  const said = { t: 1.23456, ahead: 'generator North', behind: 'generator South' };

  it('gives the time and the units above the plot, and calls it no error', () => {
    const now = run('r1', ANGLES);
    const { rerender } = render(<NumericalErrorBanner />);
    expect(screen.getByTestId('numerical-error-banner')).toBeInTheDocument();
    useRunsStore.getState().setOutOfStep('r1', 'asked');
    rerender(<NumericalErrorBanner />);
    expect(screen.queryByTestId('numerical-error-banner')).toBeNull();
    useRunsStore.getState().setOutOfStep('r1', said);
    rerender(
      <>
        <NumericalErrorBanner />
        <PlottedRunsOutOfStep />
        <RunStatusBadge />
      </>,
    );
    expect(screen.queryByTestId('numerical-error-banner')).toBeNull();
    const warning = screen.getByTestId('out-of-step-warning');
    expect(warning).toHaveTextContent(
      /^The machines lost step at t = 1.235 s: .*generator North and generator South/,
    );
    expect(warning).toHaveTextContent('The run ended there.');
    expect(screen.getByText('Lost step at t=1.23')).toBeInTheDocument();
    expect(runOutcome(now())).toBe(outOfStepText(said, true));
  });

  it('names the run where several are plotted, and says what a run that went on is worth', () => {
    run('r1', ANGLES, true);
    run('r2', ANGLES, true, false);
    useRunsStore.getState().setOutOfStep('r2', said);
    render(<PlottedRunsOutOfStep />);
    expect(screen.getAllByRole('listitem')).toHaveLength(1);
    expect(screen.getByTestId('out-of-step-warning')).toHaveTextContent(
      /^TDS #2 \(ANDES\): .*machines that no longer run together/,
    );
  });

  it('is kept with the run, and not where it was still being asked', () => {
    const now = run('r1', ANGLES);
    const kept = () => runFromArchive(runMetaOf(now()), runDataOf(now()))!.outOfStep;
    useRunsStore.getState().setOutOfStep('r1', said);
    expect(kept()).toEqual(said);
    useRunsStore.getState().setOutOfStep('r1', 'asked');
    expect(kept()).toBeUndefined();
  });
});
