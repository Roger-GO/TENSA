/**
 * New system asks for the frequency and the base, and both stay with the system.
 *
 *   New system -> Enter -> 60 Hz and 100 MVA -> New system again, which says in the same
 *   dialog that the open one goes -> 50 Hz and 1000 MVA -> add a bus -> reload -> the bus
 *   is back, on 50 Hz and 1000 MVA
 *
 * The line in the Project tab reads both off the system the server holds.
 */
import { test, expect, reloadWithCase } from './fixtures';

test('a new system asks for its frequency and its base, and a reload gives both back', async ({
  page,
}) => {
  page.setDefaultTimeout(30_000);
  page.on('dialog', (dialog) => void dialog.accept());
  await page.goto('/');
  const dialog = page.getByRole('dialog', { name: 'New system' });
  const base = page.getByTestId('case-nav-base');
  // The first system of a session waits for its engine to start.
  const starting = { timeout: 60_000 };

  await page.getByTestId('new-system-button').click();
  await expect(dialog.getByLabel('60 Hz')).toBeFocused();
  await expect(dialog.getByTestId('new-system-replaces')).toHaveCount(0);
  await page.keyboard.press('Enter');
  await expect(dialog).toHaveCount(0);
  await expect(base).toHaveText('60 Hz, system base 100 MVA', starting);

  await page.getByTestId('new-system-button').click();
  await expect(dialog.getByTestId('new-system-replaces')).toBeVisible();
  await dialog.getByLabel('50 Hz').check();
  await dialog.getByLabel('System base (MVA)').fill('1000');
  await page.keyboard.press('Enter');
  await expect(base).toHaveText('50 Hz, system base 1000 MVA', starting);

  await page.getByTestId('add-element-button').click();
  await page.getByTestId('add-element-kind').selectOption('Bus');
  const form = page.getByTestId('element-form-Bus');
  await form.getByTestId('field-vn_kv').locator('input').first().fill('110');
  await form.getByTestId('element-form-submit').click();
  await expect(page.getByTestId(/^bus-node-/)).toHaveCount(1);

  await reloadWithCase(page);
  await expect(page.getByTestId(/^bus-node-/)).toHaveCount(1, { timeout: 60_000 });
  await expect(base).toHaveText('50 Hz, system base 1000 MVA', starting);
});
