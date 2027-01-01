/**
 * Machines that fell out of step in a time-domain run: what the page says of it, the same
 * whichever engine ran. The server is what finds it (`engines/in_step.py`): in an outcome of
 * an analysis it comes with the answer, and of a run on one engine the page sends back the
 * rotor angles it was given and is told.
 */
import { andesClient, TIMEOUTS } from '@/api/client';
import type { components } from '@/api/generated';
import { disturbedCase, elementWords } from '@/lib/disturbances';
import { useCaseStore } from '@/store/case';
import { parseColumnName } from '@/store/plot';
import { useRunsStore, type RunOutOfStep, type RunRecord } from '@/store/runs';

type OutOfStep = components['schemas']['OutOfStep'];
type InStepRequest = components['schemas']['InStepRequest'];

/** With the two units by the names the open case gives them. */
export function withUnitNames(found: OutOfStep): RunOutOfStep {
  const about = disturbedCase(useCaseStore.getState().topology);
  return {
    t: found.t,
    ahead: elementWords(found.ahead, about),
    behind: elementWords(found.behind, about),
  };
}

function when(t: number): string {
  return `${Number(t.toPrecision(4))} s`;
}

/** `the run ended at t = 2.35 s because the machines lost step`, as part of a sentence. */
export function outOfStepBrief(found: Pick<OutOfStep, 't'>, ended: boolean): string {
  return ended
    ? `the run ended at t = ${when(found.t)} because the machines lost step`
    : `the machines lost step at t = ${when(found.t)}`;
}

/** When, which units, and what it means for the values. `ended`: the engine ended the run there. */
export function outOfStepText({ t, ahead, behind }: RunOutOfStep, ended: boolean): string {
  return (
    `The machines lost step at t = ${when(t)}: the rotors of ${ahead} and ${behind} were more ` +
    `than half a turn apart, with the first ahead. ${
      ended
        ? 'The run ended there.'
        : 'The values after that are of machines that no longer run together.'
    }`
  );
}

/** Whether an engine ended the run where its machines lost step. */
export function endedOutOfStep(run: Pick<RunRecord, 'converged'>): boolean {
  return run.converged === false;
}

function rotorAngles(run: RunRecord): InStepRequest['traces'] {
  return {
    t: Array.from(run.t.subarray(0, run.seqCount)),
    variables: run.columnNames.flatMap((name) => {
      const series = parseColumnName(name);
      if (series?.group !== 'gen_state' || series.field !== 'delta') return [];
      const values = run.columns[name]!.subarray(0, run.seqCount);
      return [{ name, values: Array.from(values, (v) => (Number.isFinite(v) ? v : null)) }];
    }),
    truncated: false,
  };
}

/** Ask whether the machines of a run that ended stayed in step, and keep the answer with it. */
export async function readInStep(sessionId: string, runId: string): Promise<void> {
  const { runs, setOutOfStep } = useRunsStore.getState();
  const run = runs[runId];
  if (run?.engine === undefined || run.state !== 'done') return;
  const traces = rotorAngles(run);
  if (traces.variables.length < 2 || traces.t.length === 0) return;
  setOutOfStep(runId, 'asked');
  try {
    const { out_of_step } = await andesClient.post<{ out_of_step: OutOfStep | null }>(
      `/sessions/${encodeURIComponent(sessionId)}/tds/in-step`,
      { body: { engine: run.engine, traces }, timeoutMs: TIMEOUTS.workspace },
    );
    setOutOfStep(runId, out_of_step === null ? null : withUnitNames(out_of_step));
  } catch (err) {
    console.warn('Could not read whether the machines of the run stayed in step', err);
    setOutOfStep(runId, null);
  }
}
