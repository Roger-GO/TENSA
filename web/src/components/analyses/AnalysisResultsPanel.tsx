/** Results of the selected analysis, with engine outcomes and inline differences. */
import { useMemo, useState } from 'react';
import {
  isDocumentComparison,
  type AnalysisComparison,
  type AnalysisReadiness,
  type StudyEngineComparison,
  type AnalysisOutcome,
  type AnalysisRoutine,
} from '@/api/analysisTypes';
import type { AnalysisRun } from '@/store/analyses';
import { STOPPED, useAnalysesStore } from '@/store/analyses';
import { useStaleResultsStore } from '@/store/staleResults';
import { RunAllAgain } from '@/components/shell/RunAllAgain';
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/EmptyState';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { cn } from '@/lib/cn';
import { OutOfStepWarning } from '@/components/results/OutOfStepWarning';
import { engineLabel } from '@/lib/engines';
import { outOfStepText, withUnitNames } from '@/lib/outOfStep';
import { openAnalysis } from '@/lib/selectRoutine';
import { staleResultsText } from '@/lib/staleWording';
import { KeptOfRun, useKept } from '@/lib/useKept';
import { DifferencesSection } from './DifferencesSection';
import { endedApart, endOf, notesOf, reasonOf, whyItEnded } from './outcomeText';
import { ResultsTables } from './ResultsTables';
import { noSolutionLines, solvedOutcomes } from './noSolution';
import { RESULTS_VIEW } from './plotStyle';
import { ShortText } from './ShortText';
import { ResultsTds } from './ResultsTds';
import { StudyDifferences } from './StudyDifferences';
import { StudyResults } from './StudyResults';
import { inFormWords } from './wording';

/** What the server calls the analysis of a run. */
function runLabel(run: AnalysisRun | undefined, routine: AnalysisRoutine): string {
  return run?.analysis?.label ?? routine.replaceAll('_', ' ');
}

function isStudyComparison(comparison: AnalysisComparison): comparison is StudyEngineComparison {
  return !isDocumentComparison(comparison);
}

function didNotConverge(outcome: AnalysisOutcome): boolean {
  return (
    outcome.document?.tables?.pflow?.converged === false ||
    outcome.document?.tables?.study?.converged === false ||
    (outcome.document?.status === 'failed' && !outcome.out_of_step)
  );
}

function EngineStatus({ outcome }: { outcome: AnalysisOutcome }) {
  if (outcome.problem?.category === STOPPED) return <span>stopped</span>;
  if (!outcome.ran || outcome.problem !== null) return <span>failed</span>;
  if (endOf(outcome) === 'stopped') return <span>stopped</span>;
  if (didNotConverge(outcome)) return <span>did not converge</span>;
  return null;
}

function installCommand(recovery: unknown): string | null {
  if (typeof recovery === 'string') return recovery;
  if (recovery === null || typeof recovery !== 'object') return null;
  const value = recovery as Record<string, unknown>;
  for (const key of ['install_command', 'install', 'command']) {
    if (typeof value[key] === 'string') return value[key];
  }
  return null;
}

