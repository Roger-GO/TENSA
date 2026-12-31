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

/** Where the run waited for its engine to start, which it does once: ` (started in 40 s)`. */
function startText(outcome: AnalysisOutcome): string {
  const seconds = Math.round(outcome.start_seconds);
  return outcome.ran && seconds >= 1 ? ` (started in ${seconds} s, once)` : '';
}

/** `Sienna: done in 2.9 s (started in 40 s, once)` */
export function endText(outcome: AnalysisOutcome): string {
  const end = endOf(outcome);
  const time = `${outcome.seconds.toFixed(1)} s`;
  const partway = outcome.ran ? ` after ${time}, with what it had` : '';
  return `${engineLabel(outcome.engine)}: ${end === 'done' ? `done in ${time}` : `${end}${partway}`}${startText(outcome)}`;
}

/** Why a run that has an answer ended before it was through: the first of its notes. */
export function whyItEnded(outcome: AnalysisOutcome): string | null {
  return outcome.ran && endOf(outcome) !== 'done' ? (outcome.notes[0] ?? null) : null;
}

/** Why an engine has no answer, and what can be done about it where the page knows of a way. */
export function reasonOf(
  outcome: AnalysisOutcome,
  analysis: AnalysisReadiness | null,
): { text: string; after: string } {
  const engine = engineLabel(outcome.engine);
  const models = unsupportedModels(outcome.problem, engine);
  if (models !== null) {
    return {
      text: `${models}.`,
      after: `Tick "Leave out models ${engine} lacks" in the ${engine} options of the Analysis tab to run without them, or run the analysis on another engine.`,
    };
  }
  return {
    text:
      outcome.problem === null
        ? `${engine} did not return a result.`
        : inFormWords(outcome.problem.detail, analysis),
    after: '',
  };
}
