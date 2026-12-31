/**
 * What the page says of the case is what the case says, before a change, at it and after it.
 *
 *   New system -> two buses of one voltage, a transformer between them, a generator with no
 *   limits, a load and its ZIP record -> the transformer is selected as one -> the bus tables
 *   say that no voltage limit is given -> the load has one row, with its voltage dependence
 *   -> power flow, continuation, measurements and state estimation -> the generator's
 *   reactive limits are not given -> the tables say that a change drops the measurements
 *   -> change the load -> each result names the change -> Undo -> none is old any more ->
 *   change it again -> Run all again -> every result is of the case as it is
 */
import { test, expect as expectNow } from './fixtures';
import type { Page } from './fixtures';
import { openAnalysis, showResults } from './workbench';

/** An answer of the server, a routine included, is waited for. */
const expect = expectNow.configure({ timeout: 60_000 });

type Params = Record<string, string | number>;

/** Fill the form of the Add element panel and add the element. */
async function addElement(page: Page, kind: string, model: string, params: Params) {
  await page.getByTestId('add-element-kind').selectOption(kind);
  const form = page.getByTestId(`element-form-${model}`);
  await expect(form).toBeVisible();
  // The ID and what is seldom set stand under More.
  const more = form.getByTestId('form-advanced-disclosure');
  if ((await more.getAttribute('open')) === null) await more.locator('summary').click();
  for (const [name, value] of Object.entries(params)) {
    const field = form.getByTestId(`field-${name}`);
    const choice = field.locator('select');
    if (await choice.count()) await choice.first().selectOption(String(value));
    else await field.locator('input').first().fill(String(value));
  }
  await form.getByTestId('element-form-submit').click();
  await expect(page.getByTestId('add-element-success')).toContainText(String(params.idx), {
    timeout: 60_000,
  });
}

/** Press a Run button and wait for the routine to end: the session takes one request at a time. */
async function run(page: Page, button: string, path: string) {
  const answer = page.waitForResponse(
    (r) => r.request().method() === 'POST' && new URL(r.url()).pathname.endsWith(path),
  );
  await page.getByTestId(button).click();
  expect((await answer).ok()).toBe(true);
}

async function setLoad(page: Page, text: string) {
  await page.getByTestId('bottom-drawer-tab-loads').click();
  const cell = page.getByTestId('loads-grid-cell-load-D-p_mw');
  await cell.dblclick();
  await page.getByTestId('loads-grid-editor').fill(text);
  await page.getByTestId('loads-grid-editor').press('Enter');
  await expect(cell).toHaveText(text);
  await expect(cell).not.toHaveAttribute('data-pending', 'true');
}

