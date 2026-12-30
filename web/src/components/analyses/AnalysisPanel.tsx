/**
 * The Analysis tab: every analysis, whether the case is ready for it, and the
 * setup of the picked one. This is the one place an analysis is run from.
 */
import type { AnalysisRoutine } from '@/api/analysisTypes';
import { useAnalyses } from '@/api/queries';
import { Button } from '@/components/ui/button';
import { CursorIcon, EmptyState } from '@/components/ui/EmptyState';
import { describeError } from '@/lib/describeError';
import { engineRoutines } from '@/lib/engines';
import { selectRoutine } from '@/lib/selectRoutine';
import { useAnalysesStore } from '@/store/analyses';
import { useCaseStore } from '@/store/case';
import { useEditJournalStore } from '@/store/editJournal';
import { useRunsStore } from '@/store/runs';
import { useSessionStore } from '@/store/session';
import { AnalysisList } from './AnalysisList';
import { AnalysisSetup } from './AnalysisSetup';
import { sessionAnalyses, withSessionEngine } from './liveSetups';
import { canRun } from './options';

export function AnalysisPanel() {
  const selection = useCaseStore((s) => s.selection);
  const hasTopology = useCaseStore((s) => s.topology !== null);
  const edits = useEditJournalStore((s) => s.revision);
  const engine = useSessionStore((s) => s.engine);
  const engineList = useSessionStore((s) => s.engines);
  // The session answers nothing while it steps a run, so the list waits for it.
  const busy = useRunsStore((s) => {
    const run = s.activeRunId === null ? undefined : s.runs[s.activeRunId];
    return run?.state === 'starting' || run?.state === 'streaming';
  });
  const picked = useAnalysesStore((s) => s.routine);
  const listOpen = useAnalysesStore((s) => s.listOpen);
  const setListOpen = useAnalysesStore((s) => s.setListOpen);
  const caseOpen = selection !== null && hasTopology;
  const list = useAnalyses(
    caseOpen && !busy,
    `${selection?.primaryPath ?? ''}|${(selection?.addfiles ?? []).join('|')}|${edits}`,
  );

  if (selection === null) {
    return (
      <div data-testid="analysis-panel" className="flex h-full min-h-0 flex-col">
        <EmptyState
          icon={<CursorIcon />}
          title="No case open"
          description="Open a case to see which analyses it is ready for."
          emptyStateKey="analysis-panel"
        />
      </div>
    );
  }

  const routines = engineRoutines(engineList ?? undefined, engine);
  const listed = withSessionEngine(list.data?.analyses ?? [], engine, routines);
  // Until the list is here the picked analysis can be run in the open session. The
  // rows wait for it: one put in the place of another takes the click meant for it.
  const waiting = listed.length === 0 && !list.isError;
  const analyses = listed.length > 0 ? listed : sessionAnalyses(engine, routines);
  const analysis = analyses.find((entry) => entry.routine === picked) ?? null;
  const pick = (routine: AnalysisRoutine) => selectRoutine(routine);

  return (
    <div data-testid="analysis-panel" className="flex h-full min-h-0 flex-col">
      <div
        className={
          listOpen
            ? 'border-border flex h-2/5 min-h-40 shrink-0 flex-col gap-1 border-b p-2'
            : 'border-border flex shrink-0 flex-col gap-1 border-b p-2'
        }
      >
        <div className="flex items-center justify-between gap-2">
          <span className="text-muted-foreground text-[11px]">
            {listed.length > 0
              ? `${listed.filter(canRun).length} of ${listed.length} ready for this case`
              : waiting
                ? 'Checking what the case is ready for…'
                : 'Analyses of the open session'}
          </span>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-6 px-2"
            aria-expanded={listOpen}
            onClick={() => setListOpen(!listOpen)}
          >
            {listOpen ? 'Hide list' : 'Show list'}
          </Button>
        </div>
        {list.isError ? (
          <div role="alert" className="text-danger flex items-center gap-2 text-xs">
            <span className="min-w-0 break-words">
              The list of analyses could not be read: {describeError(list.error)}. What the open
              session runs itself is here.
            </span>
            <Button type="button" variant="outline" size="sm" onClick={() => void list.refetch()}>
              Retry
            </Button>
          </div>
        ) : null}
        {listOpen && !waiting ? (
          <AnalysisList
            analyses={analyses}
            picked={picked}
            onPick={pick}
            className="min-h-0 flex-1"
          />
        ) : null}
      </div>
      <div className="min-h-0 flex-1">
        {analysis === null ? (
          <p className="text-muted-foreground p-3 text-xs">
            Pick an analysis from the list to set it up.
          </p>
        ) : (
          <AnalysisSetup key={analysis.routine} analysis={analysis} />
        )}
      </div>
    </div>
  );
}
