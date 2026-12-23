/**
 * The first seconds of the page. The list of cases is there before the server has
 * started a session, and a session can be refused: a case that is picked then opens
 * once there is one, and a page with none says so and asks again when told to.
 */
import { test, expect } from './fixtures';

const SESSIONS = '**/api/sessions';

test('a case picked before the session is there opens when it is', async ({ page }) => {
  let answer: () => void = () => {};
  const held = new Promise<void>((resolve) => (answer = resolve));
  await page.route(SESSIONS, async (route) => {
    if (route.request().method() === 'POST') await held;
    await route.continue();
  });
  await page.goto('/');
  await page.getByTestId('saved-cases-row-ieee14_full.xlsx').click();
  await expect(page.getByText('Loading ieee14_full.xlsx…').first()).toBeVisible();
  answer();
  await expect(page.getByTestId('analysis-list')).toBeVisible({ timeout: 90_000 });
  await expect(page.getByRole('complementary', { name: 'Case navigation' })).toContainText(
    /Loaded case\s*ieee14_full\.xlsx/,
  );
});

test('a session that is refused is said, and picking a case asks again', async ({ page }) => {
  let full = true;
  await page.route(SESSIONS, async (route) => {
    if (route.request().method() !== 'POST' || !full) {
      await route.continue();
      return;
    }
    await route.fulfill({
      status: 429,
      contentType: 'application/problem+json',
      body: JSON.stringify({
        type: 'about:blank',
        title: 'Too Many Requests',
        status: 429,
        detail: 'max_sessions cap reached (4 active)',
        instance: null,
      }),
    });
  });
  await page.goto('/');
  await expect(page.getByText('TENSA could not start a session')).toBeVisible();
  const row = page.getByTestId('saved-cases-row-ieee14_full.xlsx');
  await row.click();
  await expect(page.getByText('Could not open ieee14_full.xlsx')).toBeVisible();

  full = false;
  await row.click();
  await expect(page.getByTestId('analysis-list')).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText('TENSA could not start a session')).toHaveCount(0);
});