test('a case built by hand reads as it was given, and its results follow every change', async ({
  page,
}) => {
  test.setTimeout(420_000);
  page.setDefaultTimeout(60_000);
  await page.addInitScript(() =>
    window.localStorage.setItem('tensa:first-run-coach-v1', 'dismissed'),
  );
  await page.goto('/');
  await page.getByTestId('new-system-button').click();
  await expect(page.getByLabel('60 Hz')).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('case-nav-base')).toHaveText('60 Hz, system base 100 MVA');

  // ---- Built ------------------------------------------------------------------
  await page.getByTestId('add-element-button').click();
  await addElement(page, 'Bus', 'Bus', { idx: 1, name: 'North', vn_kv: 110 });
  await addElement(page, 'Bus', 'Bus', { idx: 2, name: 'South', vn_kv: 110 });
  await addElement(page, 'Slack', 'Slack', {
    idx: 'G',
    name: 'G',
    bus: 1,
    mbase_mva: 50,
    v_set_pu: 1,
  });
  await addElement(page, 'PQ', 'PQ', { idx: 'D', name: 'D', bus: 2, p_mw: 20, q_mvar: 5 });
  const zip = { kpp: 0, kpi: 0, kpz: 100, kqp: 0, kqi: 0, kqz: 100 };
  await page.getByTestId('add-element-all-kinds').click();
  await page.getByTestId('add-element-kind-search').fill('ZIP');
  await addElement(page, 'ZIP', 'ZIP', { idx: 'Z', name: 'Z', pq: 'D', ...zip });
  await page.getByTestId('add-element-kind-search').fill('');
  await page.getByTestId('add-element-all-kinds').click();
  await page.getByTestId('add-element-kind').selectOption('Transformer2W');
  await expect(page.getByTestId('element-form-title')).toHaveText('Transformer');
  await expect(page.getByTestId('field-tap').locator('input')).toHaveValue('1');
  await addElement(page, 'Transformer2W', 'Line', {
    idx: 'T',
    name: 'T',
    from_bus: 1,
    to_bus: 2,
    rate_mva: 100,
    given_as: 'pu',
    r_pu: 0.005,
    x_pu: 0.1,
  });
  await page.getByTestId('add-element-close').click();

  // ---- The transformer is one, though its two buses have one voltage ------------
  await page.getByRole('tab', { name: 'Properties' }).click();
  await expect(page.getByTestId('right-inspector-header-kind')).toHaveText(/transformer/i);
  await expect(page.getByTestId('properties-accordion')).not.toContainText('No parameters');
  await expect(page.getByTestId(/^transformer-edge-icon-/)).toHaveCount(1);
  await page.keyboard.press('Control+z');
  await expect(page.getByTestId(/^transformer-edge-icon-/)).toHaveCount(0);
  await page.keyboard.press('Control+y');
  await expect(page.getByTestId(/^transformer-edge-icon-/)).toHaveCount(1);
  await expect(page.getByTestId('right-inspector-header-kind')).toHaveText(/transformer/i);
  await expect(page.getByTestId('properties-accordion')).not.toContainText('No parameters');

  // ---- What the case does not give ----------------------------------------------
  await page.getByTestId('bottom-drawer-tab-buses').click();
  for (const limit of ['v_min_pu', 'v_max_pu']) {
    await expect(page.getByTestId(`buses-grid-cell-1-${limit}`)).toHaveText('not given');
  }
  await page.getByTestId('bottom-drawer-tab-loads').click();
  await expect(page.getByTestId(/^loads-grid-row-/)).toHaveCount(1);
  const load = page.getByTestId('loads-grid-row-load-D');
  await expect(load).toContainText('constant impedance');
  await load.click();
  await page.getByRole('tab', { name: 'Properties' }).click();
  await page.getByTestId('load-dependence-row-ZIP-Z').click();
  await expect(page.getByTestId('properties-accordion')).toContainText('kpz');

  // ---- Four results of one case ---------------------------------------------------
  await openAnalysis(page, 'pflow');
  await run(page, 'run-pflow-button', '/pflow');
  await showResults(page, 'pf');
  await page.getByTestId('bottom-drawer-tab-generators').click();
  const limit = page.getByTestId(/^generators-grid-cell-.*-G-q_max$/);
  await expect(limit).toHaveText('not given');
  await expect(limit).toHaveAttribute('title', 'The case sets no limit here.');
  await openAnalysis(page, 'cpf');
  await run(page, 'analyze-run-cpf', '/cpf');
  await showResults(page, 'cpf');
  await openAnalysis(page, 'se');
  await run(page, 'analyze-se-generate-measurements', '/se/measurements/generate');
  await expect(page.getByTestId('se-measurements-note')).toContainText(
    'A change of the case drops',
  );
  await run(page, 'analyze-se-run', '/se');
  await showResults(page, 'se');
  await page.getByTestId('bottom-drawer-tab-loads').click();
  await expect(page.getByTestId('loads-grid-hint')).toContainText('drops the');

  // ---- A change, and Undo ----------------------------------------------------------
  const notes = page.getByTestId(/^stale-results-(pflow|cpf|se)$/);
  await setLoad(page, '25');
  await expect(notes.first()).toContainText(
    'Results of the case before you changed active power of D',
  );
  await expect(page.getByTestId('se-measurements-note')).toContainText('were dropped with it');
  await page.getByTestId('bottom-drawer-tab-loads').click();
  await page.keyboard.press('Control+z');
  await expect(page.getByTestId('loads-grid-cell-load-D-p_mw')).toHaveText('20');
  await expect(notes).toHaveCount(0);

  // ---- A change, and every result again ----------------------------------------------
  await setLoad(page, '30');
  await expect(notes.first()).toBeVisible();
  const ran: string[] = [];
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname;
    const run = /\/(pflow|cpf|se)$/.exec(path)?.[1];
    if (request.method() === 'POST' && run !== undefined) ran.push(run);
  });
  await page.getByTestId('run-all-again').click();
  await expect(notes).toHaveCount(0, { timeout: 120_000 });
  for (const tab of ['pf', 'cpf', 'se'] as const) {
    await showResults(page, tab);
    await expect(notes).toHaveCount(0);
  }
  expect(ran).toEqual(['pflow', 'cpf', 'se']);
});
