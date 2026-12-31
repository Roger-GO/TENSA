/**
 * The Analysis tab against the server's own list of analyses: what it says of an
 * engine that is not there, and, where the server has a second engine, one
 * analysis run on both and compared.
 *
 * What the server can run is read from the server: with ANDES alone the first test
 * still holds, and the ones that need another engine are skipped.
 */
import { test, expect } from './fixtures';
import type { Page } from './fixtures';
import { openCase } from './sldDrawing';
import { openAnalysis, showResults } from './workbench';

const FIRST_RUN_COACH_KEY = 'tensa:first-run-coach-v1';

test.beforeEach(async ({ page }) => {
  await page.addInitScript((key) => {
    try {
      window.localStorage.setItem(key, 'dismissed');
    } catch {
      // Storage unavailable: the coach shows, which does not block the test.
    }
  }, FIRST_RUN_COACH_KEY);
});

interface Listed {
  routine: string;
  ready: boolean;
  study: boolean;
  comparable: boolean;
  missing: { need: string; detail: string }[];
  options: { required: boolean }[];
  engines: { engine: string; available: boolean; reason: string | null }[];
}

/** Open the case and read the list the page is answered with. */
async function openAndList(page: Page, caseFile: string): Promise<Listed[]> {
  await page.goto('/');
  const [reply] = await Promise.all([
    page.waitForResponse(
      (response) =>
        response.request().method() === 'GET' &&
        new URL(response.url()).pathname.endsWith('/analyses') &&
        response.ok(),
      { timeout: 90_000 },
    ),
    openCase(page, caseFile),
  ]);
  return ((await reply.json()) as { analyses: Listed[] }).analyses;
}

/** Press Run and wait for the answer to the request. */
async function run(page: Page): Promise<{ outcomes: { engine: string; ran: boolean }[] }> {
  const [reply] = await Promise.all([
    page.waitForResponse(
      (response) =>
        response.request().method() === 'POST' &&
        new URL(response.url()).pathname.endsWith('/analyses'),
      // The first run of an engine starts it, a minute or more on a busy machine.
      { timeout: 200_000 },
    ),
    page.getByTestId('analysis-run').click(),
  ]);
  expect(reply.status(), await reply.text()).toBe(200);
  return (await reply.json()) as { outcomes: { engine: string; ran: boolean }[] };
}

test('every analysis of the server is listed, with what the case and the engines lack', async ({
  page,
}) => {
  const analyses = await openAndList(page, 'ieee14_full.xlsx');
  await expect(page.getByTestId('analysis-list').getByRole('option')).toHaveCount(analyses.length);

  const lacking = analyses.find((entry) => entry.missing.length > 0);
  if (lacking !== undefined) {
    await openAnalysis(page, lacking.routine);
    // The first words of it: which elements, and the rest of the reason, are a press away.
    await expect(page.getByTestId('analysis-missing')).toContainText(
      lacking.missing[0]!.detail.split(/[:.]/)[0]!,
    );
    if (lacking.engines.some((entry) => entry.available)) {
      await expect(page.getByTestId('analysis-run')).toBeDisabled();
    }
  }
  // One whose engines cannot run here says why.
  const without = analyses.find((entry) => entry.engines.every((engine) => !engine.available));
  if (without !== undefined) {
    await openAnalysis(page, without.routine);
    const { engine, reason } = without.engines[0]!;
    await expect(page.getByTestId(`analysis-engine-${engine}`)).toBeDisabled();
    await expect(page.getByTestId('analysis-engines')).toContainText(reason!);
  }

  // The search finds one by its name, and its form is there.
  await page.getByTestId('analysis-search').fill('power flow');
  await openAnalysis(page, 'pflow');
  await expect(page.getByTestId('run-pflow-button')).toBeEnabled();
});

test.setTimeout(300_000);

test('one power flow on two engines is compared where its results are', async ({ page }) => {
  const analyses = await openAndList(page, 'ieee14_full.xlsx');
  const second = analyses
    .find((entry) => entry.routine === 'pflow')!
    .engines.find((entry) => entry.available && !['andes', 'sienna'].includes(entry.engine));
  test.skip(second === undefined, 'the server has no second engine that starts at once');

  await openAnalysis(page, 'pflow');
  await page.getByTestId(`analysis-engine-${second!.engine}`).check();
  await expect(page.getByTestId('analysis-tolerances')).toBeVisible();
  // Run is in view with the whole form above it.
  await expect(page.getByTestId('analysis-run')).toBeInViewport();
  const answer = await run(page);
  await expect(page.getByTestId('analysis-run-status')).toContainText('ANDES: done in');
  expect(answer.outcomes).toMatchObject([
    { engine: 'andes', ran: true },
    { engine: second!.engine, ran: true },
  ]);
  // The values go where one engine's do, with the choice of whose; the Analyses tab compares.
  const source = page.getByTestId('result-source-pflow-pick').first();
  await expect(source).toHaveValue('andes');
  await source.selectOption(second!.engine);
  await expect(source).toHaveValue(second!.engine);
  await showResults(page, 'engines');
  await expect(page.getByTestId('analysis-differences')).toBeVisible();

  // On one engine there is nothing to compare.
  await page.getByTestId('analysis-engine-andes').uncheck();
  await expect(page.getByTestId('analysis-tolerances')).toHaveCount(0);
  await expect(page.getByTestId('run-pflow-button')).toBeEnabled();
});

test('a study shows its answer in the Results bar', async ({ page }) => {
  const analyses = await openAndList(page, 'kundur_full.xlsx');
  const study = analyses.find(
    (entry) =>
      entry.study &&
      entry.ready &&
      entry.options.every((option) => !option.required) &&
      entry.engines.some((engine) => engine.available && engine.engine !== 'andes'),
  );
  test.skip(study === undefined, 'no engine of the server has a study this case is ready for');

  await openAnalysis(page, study!.routine);
  for (const { engine, available } of study!.engines) {
    if (available)
      await page.getByTestId(`analysis-engine-${engine}`).setChecked(engine !== 'andes');
  }
  const answer = await run(page);
  const ran = answer.outcomes.find((entry) => entry.ran);
  expect(ran, JSON.stringify(answer.outcomes)).toBeDefined();
  await expect(page.getByTestId(`study-${study!.routine}-${ran!.engine}`)).toBeVisible();
});
