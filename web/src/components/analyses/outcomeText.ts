/** How one engine's part of a run ended, in words. */
import type { AnalysisOutcome, AnalysisReadiness } from '@/api/analysisTypes';
import { engineLabel } from '@/lib/engines';
import { unsupportedModels } from '@/lib/unsupportedModels';
import { STOPPED } from '@/store/analyses';
import { inFormWords } from './wording';

/** A run that was stopped, or failed partway, can still have an answer. */
export function endOf(outcome: AnalysisOutcome): 'done' | 'stopped' | 'failed' {
  if (!outcome.ran) return outcome.problem?.category === STOPPED ? 'stopped' : 'failed';
  const status = outcome.document?.status;
  return status === 'aborted' ? 'stopped' : status === 'failed' ? 'failed' : 'done';
}

/** `ANDES: done in 2.9 s` */
export function endText(outcome: AnalysisOutcome): string {
  const end = endOf(outcome);
  const time = `${outcome.seconds.toFixed(1)} s`;
  const partway = outcome.ran ? ` after ${time}, with what it had` : '';
  return `${engineLabel(outcome.engine)}: ${end === 'done' ? `done in ${time}` : `${end}${partway}`}`;
}

/** Why a run that has an answer ended before it was through: the first of its notes. */
export function whyItEnded(outcome: AnalysisOutcome): string | null {
  return outcome.ran && endOf(outcome) !== 'done' ? (outcome.notes[0] ?? null) : null;
}

/** Why an engine has no answer. */
export function reasonOf(outcome: AnalysisOutcome, analysis: AnalysisReadiness | null): string {
  const models = unsupportedModels(outcome.problem);
  if (models !== null) {
    const engine = engineLabel(outcome.engine);
    return `${engine} does not have these dynamic models of the case: ${models}. Tick "Leave out models ${engine} lacks" in the ${engine} options of the Analysis tab to run without them, or run the analysis on another engine.`;
  }
  return outcome.problem === null
    ? `${engineLabel(outcome.engine)} did not return a result.`
    : inFormWords(outcome.problem.detail, analysis);
}
