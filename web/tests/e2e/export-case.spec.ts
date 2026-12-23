/**
 * The export of the open case for another engine, against the server that writes it:
 * the formats it lists, the files it leaves, what it says they leave out, and the
 * question before a file is replaced.
 */
import { expect, test } from './fixtures';
import { openCase } from './sldDrawing';

test('the open case is exported, and a file in the way is replaced only when asked', async ({
  page,
}) => {
  await page.addInitScript(() => {
    window.localStorage.setItem('tensa:first-run-coach-v1', 'dismissed');
  });
  await page.goto('/');
  await openCase(page, 'kundur_full.xlsx');
  await page.getByTestId('topbar-menu-workspace-trigger').click();
  await page.getByTestId('topbar-menu-workspace-export-case').click();
  const dialog = page.getByRole('dialog', { name: 'Export for another engine' });
  await dialog.getByTestId('export-format-psse').check();
  const name = `export-e2e-${Date.now()}`;
  await dialog.getByTestId('export-filename').fill(name);

  const written = () =>
    page.waitForResponse(
      (reply) => reply.request().method() === 'POST' && reply.url().endsWith('/export'),
    );
  await expect(dialog.getByTestId('export-confirm')).toBeInViewport();
  const [first] = await Promise.all([written(), dialog.getByTestId('export-confirm').click()]);
  expect(first.status(), await first.text()).toBe(201);
  const answer = (await first.json()) as { files: string[]; notes: string[] };
  expect(answer.files).toEqual([`${name}.raw`, `${name}.dyr`]);
  await expect(
    page.locator('[data-sonner-toast]').filter({ hasText: `Exported ${name}.raw` }),
  ).toBeVisible();

  // The dialog stays for what the files leave out, and closes when they leave out nothing.
  if (answer.notes.length > 0) {
    await expect(dialog.getByTestId('export-notes').getByRole('listitem')).toHaveCount(
      answer.notes.length,
    );
  } else {
    await expect(dialog).toHaveCount(0);
    await page.getByTestId('topbar-menu-workspace-trigger').click();
    await page.getByTestId('topbar-menu-workspace-export-case').click();
    await dialog.getByTestId('export-format-psse').check();
    await dialog.getByTestId('export-filename').fill(name);
  }

  const [refused] = await Promise.all([written(), dialog.getByTestId('export-confirm').click()]);
  expect(refused.status()).toBe(409);
  await expect(dialog.getByTestId('export-conflict')).toContainText(`${name}.raw`);
  const [replaced] = await Promise.all([written(), dialog.getByTestId('export-replace').click()]);
  expect(replaced.status(), await replaced.text()).toBe(201);

  // The open case is the one it was.
  await expect(page.getByTestId('case-nav-loaded-name')).toHaveText('kundur_full.xlsx');
});