function OutcomeBody({
  routine,
  analysis,
  outcome,
  prefix,
  alone = false,
}: {
  routine: AnalysisRoutine;
  analysis: AnalysisReadiness | null;
  outcome: AnalysisOutcome;
  prefix: string;
  /** The only engine of the run, whose failure is not told above the tabs. */
  alone?: boolean;
}) {
  const command = installCommand(outcome.problem?.recovery);
  const study = outcome.document?.tables?.study ?? null;
  // The notes of a study are among those of the run, where the engine sends both.
  const ended = whyItEnded(outcome);
  const notes = [...new Set([...notesOf(outcome), ...(study?.notes ?? [])])].filter(
    (note) => note !== ended,
  );
  return (
    <div className="flex flex-col gap-3">
      {alone && ended !== null ? (
        <div
          role="alert"
          data-testid={`analysis-ended-${outcome.engine}`}
          className="text-danger text-xs"
        >
          <ShortText text={inFormWords(ended, analysis)} />
        </div>
      ) : null}
      {!outcome.ran || outcome.problem !== null ? (
        <div
          role={alone ? 'alert' : undefined}
          data-testid={`analysis-failure-${outcome.engine}`}
          className="text-danger flex flex-col gap-1 text-xs"
        >
          <ShortText {...reasonOf(outcome, analysis)} />
          {command !== null ? (
            <code className="text-foreground bg-muted w-fit rounded px-1 py-0.5">{command}</code>
          ) : null}
        </div>
      ) : outcome.document === null ? (
        <p className="text-muted-foreground text-xs">This engine returned no results.</p>
      ) : study !== null ? (
        <StudyResults engine={outcome.engine} answer={study} analysis={analysis} prefix={prefix} />
      ) : routine === 'tds' ? (
        <ResultsTds outcomes={[outcome]} />
      ) : (
        <ResultsTables routine={routine} document={outcome.document} prefix={prefix} />
      )}
      {notes.length > 0 ? (
        <section aria-label="Run notes">
          <h4 className="text-foreground text-xs font-semibold">Notes</h4>
          <ul className="text-muted-foreground list-disc pl-5 text-xs">
            {notes.map((note) => (
              <li key={note}>{inFormWords(note, analysis)}</li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}

function EngineResults({ routine, run }: { routine: AnalysisRoutine; run: AnalysisRun }) {
  const outcomes = run.response.outcomes;
  const [picked, setPicked] = useKept<string | null>('engine', null);
  const [first, setFirst] = useState<string | null>(null);
  const solved = useMemo(() => solvedOutcomes(run.response), [run.response]);
  const answers = useMemo(
    () =>
      solved.flatMap(({ engine, document }) => {
        const answer = document?.tables?.study ?? null;
        return answer === null ? [] : [{ engine, answer }];
      }),
    [solved],
  );
  // The first engine that has an answer, which stays as others answer: why one has none is
  // said above.
  const answered = outcomes.find((outcome) => outcome.ran && outcome.problem === null);
  if (first === null && answered !== undefined) setFirst(answered.engine);
  const selected = picked ?? first;
  const active = outcomes.find((outcome) => outcome.engine === selected) ?? answered ?? outcomes[0];
  if (active === undefined) {
    return <p className="text-muted-foreground text-xs">The run returned no engine outcomes.</p>;
  }
  const unsolved = noSolutionLines(run.response, run.analysis);
  const failed = outcomes.filter(
    (outcome) =>
      !unsolved.some(({ engine }) => engine === outcome.engine) &&
      (!outcome.ran || outcome.problem !== null || whyItEnded(outcome) !== null),
  );
  return (
    <div className="flex flex-col gap-3">
      <OutOfStepWarning
        lines={outcomes.flatMap((outcome) =>
          outcome.out_of_step
            ? [
                {
                  id: outcome.engine,
                  of: outcomes.length > 1 ? engineLabel(outcome.engine) : '',
                  text: outOfStepText(withUnitNames(outcome.out_of_step), endedApart(outcome)),
                },
              ]
            : [],
        )}
      />
      {outcomes.length > 1 && failed.length + unsolved.length > 0 ? (
        <ul role="alert" data-testid="analysis-failures" className="text-danger text-xs">
          {unsolved.map(({ engine, text }) => (
            <li key={engine}>{text}</li>
          ))}
          {failed.map((outcome) => (
            <li key={outcome.engine}>
              <ShortText
                lead={`${engineLabel(outcome.engine)} ${
                  endOf(outcome) === 'stopped'
                    ? 'stopped'
                    : outcome.ran
                      ? 'did not get through'
                      : 'failed'
                }: `}
                {...(outcome.ran && outcome.problem === null
                  ? { text: inFormWords(whyItEnded(outcome) ?? '', run.analysis) }
                  : reasonOf(outcome, run.analysis))}
                moreLabel={`More about ${engineLabel(outcome.engine)}`}
              />
            </li>
          ))}
        </ul>
      ) : null}
      {answers.length > 0 ? (
        <StudyDifferences
          answers={answers}
          comparisons={run.response.comparisons.filter(isStudyComparison)}
          analysis={run.analysis}
        />
      ) : (
        <DifferencesSection
          routine={routine}
          outcomes={solved}
          comparisons={run.response.comparisons.filter(isDocumentComparison)}
        />
      )}
      {outcomes.length === 1 ? (
        <div className="flex flex-col gap-2">
          <h3 className="text-foreground flex flex-wrap items-center gap-2 text-xs font-semibold">
            <span>{engineLabel(active.engine)}</span>
            <span className="text-muted-foreground font-normal">{active.seconds.toFixed(2)} s</span>
            <EngineStatus outcome={active} />
          </h3>
          <OutcomeBody
            routine={routine}
            analysis={run.analysis}
            outcome={active}
            prefix={`${routine}-${active.engine}`}
            alone
          />
        </div>
      ) : (
        <Tabs value={active.engine} onValueChange={setPicked}>
          <TabsList aria-label="Engines" className="max-w-full overflow-x-auto">
            {outcomes.map((outcome) => (
              <TabsTrigger
                key={outcome.engine}
                value={outcome.engine}
                data-testid={`analysis-engine-tab-${outcome.engine}`}
                onClick={() => setPicked(outcome.engine)}
                className="text-xs"
              >
                {engineLabel(outcome.engine)} {outcome.seconds.toFixed(2)} s{' '}
                <EngineStatus outcome={outcome} />
              </TabsTrigger>
            ))}
          </TabsList>
          {outcomes.map((outcome) => (
            <TabsContent key={outcome.engine} value={outcome.engine}>
              <OutcomeBody
                routine={routine}
                analysis={run.analysis}
                outcome={outcome}
                prefix={`${routine}-${outcome.engine}`}
              />
            </TabsContent>
          ))}
        </Tabs>
      )}
    </div>
  );
}

/** For an analysis that was asked for and has no result, with the way to those there are. */
function WithoutResults({
  routine,
  others,
}: {
  routine: AnalysisRoutine;
  others: readonly AnalysisRoutine[];
}) {
  const runs = useAnalysesStore((state) => state.runs);
  const show = useAnalysesStore((state) => state.show);
  const activity = useAnalysesStore((state) => state.activity[routine]);
  const label = useAnalysesStore(
    (state) =>
      state.listed?.find((entry) => entry.routine === routine)?.label ??
      runLabel(undefined, routine),
  );
  return (
    <section
      aria-label="Analysis results"
      data-testid="analysis-without-results"
      className="text-muted-foreground flex flex-col items-start gap-2 p-3 text-xs"
    >
      <p role="status">
        {label}: {activity?.state === 'running' ? 'running, no results yet.' : 'no results.'}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <span>Results of other analyses:</span>
        {others.map((other) => (
          <Button
            key={other}
            type="button"
            variant="outline"
            size="sm"
            className="h-6 px-2"
            onClick={() => show(other)}
          >
            {runLabel(runs[other], other)}
          </Button>
        ))}
      </div>
    </section>
  );
}

export function AnalysisResultsPanel() {
  const runs = useAnalysesStore((state) => state.runs);
  const shown = useAnalysesStore((state) => state.shown);
  const show = useAnalysesStore((state) => state.show);
  const openSetup = useAnalysesStore((state) => state.openSetup);
  const changes = useStaleResultsStore((state) => state.changes);
  const routines = Object.keys(runs) as AnalysisRoutine[];
  const routine = shown ?? routines[0];
  const run = routine === undefined ? undefined : runs[routine];
  if (routine !== undefined && run === undefined && routines.length > 0) {
    return <WithoutResults routine={routine} others={routines} />;
  }
  if (routine === undefined || run === undefined) {
    return (
      <EmptyState
        title="No analysis results yet"
        description="Run an analysis to see its results here."
        action={{ label: 'Run an analysis', onClick: () => openSetup() }}
        emptyStateKey="analysis-results"
      />
    );
  }
  return (
    <section
      aria-label="Analysis results"
      data-testid="analysis-results"
      className={cn('flex h-full min-h-0 flex-col gap-2 overflow-auto p-2', RESULTS_VIEW)}
    >
      <header className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        {routines.length > 1 ? (
          <>
            <label htmlFor="analysis-results-routine" className="text-muted-foreground">
              Analysis
            </label>
            <select
              id="analysis-results-routine"
              data-testid="analysis-results-routine"
              value={routine}
              onChange={(event) => show(event.target.value as AnalysisRoutine)}
              className="border-border bg-background text-foreground h-7 rounded border px-1.5 text-xs focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none"
            >
              {routines.map((entry) => (
                <option key={entry} value={entry}>
                  {runLabel(runs[entry], entry)}
                </option>
              ))}
            </select>
          </>
        ) : (
          <h2 className="text-foreground font-semibold">{runLabel(run, routine)}</h2>
        )}
        {run.waiting.length > 0 ? (
          <span role="status" data-testid="analysis-waiting" className="text-muted-foreground">
            Still running: {run.waiting.map(engineLabel).join(', ')}
          </span>
        ) : (
          <span className="text-muted-foreground">Ran {new Date(run.at).toLocaleString()}</span>
        )}
        {run.stale ? (
          <span className="text-danger" data-testid="analysis-stale">
            {staleResultsText(run.madeOn, changes)}
          </span>
        ) : null}
        {run.waiting.length > 0 ? null : (
          <Button
            type="button"
            variant="outline"
            size="sm"
            title="Opens the analysis with its settings"
            onClick={() => openAnalysis(routine)}
            data-testid="analysis-run-again"
          >
            Run again…
          </Button>
        )}
        {run.stale ? <RunAllAgain /> : null}
      </header>
      <KeptOfRun value={run.id}>
        <EngineResults key={`${routine}:${run.id}`} routine={routine} run={run} />
      </KeptOfRun>
    </section>
  );
}
