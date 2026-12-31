/**
 * What a time-domain run keeps of the case it is of, so that it reads the same after
 * another case is opened: the bases of its units, the name of the case and of what
 * disturbs it, and the keys of its elements.
 */
import { fetchKeyListing } from '@/api/queries/compare';
import { stemOf } from '@/lib/paths';
import { describeScenario } from '@/lib/runLabel';
import { unitBasesOf } from '@/lib/units';
import { useCaseStore } from '@/store/case';
import { disturbanceTime, disturbedCase } from '@/lib/disturbances';
import { useDisturbanceStore } from '@/store/disturbance';
import { useRunsStore, type StartRunPayload } from '@/store/runs';

export type RunAbout = Pick<StartRunPayload, 'bases' | 'scenario' | 'disturbedAt' | 'caseName'>;

/** The case and the disturbances as they are when a run starts. */
export function runAboutNow(): RunAbout {
  const { topology, selection } = useCaseStore.getState();
  const specs = useDisturbanceStore.getState().disturbances.map((d) => d.spec);
  const scenario = describeScenario(specs, disturbedCase(topology));
  // When the system is first disturbed, by what is scheduled here or by an event of the
  // case's own: the response metrics offer to start there.
  const times = [...specs.map(disturbanceTime), ...(topology?.events ?? []).map((e) => e.t)].filter(
    (t) => Number.isFinite(t) && t >= 0,
  );
  return {
    bases: unitBasesOf(topology),
    ...(scenario === undefined ? {} : { scenario }),
    ...(times.length === 0 ? {} : { disturbedAt: Math.min(...times) }),
    // A system with no file behind it has no name to keep.
    ...(selection === null || selection.primaryPath === null
      ? {}
      : { caseName: stemOf(selection.primaryPath) }),
  };
}

/** By run of an analysis on chosen engines: what it was of when it was sent off. */
const kept = new Map<number, RunAbout>();

export function keepAbout(run: number): void {
  kept.set(run, runAboutNow());
}

export function aboutOf(run: number): RunAbout {
  return kept.get(run) ?? runAboutNow();
}

/** Read the keys of the case for a run that ended, which a comparison sends back with it. */
export function recordKeys(sessionId: string, runId: string): void {
  fetchKeyListing(sessionId).then(
    (keys) => useRunsStore.getState().setRunKeys(runId, keys),
    // A comparison then reads the run by the names of its columns.
    (err: unknown) => console.warn('Could not read the keys of the case for the run', err),
  );
}
