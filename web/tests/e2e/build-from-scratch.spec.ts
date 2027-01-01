/**
 * A system built by hand in the page, from an empty one to the results that are
 * published for it: the 3-machine 9-bus system of Anderson and Fouad, each of its
 * elements added through the form, then the analyses that need the network, the
 * costs, the ratings and the machines, then the file it is saved in.
 *
 * What an analysis is held to:
 *  - the power flow: Anderson and Fouad, "Power System Control and Stability",
 *    figure 2.19 (71.6 MW and 27.0 Mvar at bus 1);
 *  - the DC and AC optimal power flow: MATPOWER's case9, 5216.03 and 5296.69 $/h;
 *  - the modes of the machines: example 3.2 of the book, 8.7 and 13.4 rad/s.
 */
import { test, expect, reloadWithCase } from './fixtures';
import type { Page } from './fixtures';
import build from '../fixtures/wscc9-build.json' with { type: 'json' };
import { openAnalysis } from './workbench';

test.setTimeout(600_000);

const FIRST_RUN_COACH_KEY = 'tensa:first-run-coach-v1';

test.beforeEach(async ({ page }) => {
  await page.addInitScript((key) => {
    window.localStorage.setItem(key, 'dismissed');
  }, FIRST_RUN_COACH_KEY);
});

type Params = Record<string, string | number>;

/** The case is on 100 MVA. */
const BASE_MVA = 100;

/** The names the forms have for what the file of the build calls otherwise. */
const FIELD: Record<string, string> = {
  vmax: 'v_max_pu',
  vmin: 'v_min_pu',
  v0: 'v_set_pu',
  a0: 'angle_set_deg',
  bus1: 'from_bus',
  bus2: 'to_bus',
  r: 'r_pu',
  x: 'x_pu',
  b: 'b_pu',
  tap: 'tap',
  rate_a: 'rate_a_mva',
  cost_startup: 'startup_usd',
};
/** The powers, which the file has per unit and the forms ask for in MW and Mvar. */
const POWER: Record<string, string> = {
  p0: 'p_mw',
  q0: 'q_mvar',
  pmax: 'p_max_mw',
  pmin: 'p_min_mw',
  qmax: 'q_max_mvar',
  qmin: 'q_min_mvar',
};

/** What a person types in the form of an element for what the file of the build has. */
function typed(model: string, params: Params): Params {
  if (model === 'GENCLS') {
    const { M, ...rest } = params;
    return { ...rest, H: Number(M) / 2 };
  }
  const out: Params = model === 'Line' ? { given_as: 'pu' } : {};
  for (const [name, value] of Object.entries(params)) {
    if (name === 'Vn') {
      // A device has the base voltage of its bus.
      if (model === 'Bus') out.vn_kv = value;
    } else if (name === 'Sn') out.mbase_mva = value;
    else if (POWER[name]) out[POWER[name]] = Number((Number(value) * BASE_MVA).toFixed(6));
    // A line has no tap of its own: one of 1 is what it is without.
    else if (name === 'tap' && Number(value) === 1) continue;
    else out[FIELD[name] ?? name] = value;
  }
  return out;
}

/** Fill the form of one element the way a user does, folded groups opened, and add it. */
async function addElement(page: Page, model: string, params: Params): Promise<void> {
  await page.getByTestId('add-element-kind').selectOption(model);
  const form = page.getByTestId(`element-form-${model}`);
  await expect(form).toBeVisible();
  for (const group of ['form-advanced-disclosure', 'form-operation-disclosure']) {
    const summary = form.getByTestId(group);
    if (await summary.count()) {
      if (!(await summary.evaluate((el) => el.closest('details')!.open))) {
        await (
          await summary.evaluateHandle((el) =>
            el.tagName === 'SUMMARY' ? el : el.querySelector('summary')!,
          )
        ).click();
      }
    }
  }
  for (const [name, value] of Object.entries(params)) {
    const field = form.getByTestId(`field-${name}`);
    const choice = field.locator('select');
    if (await choice.count()) await choice.first().selectOption(String(value));
    else await field.locator('input').first().fill(String(value));
  }
  // The panel stays open for the next element and says which one was added.
  const [reply] = await Promise.all([
    page.waitForResponse(
      (response) =>
        response.request().method() === 'POST' &&
        new URL(response.url()).pathname.endsWith('/elements'),
    ),
    form.getByTestId('element-form-submit').click(),
  ]);
  expect(reply.ok(), `${model} ${params.idx}: ${await reply.text()}`).toBe(true);
  await expect(page.getByTestId('add-element-success')).toContainText(String(params.idx));
}

/** The parts of the results document this test reads. */
interface Tables {
  pflow: { generators: { key: string; p_mw: number; q_mvar: number }[] };
  opf: { objective_usd_h: number };
  eig: { eigenvalues: { im: number }[] };
}

interface Outcome {
  engine: string;
  ran: boolean;
  problem: { detail?: string } | null;
  document: { tables: Tables } | null;
}

