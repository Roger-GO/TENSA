/**
 * A time-domain run as a person makes one: a fault is added in the setup of the run, the run
 * draws itself in the plot while it goes, is stopped half way and keeps what it drew, and the
 * next one starts at once.
 */
import { test, expect } from './fixtures';
import { openCase } from './sldDrawing';
import { openAnalysis } from './workbench';

test('a run with a fault streams into the plot, is stopped half way, and the next one runs to its end', async ({
  page,
}) => {
  await page.addInitScript(() => {
    window.localStorage.setItem('tensa:first-run-coach-v1', 'dismissed');
  });
  await page.goto('/');
  await openCase(page, 'ieee14_full.xlsx');
  await openAnalysis(page, 'tds');

  // ---- a fault at bus 4, cleared after 0.1 s ----
  await page.getByTestId('scheduled-disturbances-add').click();
  const dialog = page.getByTestId('add-event-dialog');
  await dialog.getByLabel('Bus', { exact: true }).selectOption('4');
  await dialog.getByTestId('field-fault-on').fill('1');
  await dialog.getByTestId('field-fault-clear').fill('1.1');
  await dialog.getByTestId('add-event-save').click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByTestId('scheduled-disturbances-list')).toContainText('4');

  // ---- a long run, stopped while it goes ----
  const end = page.getByTestId('field-tds-config-tf');
  await end.fill('1000');
  await page.getByTestId('run-tds-button').click();
  const badge = page.getByTestId('tds-run-status-badge');
  await expect(badge).toHaveAttribute('data-state', 'streaming', { timeout: 60_000 });
  const plot = page.getByTestId('time-series-plot').first();
  await expect(plot).toBeVisible();
  await page.getByTestId('top-bar-abort').click();
  await expect(badge).toHaveAttribute('data-state', 'aborted', { timeout: 30_000 });
  await expect(plot).toBeVisible();

  // ---- the next one starts from the case, and ends where it was asked to ----
  await end.fill('2');
  await page.getByTestId('run-tds-button').click();
  await expect(badge).toHaveAttribute('data-state', 'done', { timeout: 60_000 });
});
