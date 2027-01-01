/**
 * What is typed in a dialog stays in the dialog: no filter behind it changes and no
 * shortcut of the page runs, and the focus goes back to what opened the dialog.
 */
import { test, expect } from './fixtures';
import type { Locator, Page } from './fixtures';
import { openCase } from './sldDrawing';

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    window.localStorage.setItem('tensa:first-run-coach-v1', 'dismissed');
  });
  await page.goto('/');
  await openCase(page, 'ieee14_full.xlsx');
});

/** Open Save snapshot from its button in the sidebar, and answer with its name field. */
async function openSnapshot(page: Page): Promise<Locator> {
  await page.getByTestId('saved-cases-save-snapshot').click();
  const name = page.getByTestId('save-snapshot-name-input');
  await expect(name).toBeFocused();
  return name;
}

test('a name typed in a dialog does not reach the filter of the table behind it', async ({
  page,
}) => {
  const filter = page.getByRole('textbox', { name: 'Filter rows' }).first();
  await expect(filter).toHaveValue('');
  const name = await openSnapshot(page);
  await name.pressSequentially('test-1', { delay: 30 });
  await expect(name).toHaveValue('test-1');
  await name.press('Escape');
  await expect(page.getByTestId('save-snapshot-dialog')).toHaveCount(0);
  await expect(filter).toHaveValue('');
  await expect(page.getByTestId(/^buses-grid-row-/)).toHaveCount(14);
});

test('a question mark typed in a dialog opens no list of shortcuts', async ({ page }) => {
  const name = await openSnapshot(page);
  await name.press('?');
  await expect(name).toHaveValue('?');
  await expect(page.getByTestId('shortcut-cheatsheet')).toHaveCount(0);
  // The same key on the page does open it.
  await name.press('Escape');
  await expect(page.getByTestId('save-snapshot-dialog')).toHaveCount(0);
  await page.locator('body').press('?');
  await expect(page.getByTestId('shortcut-cheatsheet')).toBeVisible();
});

test('a dialog that is closed gives the focus back to the button that opened it', async ({
  page,
}) => {
  const opener = page.getByTestId('saved-cases-save-snapshot');
  await opener.focus();
  await opener.press('Enter');
  await expect(page.getByTestId('save-snapshot-name-input')).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('save-snapshot-dialog')).toHaveCount(0);
  await expect(opener).toBeFocused();
});
