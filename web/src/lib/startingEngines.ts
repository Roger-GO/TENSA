/**
 * Which engines an analysis starts on, before the person has chosen any for this case.
 *
 * The first screen reads this (the Run button runs an analysis on them), so it stays apart
 * from the form of the analysis, which is loaded when it is opened.
 */
import type { AnalysisEngine, AnalysisReadiness } from '@/api/analysisTypes';

/**
 * What each engine of an analysis needs that the case does not have and the other engines do
 * without, in the server's words. One that is needed only with an option is not among them;
 * one that an option settles is, since the engine runs less of the case than the others.
 */
export function unmetNeeds(analysis: AnalysisReadiness): Map<string, string> {
  const needs = new Map<string, string>();
  for (const need of analysis.conditional) {
    if (need.when !== '' && need.settled_by === '') continue;
    for (const engine of need.engines) if (!needs.has(engine)) needs.set(engine, need.detail);
  }
  return needs;
}

/** The engines chosen on another case, without those that wait for something in this one. */
export function withoutWaiting(
  chosen: readonly string[] | undefined,
  waiting: ReadonlyMap<string, string>,
): readonly string[] | undefined {
  const able = chosen?.filter((engine) => !waiting.has(engine));
  return able?.length === 0 && chosen?.length !== 0 ? undefined : able;
}

/**
 * The engines an analysis starts on: the ones chosen last, or the first that can run it.
 * One that is slow to start (`slow`) is taken only once it has been started, or where no
 * other has the analysis, and one that waits for something the case lacks (`waiting`) only
 * where they all do.
 */
export function startingEngines(
  engines: readonly Pick<AnalysisEngine, 'engine' | 'available'>[],
  remembered: readonly string[] | undefined,
  started: readonly string[] = [],
  slow: readonly string[] = [],
  waiting: ReadonlyMap<string, string> = new Map(),
): string[] {
  const available = engines.filter((entry) => entry.available).map((entry) => entry.engine);
  const kept = (remembered ?? []).filter((engine) => available.includes(engine));
  if (remembered !== undefined && (kept.length > 0 || remembered.length === 0)) return kept;
  const able = available.filter((engine) => !waiting.has(engine));
  const from = able.length > 0 ? able : available;
  const next = from.find((engine) => started.includes(engine) || !slow.includes(engine)) ?? from[0];
  return next === undefined ? [] : [next];
}
