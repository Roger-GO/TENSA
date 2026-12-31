/**
 * A case is changed at any time, and no run locks it.
 *
 *   open a case -> run the power flow -> change a load in its table -> the result
 *   says it is of the case before the change, with Run power flow beside it -> run it ->
 *   the load draws what was typed -> run a fault in time -> it starts at 0 s ->
 *   change the load again, schedule a second fault, run -> the session holds the
 *   two faults once each and both changes -> delete a line -> Undo -> run the
 *   eigenvalue analysis -> run the power flow -> Clear run from view -> Go back to
 *   the file, which asks first -> the load reads what the file has
 *
 * It drives the real UI against a real `tensa serve` (see `playwright.config.ts`),
 * on a case with no fault of its own to clear, one with a line trip in its file and
 * one built from a book. What the session holds is read from the server and not from
 * the page, since a run that lost an edit looks the same on screen as one that kept it.
 */
import { test, expect, type Page } from './fixtures';
import { openCase } from './sldDrawing';
import { openAnalysis, showResults } from './workbench';

const FIRST_RUN_COACH_KEY = 'tensa:first-run-coach-v1';

interface Study {
  file: string;
  load: string;
  /** The buses of the first fault and of the second. */
  faults: [string, string];
  line: string;
}

const STUDIES: Study[] = [
  { file: 'kundur_full.xlsx', load: 'PQ_0', faults: ['7', '8'], line: 'Line_3' },
  { file: 'ieee14_full.xlsx', load: 'PQ_1', faults: ['4', '5'], line: 'Line_3' },
  { file: 'wscc9.xlsx', load: '', faults: ['5', '7'], line: '' },
];

test.beforeEach(async ({ page }) => {
  await page.addInitScript((key) => {
    try {
      window.localStorage.setItem(key, 'dismissed');
    } catch {
      // Storage unavailable: the coach shows, which does not block the test.
    }
  }, FIRST_RUN_COACH_KEY);
});

/** Type a value into a cell of the loads table. */
async function setLoad(page: Page, cellId: string, text: string): Promise<void> {
  await page.getByTestId('bottom-drawer-tab-loads').click();
  const cell = page.getByTestId(cellId);
  await cell.dblclick();
  const editor = page.getByTestId('loads-grid-editor');
  await editor.fill(text);
  await editor.press('Enter');
  await expect(cell).toHaveText(text);
  await expect(cell).not.toHaveAttribute('data-pending', 'true');
}

async function scheduleFault(page: Page, bus: string, on: string, off: string): Promise<void> {
  await openAnalysis(page, 'tds');
  await page.getByTestId('scheduled-disturbances-add').click();
  await page.getByTestId('bus-idx-select').selectOption(bus);
  await page.getByTestId('field-fault-on').fill(on);
  await page.getByTestId('field-fault-clear').fill(off);
  await page.getByTestId('add-event-save').click();
  await expect(page.getByTestId('add-event-save')).toBeHidden();
}

/** Run to 2 s, and hold the run to having begun at 0 s: a run that carried on would end at 4 s. */
async function runTds(page: Page): Promise<void> {
  await page.getByLabel('End time (tf, s)').fill('2');
  const done = page.getByTestId('tds-run-status-badge').filter({ hasText: 'Done at t=2.00' });
  // The stream of this run, since the badge of the run before may read the same.
  const stream = page.waitForEvent('websocket', {
    predicate: (socket) => /\/ws\/[^/]+$/.test(new URL(socket.url()).pathname),
    timeout: 60_000,
  });
  await page.getByTestId('run-tds-button').click();
  const socket = await stream;
  if (!socket.isClosed()) await socket.waitForEvent('close', { timeout: 120_000 });
  await expect(done).toBeVisible();
  await expect(page.getByTestId('run-tds-button')).toHaveText('Run time domain');
}

