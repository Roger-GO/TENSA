/**
 * Where the parts of a study are in the UI: an analysis is set up and run in the
 * Analysis tab of the right sidebar, and its result is in the Results bar.
 */
import { expect } from './fixtures';
import type { Page } from './fixtures';

/** A tab of the Results bar (`ResultsTab` in `src/store/layout.ts`). */
export type ResultsTab =
  'plot' | 'pf' | 'eig' | 'cpf' | 'se' | 'engines' | 'violations' | 'activity' | 'messages';

/** Pick an analysis in the Analysis tab, by the name the API gives it (`pflow`, `tds`, ...). */
export async function openAnalysis(page: Page, routine: string): Promise<void> {
  await page.getByTestId('right-sidebar-tab-analysis').click();
  await page.getByTestId(`analysis-option-${routine}`).click();
  await expect(page.getByTestId(`analysis-setup-${routine}`)).toBeVisible();
}

/** Show a tab of the Results bar, which opens the bar when it is collapsed. */
export async function showResults(page: Page, tab: ResultsTab): Promise<void> {
  await page.getByTestId(`results-drawer-tab-${tab}`).click();
  await expect(page.getByTestId(`results-drawer-tab-content-${tab}`)).toBeVisible();
}

/** Start a time-domain run with the settings the form has. */
export async function startTds(page: Page): Promise<void> {
  await openAnalysis(page, 'tds');
  await page.getByTestId('run-tds-button').click();
}
