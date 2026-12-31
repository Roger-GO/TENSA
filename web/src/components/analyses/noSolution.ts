/**
 * The engines that ran an analysis and found no solution. They have no values to set beside
 * the others', so they are named first and are in no comparison; the first engine with a
 * solution is what the rest are compared with.
 */
import type { AnalysisReadiness, RunAnalysisResponse } from '@/api/analysisTypes';
import { engineLabel } from '@/lib/engines';
import { inFormWords } from './wording';

type Answered = Pick<RunAnalysisResponse, 'outcomes' | 'unsolved'>;

export function solvedOutcomes({ outcomes, unsolved }: Answered) {
  const without = new Set((unsolved ?? []).map(({ engine }) => engine));
  return outcomes.filter(
    (outcome) => outcome.ran && outcome.document !== null && !without.has(outcome.engine),
  );
}

/** One line for each engine that found no solution, with what it says of it. */
export function noSolutionLines(
  response: Answered,
  analysis: AnalysisReadiness | null,
): { engine: string; text: string }[] {
  const solved = solvedOutcomes(response);
  const compared =
    solved.length > 1
      ? ' It is left out of the comparison.'
      : solved[0] !== undefined
        ? ` Only ${engineLabel(solved[0].engine)} has a solution, so nothing is compared.`
        : '';
  return (response.unsolved ?? []).map(({ engine, status }) => {
    const said = inFormWords(status, analysis).trim();
    const reason = said === '' ? '.' : `: ${said}${/[.!?]$/.test(said) ? '' : '.'}`;
    return { engine, text: `${engineLabel(engine)} found no solution${reason}${compared}` };
  });
}
