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
import { Button } from '@/components/ui/button';
import { EmptyState } from '@/components/ui/EmptyState';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { cn } from '@/lib/cn';
import { engineLabel } from '@/lib/engines';
import { openAnalysis } from '@/lib/selectRoutine';
import { unsupportedModels } from '@/lib/unsupportedModels';
import { DifferencesSection } from './DifferencesSection';
import { ResultsTables } from './ResultsTables';
import { RESULTS_VIEW } from './plotStyle';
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
    outcome.document?.status === 'failed'
  );
}

function EngineStatus({ outcome }: { outcome: AnalysisOutcome }) {
  if (outcome.problem?.category === STOPPED) return <span>stopped</span>;
  if (!outcome.ran || outcome.problem !== null) return <span>failed</span>;
  if (didNotConverge(outcome)) return <span>did not converge</span>;
  return null;
}

function reasonOf(outcome: AnalysisOutcome, analysis: AnalysisReadiness | null): string {
  const models = unsupportedModels(outcome.problem);
  if (models !== null) {
    const engine = engineLabel(outcome.engine);
    return `${engine} does not have these dynamic models of the case: ${models}. Tick "Leave out models ${engine} lacks" in the ${engine} options of the Analysis tab to run without them, or run the analysis on another engine.`;
  }
  return outcome.problem === null
    ? `${engineLabel(outcome.engine)} did not return a result.`
    : inFormWords(outcome.problem.detail, analysis);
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
  const notes = [...new Set([...outcome.notes, ...(study?.notes ?? [])])];
  return (
    <div className="flex flex-col gap-3">
      {!outcome.ran || outcome.problem !== null ? (
        <div
          role={alone ? 'alert' : undefined}
          data-testid={`analysis-failure-${outcome.engine}`}
          className="text-danger flex flex-col gap-1 text-xs"
        >
          <p>{reasonOf(outcome, analysis)}</p>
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
  const [selected, setSelected] = useState(outcomes[0]?.engine ?? '');
  const answers = useMemo(
    () =>
      outcomes.flatMap((outcome) => {
        const answer = outcome.ran ? (outcome.document?.tables?.study ?? null) : null;
        return answer === null ? [] : [{ engine: outcome.engine, answer }];
      }),
    [outcomes],
  );
  const active = outcomes.find((outcome) => outcome.engine === selected) ?? outcomes[0];
  if (active === undefined) {
    return <p className="text-muted-foreground text-xs">The run returned no engine outcomes.</p>;
  }
  const failed = outcomes.filter((outcome) => !outcome.ran || outcome.problem !== null);
  return (
    <div className="flex flex-col gap-3">
      {outcomes.length > 1 && failed.length > 0 ? (
        <ul role="alert" data-testid="analysis-failures" className="text-danger text-xs">
          {failed.map((outcome) => (
            <li key={outcome.engine}>
              {engineLabel(outcome.engine)} failed: {reasonOf(outcome, run.analysis)}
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
          outcomes={outcomes}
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
        <Tabs value={active.engine} onValueChange={setSelected}>
          <TabsList aria-label="Engines" className="max-w-full overflow-x-auto">
            {outcomes.map((outcome) => (
              <TabsTrigger
                key={outcome.engine}
                value={outcome.engine}
                data-testid={`analysis-engine-tab-${outcome.engine}`}
                onClick={() => setSelected(outcome.engine)}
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

export function AnalysisResultsPanel() {
  const runs = useAnalysesStore((state) => state.runs);
  const shown = useAnalysesStore((state) => state.shown);
  const show = useAnalysesStore((state) => state.show);
  const openSetup = useAnalysesStore((state) => state.openSetup);
  const routines = Object.keys(runs) as AnalysisRoutine[];
  const routine = shown !== null && runs[shown] !== undefined ? shown : routines[0];
  const run = routine === undefined ? undefined : runs[routine];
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
            The case was edited after this run
          </span>
        ) : null}
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => openAnalysis(routine)}
          data-testid="analysis-run-again"
        >
          Run again
        </Button>
      </header>
      <EngineResults key={`${routine}:${run.id}`} routine={routine} run={run} />
    </section>
  );
}
