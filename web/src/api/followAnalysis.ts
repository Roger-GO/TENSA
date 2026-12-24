/**
 * The answers of a run on several engines as they come. The request of the run is
 * answered when its last engine is done, and one that starts for the first time can take
 * a minute longer than another; the server moves the progress of the run's job each time
 * an engine answers, and what there is by then is read here.
 */
import { andesClient, TIMEOUTS } from '@/api/client';
import type { AnalysisReadiness, AnalysisSoFar, RunAnalysisRequest } from '@/api/analysisTypes';
import { useAnalysesStore } from '@/store/analyses';
import { useJobsStore, type JobsState } from '@/store/jobs';

/** What has been done of the analyses that run, or 0 when nothing new can be read of them. */
function progressOf({ jobs }: JobsState): number {
  let sum = 0;
  for (const job of Object.values(jobs)) {
    // At 1 the last engine has answered, and with it the request of the run.
    if (job.kind === 'analysis' && job.status === 'running' && (job.progress ?? 0) < 1) {
      sum += job.progress ?? 0;
    }
  }
  return sum;
}

/** Read what run `id` has, each time there is more, until it ends or is no longer its analysis'. */
export function followAnalysis(
  id: number,
  request: RunAnalysisRequest,
  analysis: AnalysisReadiness | null,
  sessionId: string,
): void {
  const { routine } = request;
  const path = `/sessions/${encodeURIComponent(sessionId)}/analyses/${encodeURIComponent(routine)}/so-far`;
  const going = () => {
    const activity = useAnalysesStore.getState().activity[routine];
    return activity?.state === 'running' && activity.id === id;
  };
  let reading = false;
  let more = false;
  const read = async () => {
    more = true;
    if (reading) return;
    reading = true;
    try {
      while (more && going()) {
        more = false;
        const soFar = await andesClient.get<AnalysisSoFar>(path, {
          timeoutMs: TIMEOUTS.caseLoad,
        });
        useAnalysesStore.getState().soFar(id, request, soFar, analysis);
      }
    } catch {
      // The run ended meanwhile, or it could not be read: its request has the whole answer.
    } finally {
      reading = false;
    }
  };
  const unfollowJobs = useJobsStore.subscribe((state, before) => {
    const progress = progressOf(state);
    if (progress > 0 && progress !== progressOf(before)) void read();
  });
  const unfollowRuns = useAnalysesStore.subscribe(() => {
    if (going()) return;
    unfollowJobs();
    unfollowRuns();
  });
}
