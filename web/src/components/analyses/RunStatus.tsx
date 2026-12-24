/**
 * How a run on chosen engines stands, engine by engine, with a button to stop it.
 *
 * Of an engine that has not answered yet, what can be said is whether it had to start for
 * the run.
 */
import { useEffect, useState } from 'react';
import type { AnalysisOutcome, AnalysisRoutine } from '@/api/analysisTypes';
import { useStopAnalysis } from '@/api/queries';
import { Button } from '@/components/ui/button';
import { engineLabel } from '@/lib/engines';
import { STOPPED, useAnalysesStore, type RunningAnalysis } from '@/store/analyses';

function duration(seconds: number): string {
  return seconds < 60
    ? `${Math.floor(seconds)} s`
    : `${Math.floor(seconds / 60)} min ${Math.floor(seconds % 60)} s`;
}

/** Counts by itself, outside the status line, which a screen reader reads when it changes. */
function Elapsed({ since }: { since: number }) {
  const [now, setNow] = useState(since);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return (
    <span data-testid="analysis-run-elapsed">{duration(Math.max(0, now - since) / 1000)}</span>
  );
}

/** How one engine ended. A run that was stopped, or failed partway, can still have an answer. */
function endOf(outcome: AnalysisOutcome): 'done' | 'stopped' | 'failed' {
  if (!outcome.ran) return outcome.problem?.category === STOPPED ? 'stopped' : 'failed';
  const status = outcome.document?.status;
  return status === 'aborted' ? 'stopped' : status === 'failed' ? 'failed' : 'done';
}

function EngineEnd({ outcome }: { outcome: AnalysisOutcome }) {
  const end = endOf(outcome);
  const time = `${outcome.seconds.toFixed(1)} s`;
  const partway = outcome.ran ? ` after ${time}, with what it had` : '';
  return (
    <li className={end === 'failed' ? 'text-danger' : undefined}>
      {engineLabel(outcome.engine)}: {end === 'done' ? `done in ${time}` : `${end}${partway}`}
    </li>
  );
}

function Running({ routine, activity }: { routine: AnalysisRoutine; activity: RunningAnalysis }) {
  const stop = useStopAnalysis();
  const stopping = stop.isPending || activity.stopped;
  const run = useAnalysesStore((s) => s.runs[routine]);
  const answered = run?.id === activity.id ? run.response.outcomes : [];
  const states = activity.engines.map((engine) => ({
    engine,
    outcome: answered.find((outcome) => outcome.engine === engine),
  }));
  return (
    <div className="text-muted-foreground flex flex-col gap-1 text-xs">
      <ul role="status" data-testid="analysis-run-status">
        {states.map(({ engine, outcome }) =>
          outcome !== undefined ? (
            <EngineEnd key={engine} outcome={outcome} />
          ) : (
            <li key={engine}>
              {engineLabel(engine)}:{' '}
              {stopping
                ? 'stopping'
                : activity.starting.includes(engine)
                  ? 'starting, then calculating (its first run takes longer)'
                  : 'calculating'}
            </li>
          ),
        )}
      </ul>
      <div className="flex items-center gap-2">
        <Elapsed since={activity.startedAt} />
        {!stopping ? (
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-6 px-2"
            onClick={() => stop.mutate(routine)}
          >
            Stop
          </Button>
        ) : null}
      </div>
      {stop.isError ? (
        <p role="alert" className="text-danger">
          The run could not be stopped: {stop.error.message}
        </p>
      ) : null}
    </div>
  );
}

export function RunStatus({ routine }: { routine: AnalysisRoutine }) {
  const activity = useAnalysesStore((s) => s.activity[routine]);
  const run = useAnalysesStore((s) => s.runs[routine]);
  if (activity?.state === 'running')
    return <Running key={activity.id} routine={routine} activity={activity} />;
  if (activity?.state === 'stopped')
    return (
      <p role="status" data-testid="analysis-run-status" className="text-muted-foreground text-xs">
        Stopped before any engine answered.
      </p>
    );
  if (activity !== undefined || run === undefined || run.stale) return null;
  return (
    <ul role="status" data-testid="analysis-run-status" className="text-muted-foreground text-xs">
      {run.response.outcomes.map((outcome) => (
        <EngineEnd key={outcome.engine} outcome={outcome} />
      ))}
    </ul>
  );
}