for (const study of STUDIES) {
  test(`${study.file}: changed after every run, and the next run has every change`, async ({
    page,
  }) => {
    test.setTimeout(300_000);
    const refused: string[] = [];
    let session = '';
    page.on('response', (response) => {
      const path = new URL(response.url()).pathname;
      session = /^\/api\/sessions\/([^/]+)\//.exec(path)?.[1] ?? session;
      const method = response.request().method();
      if (method !== 'GET' && !response.ok())
        refused.push(`${method} ${path} ${response.status()}`);
    });
    const held = async (path: string): Promise<unknown> => {
      const answer = await page.request.get(`/api/sessions/${session}${path}`);
      expect(answer.ok(), path).toBe(true);
      return (await answer.json()) as unknown;
    };
    /** The active power of the load as the server holds it, in MW as the table shows it. */
    const power = async (): Promise<number> => {
      const topology = (await held('/topology')) as {
        base_mva: number;
        loads: { idx: string | number; params: { p0: number } }[];
      };
      return (
        topology.loads.find((one) => String(one.idx) === loadIdx)!.params.p0 * topology.base_mva
      );
    };

    await page.goto('/');
    await openCase(page, study.file);
    await page.getByTestId('bottom-drawer-tab-loads').click();
    const cells = page.getByTestId(/^loads-grid-cell-load-.*-p_mw$/);
    await expect(cells.first()).toBeVisible();
    const cellId =
      study.load === ''
        ? (await cells.first().getAttribute('data-testid'))!
        : `loads-grid-cell-load-${study.load}-p_mw`;
    const loadIdx = cellId.replace('loads-grid-cell-load-', '').replace(/-p_mw$/, '');
    const fromFile = await power();
    const [first, second] = [fromFile * 1.02, fromFile * 1.03].map((v) => Number(v.toFixed(3)));

    // ---- Power flow, a change, and the power flow of the changed case ----------
    await openAnalysis(page, 'pflow');
    await page.getByTestId('run-pflow-button').click();
    await showResults(page, 'pf');
    await expect(page.getByTestId('stale-results-pflow')).toHaveCount(0);
    await expect(page.getByTestId('run-pflow-button')).toHaveText('Run power flow', {
      timeout: 60_000,
    });
    await setLoad(page, cellId, String(first));
    const stale = page.getByTestId('stale-results-pflow');
    await expect(stale).toContainText('Results of the case before you changed active power of');
    await page.getByTestId('stale-results-run-pflow').click();
    await expect(stale).toBeHidden({ timeout: 60_000 });
    expect(await power()).toBeCloseTo(first!, 9);

    // ---- A fault in time, a change and a second fault, and the run again -------
    await scheduleFault(page, study.faults[0], '0.5', '0.55');
    await runTds(page);
    await setLoad(page, cellId, String(second));
    await expect(page.getByTestId('stale-results-tds')).toContainText(
      'Results of the case before you changed active power of',
    );
    await scheduleFault(page, study.faults[1], '1', '1.05');
    await runTds(page);
    await expect(page.getByTestId('stale-results-tds')).toHaveCount(0);
    await expect
      .poll(async () => {
        const list = (await held('/disturbances')) as { disturbances: { bus: string }[] };
        return list.disturbances.map((d) => d.bus);
      })
      .toEqual(study.faults.map((bus) => `bus:${bus}`));
    expect(await power()).toBeCloseTo(second!, 9);

    // ---- A line deleted and brought back ---------------------------------------
    await page.getByTestId('bottom-drawer-tab-lines').click();
    const row =
      study.line === ''
        ? page.getByTestId(/^lines-grid-row-line-/).first()
        : page.getByTestId(`lines-grid-row-line-${study.line}`);
    const rowId = (await row.getAttribute('data-testid'))!;
    await row.click();
    await page.getByRole('tab', { name: 'Properties' }).click();
    await page.getByTestId('delete-element-button').click();
    await page.getByTestId('delete-confirm').click();
    await expect(page.getByTestId(rowId)).toHaveCount(0, { timeout: 60_000 });
    await page.keyboard.press('Control+z');
    await expect(page.getByTestId(rowId)).toBeVisible({ timeout: 60_000 });

    // ---- Eigenvalues, and a power flow after them ------------------------------
    await openAnalysis(page, 'eig');
    await page.getByTestId('analyze-run-eig').click();
    await expect(page.getByTestId('eig-scatter')).toBeVisible({ timeout: 90_000 });
    await openAnalysis(page, 'pflow');
    const solved = page.waitForResponse((r) => new URL(r.url()).pathname.endsWith('/pflow'));
    await page.getByTestId('run-pflow-button').click();
    expect(((await (await solved).json()) as { converged: boolean }).converged).toBe(true);
    expect(await power()).toBeCloseTo(second!, 9);

    // ---- The run off the diagram, and the case back to its file ------------------
    await page.getByTestId('topbar-menu-run-trigger').click();
    await page.getByTestId('topbar-menu-run-clear').click();
    await expect(page.getByTestId('tds-run-status-badge')).toHaveCount(0);
    await page.getByTestId('topbar-menu-edit-trigger').click();
    await page.getByTestId('topbar-menu-edit-reload').click();
    const ask = page.getByRole('dialog', { name: 'Go back to the file?' });
    await ask.getByRole('button', { name: 'Discard changes' }).click();
    await expect(ask).toBeHidden({ timeout: 60_000 });
    await expect.poll(power).toBeCloseTo(fromFile, 9);
    expect(refused).toEqual([]);
  });
}
