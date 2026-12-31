/**
 * A session is TENSA's and has no engine: whichever engine an analysis runs on, its answer is
 * shown where that of any other is, and the disturbances of the system are the same for all.
 *
 * What the server can run is read from the server, and a test whose engine is not installed
 * there is skipped.
 */
import { test, expect } from './fixtures';
import type { Page } from './fixtures';
import { openCase } from './sldDrawing';
import { openAnalysis, showResults } from './workbench';

const FIRST_RUN_COACH_KEY = 'tensa:first-run-coach-v1';
const NAMES: Record<string, string> = {
  andes: 'ANDES',
  sienna: 'Sienna',
  pandapower: 'pandapower',
  veragrid: 'VeraGrid',
};

// The first run of an engine starts it, a minute or more on a busy machine.
const START = 200_000;
test.setTimeout(420_000);

test.beforeEach(async ({ page }) => {
  await page.addInitScript((key) => {
    try {
      window.localStorage.setItem(key, 'dismissed');
    } catch {
      // Storage unavailable: the coach shows, which does not block the test.
    }
  }, FIRST_RUN_COACH_KEY);
});

/** The engines of the server that have the analysis and can run it here. */
async function enginesOf(page: Page, routine: string): Promise<string[]> {
  const boxes = page
    .getByTestId(`analysis-setup-${routine}`)
    .locator('input[type="checkbox"][data-testid^="analysis-engine-"]:enabled');
  await expect(boxes.first()).toBeVisible({ timeout: 90_000 });
  const ids = await boxes.evaluateAll((all) => all.map((box) => box.getAttribute('data-testid')!));
  return ids.map((id) => id.replace('analysis-engine-', ''));
}

/** Tick these engines and no other. */
async function choose(page: Page, engines: readonly string[]): Promise<void> {
  for (const engine of engines) await page.getByTestId(`analysis-engine-${engine}`).check();
  const ticked = page.locator('input[data-testid^="analysis-engine-"]:checked');
  for (const id of await ticked.evaluateAll((all) =>
    all.map((box) => box.getAttribute('data-testid')!),
  )) {
    if (!engines.includes(id.replace('analysis-engine-', ''))) await page.getByTestId(id).uncheck();
  }
  await expect(ticked).toHaveCount(engines.length);
}

async function addFault(page: Page, bus: string): Promise<void> {
  await page.getByTestId('scheduled-disturbances-add').click();
  await page.getByTestId('bus-idx-select').selectOption(bus);
  await page.getByTestId('field-fault-on').fill('0.2');
  await page.getByTestId('field-fault-clear').fill('0.25');
  await page.getByTestId('add-event-save').click();
  await expect(page.getByTestId('add-event-dialog')).toHaveCount(0);
  await expect(page.getByTestId('scheduled-disturbances')).toContainText(/Fault on bus/);
}

for (const engine of ['pandapower', 'veragrid']) {
  test(`a power flow in ${NAMES[engine]} is on the diagram and in the tables`, async ({ page }) => {
    await page.goto('/');
    await openCase(page, 'ieee14_full.xlsx');
    await openAnalysis(page, 'pflow');
    test.skip(!(await enginesOf(page, 'pflow')).includes(engine), `${engine} is not installed`);
    await choose(page, [engine]);

    const [reply] = await Promise.all([
      page.waitForResponse(
        (response) =>
          response.request().method() === 'POST' &&
          new URL(response.url()).pathname.endsWith('/pflow'),
        { timeout: START },
      ),
      page.getByTestId('run-pflow-button').click(),
    ]);
    const solved = (await reply.json()) as {
      engine: string;
      converged: boolean;
      bus_voltages: Record<string, number>;
    };
    expect(solved).toMatchObject({ engine, converged: true });

    // The diagram says whose values it has, and has them.
    await expect(page.getByTestId('result-source-pflow').first()).toHaveText(
      `Power flow from ${NAMES[engine]}`,
    );
    const voltage = solved.bus_voltages['14']!.toFixed(3);
    await expect(page.getByTestId('bus-node-14')).toContainText(voltage);
    await page.getByTestId('bottom-drawer-tab-buses').click();
    await expect(page.getByTestId('buses-grid-cell-14-v')).toContainText(voltage);
  });
}

test('a time-domain run of an engine that is not ANDES is drawn in the Plot tab', async ({
  page,
}) => {
  await page.goto('/');
  await openCase(page, 'wscc9.xlsx');
  await openAnalysis(page, 'tds');
  const available = await enginesOf(page, 'tds');
  const engine = ['sienna', 'veragrid'].find((one) => available.includes(one));
  test.skip(engine === undefined, 'no engine but ANDES runs a time-domain simulation here');
  await choose(page, [engine!]);
  await addFault(page, '7');
  await page.getByLabel('End time (tf, s)').fill('1');
  await page.getByTestId('run-tds-button').click();

  await expect(page.getByTestId('tds-run-status-badge')).toContainText('Done at t=1.00', {
    timeout: START,
  });
  await showResults(page, 'plot');
  await expect(page.getByTestId('time-series-plot').first()).toBeVisible();
  await expect(page.getByTestId(/^run-legend-name-/).first()).toHaveText(
    new RegExp(`\\(${NAMES[engine!]}\\) - fault bus 7`),
  );
});

test('one disturbance acts in every engine that runs', async ({ page }) => {
  await page.goto('/');
  await openCase(page, 'wscc9.xlsx');
  await openAnalysis(page, 'tds');
  test.skip(
    !(await enginesOf(page, 'tds')).includes('veragrid'),
    'the server has no second engine that starts at once',
  );
  // Added with one engine ticked, and kept as it is when another is.
  await choose(page, ['andes']);
  await addFault(page, '7');
  await choose(page, ['andes', 'veragrid']);
  await expect(page.getByTestId('scheduled-disturbances')).toContainText(/Fault on bus/);

  const [reply] = await Promise.all([
    page.waitForResponse(
      (response) =>
        response.request().method() === 'POST' &&
        new URL(response.url()).pathname.endsWith('/analyses'),
      { timeout: START },
    ),
    page.getByTestId('analysis-run').click(),
  ]);
  expect(reply.status(), await reply.text()).toBe(200);
  const { outcomes } = (await reply.json()) as {
    outcomes: {
      engine: string;
      ran: boolean;
      document: { series: { quantity: string; of: string; y: (number | null)[] }[] };
    }[];
  };
  expect(outcomes.map((one) => [one.engine, one.ran])).toEqual([
    ['andes', true],
    ['veragrid', true],
  ]);
  for (const { engine, document } of outcomes) {
    const { y } = document.series.find((s) => s.quantity === 'voltage' && s.of === 'bus:7')!;
    const seen = y.filter((v): v is number => v !== null);
    expect(Math.min(...seen), `the fault acts in ${engine}`).toBeLessThan(0.7 * seen[0]!);
  }

  // Both runs are in the plot, each named by its engine and by the one fault.
  await showResults(page, 'plot');
  for (const name of ['ANDES', 'VeraGrid']) {
    await expect(
      page
        .getByTestId(/^run-legend-name-/)
        .filter({ hasText: `(${name}) - fault bus 7`, visible: true }),
    ).toHaveCount(1);
  }
});
