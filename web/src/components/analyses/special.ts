/**
 * What the form of an analysis has beside its options.
 *
 * The request carries a load model and the disturbances apart from the options,
 * and the list of analyses does not say which of them read these, so the two sets
 * are named here. Nothing else in the form knows an analysis by name.
 */
import type { AnalysisRoutine } from '@/api/analysisTypes';

/** Runs over time, in which the scheduled disturbances act. */
export const TAKES_DISTURBANCES: ReadonlySet<AnalysisRoutine> = new Set(['tds']);

/** Models of the loads a dynamic analysis can be given. */
export const TAKES_LOAD_MODEL: ReadonlySet<AnalysisRoutine> = new Set(['tds', 'eig']);
