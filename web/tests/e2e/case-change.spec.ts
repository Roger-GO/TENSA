/**
 * Going from one case to another: the server holds the new one afterwards, and
 * nothing of the old one stays on the page. It runs against a real server whose
 * workspace has the example cases.
 */
import { test, expect } from './fixtures';
import type { Page } from './fixtures';
import { openCase } from './sldDrawing';

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    window.localStorage.setItem('tensa:first-run-coach-v1', 'dismissed');
  });
  await page.goto('/');
});

/** The buses the diagram shows. */
const buses = (page: Page) => page.getByTestId(/^bus-node-\d+$/);

test('a case is changed for another with Change case, and the page and the server hold the new one', async ({
  page,
}) => {
  await openCase(page, 'ieee14_full.xlsx');
  await expect(buses(page)).toHaveCount(14, { timeout: 30_000 });

  // Change case says what is lost, and a way back leaves the case as it is.
  await page.getByRole('button', { name: 'Change case' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('Change case?');
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(buses(page)).toHaveCount(14);

  await page.getByRole('button', { name: 'Change case' }).click();
  await page.getByRole('button', { name: 'Discard & change case' }).click();
  await expect(buses(page)).toHaveCount(0);

  const loaded = page.waitForResponse(
    (response) => new URL(response.url()).pathname.endsWith('/case') && response.ok(),
  );
  await openCase(page, 'kundur_full.xlsx');
  const held = await page.request.get((await loaded).url().replace(/\/case$/, '/topology'));
  expect(((await held.json()) as { buses: unknown[] }).buses).toHaveLength(10);
  await expect(buses(page)).toHaveCount(10, { timeout: 30_000 });
  await expect(page.getByTestId('case-nav-loaded-name')).toHaveText('kundur_full.xlsx');
});

test('the case that is open is not opened again by a click on its own row', async ({ page }) => {
  await openCase(page, 'ieee14_full.xlsx');
  await expect(buses(page)).toHaveCount(14, { timeout: 30_000 });
  const asked: string[] = [];
  page.on('request', (request) => {
    if (request.method() === 'POST' && new URL(request.url()).pathname.endsWith('/case')) {
      asked.push(request.url());
    }
  });
  await page.getByTestId('saved-cases-row-ieee14_full.xlsx').click();
  // The page has answered the click by the time another control has answered one.
  await page.getByTestId('topbar-menu-workspace-trigger').click();
  await expect(page.getByTestId('topbar-menu-workspace-save-system')).toBeVisible();
  expect(asked).toEqual([]);
  await page.keyboard.press('Escape');
  await expect(buses(page)).toHaveCount(14);
});