/** Tick exactly these engines, run, and return the tables of each. */
async function runOn(
  page: Page,
  routine: string,
  engines: string[],
  choose?: () => Promise<void>,
): Promise<Record<string, Tables>> {
  await openAnalysis(page, routine);
  const boxes = page.getByTestId('analysis-engines').getByRole('checkbox');
  for (const box of await boxes.all()) {
    const id = (await box.getAttribute('data-testid')) ?? '';
    const name = id.replace('analysis-engine-', '');
    if (engines.includes(name)) await box.check();
  }
  for (const box of await boxes.all()) {
    const id = (await box.getAttribute('data-testid')) ?? '';
    const name = id.replace('analysis-engine-', '');
    if (!engines.includes(name) && (await box.isEnabled())) await box.uncheck();
  }
  await choose?.();
  const [reply] = await Promise.all([
    page.waitForResponse(
      (response) =>
        response.request().method() === 'POST' &&
        new URL(response.url()).pathname.endsWith('/analyses'),
      { timeout: 300_000 },
    ),
    page.getByTestId('analysis-run').click(),
  ]);
  expect(reply.status(), await reply.text()).toBe(200);
  const { outcomes } = (await reply.json()) as { outcomes: Outcome[] };
  expect(outcomes.map((entry) => entry.engine).sort()).toEqual([...engines].sort());
  return Object.fromEntries(
    outcomes.map((entry) => {
      expect(entry.ran, `${entry.engine}: ${entry.problem?.detail}`).toBe(true);
      return [entry.engine, entry.document!.tables];
    }),
  );
}

/** The engines of the server that start at once, for one analysis. */
async function engines(page: Page, routine: string): Promise<string[]> {
  await openAnalysis(page, routine);
  const boxes = page.getByTestId('analysis-engines').getByRole('checkbox');
  const found: string[] = [];
  for (const box of await boxes.all()) {
    if (!(await box.isEnabled())) continue;
    found.push(((await box.getAttribute('data-testid')) ?? '').replace('analysis-engine-', ''));
  }
  return found.filter((name) => name !== 'sienna');
}

async function checkResults(page: Page): Promise<void> {
  const solvers = await engines(page, 'pflow');
  // One engine alone runs from its own form.
  if (solvers.length < 2) {
    await page.getByTestId('run-pflow-button').click();
    await expect(
      page.locator('[data-sonner-toast]').filter({ hasText: /PF converged in \d+ iterations/ }),
    ).toBeVisible({ timeout: 60_000 });
  }
  const answers = solvers.length < 2 ? {} : await runOn(page, 'pflow', solvers);
  for (const [engine, tables] of Object.entries(answers)) {
    const slack = tables.pflow.generators.find((row) => row.key === 'gen:1-1')!;
    expect(slack.p_mw, engine).toBeCloseTo(71.6, 0);
    expect(slack.q_mvar, engine).toBeCloseTo(27.0, 0);
  }
  const opf = await engines(page, 'opf');
  if (opf.length > 0) {
    for (const [model, published, within] of [
      ['dc', 5216.03, 0.5],
      ['ac', 5296.69, 0.5],
    ] as const) {
      const answers = await runOn(page, 'opf', opf, async () => {
        await page.getByLabel('Network model').selectOption(model);
      });
      for (const [engine, tables] of Object.entries(answers)) {
        const found = tables.opf.objective_usd_h;
        expect(Math.abs(found - published), `${engine} ${model}: ${found}`).toBeLessThan(within);
      }
    }
  }
}

test('the nine-bus system is built in the page, solved, saved and opened again', async ({
  page,
}) => {
  page.setDefaultTimeout(30_000);
  await page.goto('/');
  await page.getByTestId('new-system-button').click();
  // The case is a 60 Hz one on 100 MVA, which is what the dialog comes with.
  await page.getByTestId('new-system-start').click();
  await expect(page.getByTestId('sld-empty-system')).toBeVisible({ timeout: 30_000 });
  await page.getByTestId('add-element-button').click();
  for (const { model, params } of build.elements) {
    await addElement(page, model, typed(model, params as unknown as Params));
  }
  await page.getByTestId('add-element-panel').getByRole('button', { name: /close/i }).click();
  await expect(page.getByTestId(/^bus-node-\d+$/)).toHaveCount(9);
  // What was added is in view, wherever the layout put it.
  for (const bus of await page.getByTestId(/^bus-node-\d+$/).all()) {
    await expect(bus).toBeInViewport({ timeout: 5_000 });
  }
  await checkResults(page);

  const swing = await engines(page, 'eig');
  const modal = swing.length < 2 ? {} : await runOn(page, 'eig', swing);
  for (const [engine, tables] of Object.entries(modal)) {
    const modes = tables.eig.eigenvalues
      .map((row) => row.im)
      .filter((im) => im > 0.1)
      .sort((a, b) => a - b);
    expect(modes, engine).toHaveLength(2);
    expect(modes[0]!, engine).toBeCloseTo(8.7, 1);
    expect(modes[1]!, engine).toBeCloseTo(13.4, 1);
  }

  // Saved and opened again it is the same system, costs included.
  const file = `built-${Date.now()}.xlsx`;
  await page.getByTestId('topbar-menu-workspace-trigger').click();
  await page.getByTestId('topbar-menu-workspace-save').click();
  await page.getByTestId('save-filename').fill(file);
  await page.getByTestId('save-confirm').click();
  await expect(page.getByText(file).first()).toBeVisible({ timeout: 30_000 });
  await page.keyboard.press('Escape');
  // It had no file, so that one is the open case now, and a reload of the page reads it.
  await expect(page.getByTestId('case-nav-loaded-name')).toHaveText(file);
  await reloadWithCase(page);
  await expect(page.getByTestId('case-nav-loaded-name')).toHaveText(file);
  await expect(page.getByTestId(/^bus-node-\d+$/)).toHaveCount(9);
  await checkResults(page);
});
