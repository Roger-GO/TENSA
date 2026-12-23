/**
 * Every tab of the Results bar can be reached at any width of the window: where the row
 * does not fit, its two arrows bring the rest into view, and a tab that is chosen from
 * elsewhere is brought into view too. jsdom lays nothing out, so this is where the row is
 * held to what a browser makes of it.
 */
import { expect, test, type Page } from './fixtures';

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    window.localStorage.setItem('tensa:first-run-coach-v1', 'dismissed');
  });
});

/** Whether the whole tab shows inside its row. */
async function shows(page: Page, tab: string): Promise<boolean> {
  return page.getByTestId(`results-drawer-tab-${tab}`).evaluate((element) => {
    const box = element.getBoundingClientRect();
    const row = element.parentElement!.getBoundingClientRect();
    return box.left >= row.left - 1 && box.right <= row.right + 1;
  });
}

test('the tabs of the Results bar are reachable at any width', async ({ page }) => {
  await page.goto('/');
  const more = page.getByTestId('results-drawer-tabs-more');
  const earlier = page.getByTestId('results-drawer-tabs-earlier');
  for (const width of [2400, 1920, 1400, 1280, 1024]) {
    await page.setViewportSize({ width, height: 800 });
    await page.getByTestId('results-drawer-tab-plot').click();
    await expect.poll(() => shows(page, 'plot')).toBe(true);
    // The arrows are there exactly while there is something they lead to.
    await expect
      .poll(async () => (await shows(page, 'messages')) === ((await more.count()) === 0))
      .toBe(true);
    for (let press = 0; press < 12 && !(await shows(page, 'messages')); press += 1) {
      await more.click();
    }
    expect(await shows(page, 'messages'), `Messages at ${width} px`).toBe(true);
    await page.getByTestId('results-drawer-tab-messages').click();
    await expect(page.getByTestId('results-drawer-tab-content-messages')).toBeVisible();
    if ((await more.count()) > 0) {
      await expect(more).toBeDisabled();
      for (let press = 0; press < 12 && !(await shows(page, 'plot')); press += 1) {
        await earlier.click();
      }
      expect(await shows(page, 'plot'), `Plot at ${width} px`).toBe(true);
    }
  }
});
