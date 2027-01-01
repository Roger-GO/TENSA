/** How the plots of an analysis tell their lines apart: a colour a line, a dash an engine. */
export const DASHES: readonly number[][] = [[], [6, 4], [2, 3], [9, 3, 2, 3], [1, 3]];

/**
 * The box of a plot. It takes three quarters of the results view it is in (`RESULTS_VIEW`
 * is the box `cqh` counts from), or half of it where a study draws several plots, and in a
 * short one no less than what leaves the curves room. The legend scrolls in its own few
 * rows: the names of twelve elements on three engines would otherwise take the plot.
 */
const PLOT_LEGEND = '[&_.u-legend]:max-h-20 [&_.u-legend]:overflow-y-auto';
export const PLOT_BOX = `h-[max(18rem,75cqh)] ${PLOT_LEGEND}`;
export const STUDY_PLOT_BOX = `h-[max(18rem,50cqh)] ${PLOT_LEGEND}`;
export const RESULTS_VIEW = '[container-type:size]';

/** The most height of a table: what the view leaves the only one, or over half of the view. */
export const ONLY_TABLE = 'max-h-[max(20rem,calc(100cqh-9rem))]';
export const ONE_OF_TABLES = 'max-h-[max(20rem,60cqh)]';

/** The most lines one plot draws at once. */
export const MAX_LINES = 12;
