/**
 * Example cases e2e: the dialog that lists the catalog, adds a case to the workspace and opens it.
 *
 *   Project tab -> Example cases: the cases, their sources and licences, Cite copies the references
 *   Open on a card -> the dialog closes and the case is on the diagram
 *   the command palette finds it; Escape closes it and the keyboard focus goes back
 *   a gallery case (WECC 179-bus, not seeded): Add copies it into the workspace, the card turns to Added, and
 *   Open puts its 179 buses on the diagram
 *   a small gallery case (PJM 5-bus): Add and Open put its 5 buses on the diagram, its four TG2 governors are
 *   in the Governors table, and the line trip the file holds is in the list of disturbances
 *   the wind turbine gallery case (IEEE 14-bus with a type-3 wind turbine): Add and Open put its 14 buses on
 *   the diagram, and the chain of the unit at bus 8 holds the converter, its two controls and the four models of
 *   the turbine, none of them an orphan badge
 *   the steady-state gallery cases (IEEE RTS-24, IEEE 30, 57, RTS-GMLC, PEGASE 89, IEEE 118, ACTIVSg200, IEEE 300,
 *   PEGASE 1354 and ACTIVSg2000): the
 *   dialog lists them in a group of their own, smallest first, Add and Open put the 118 buses of IEEE 118 on the
 *   diagram as a static case, and a power flow leaves the six generators past a reactive limit that its catalog
 *   entry names
 *   a steady-state case bundled with TENSA (IEEE 30-bus, from the PGLib-OPF library): its card credits the library
 *   and links the licence, Add copies it from the package, Open puts its 30 buses on the diagram, and a power
 *   flow leaves the five violations its entry names
 *   the RTS-GMLC case, a PSS/E file bundled under the NREL data use agreement: its card links the agreement and
 *   says what it asks, the server lists the whole notice with the case, Add copies the .RAW file, Open puts its 73
 *   buses on the diagram as a static case, and a power flow leaves the 20 violations its entry names
 *   the Exciters and Governors tables hold every exciter and governor the catalog counts for the case: the
 *   IEEE 39 governors (TGOV1N), the exciters of Kundur (EXDC2) and the 29 exciters and 29 governors of WECC
 *   a case the list calls missing, which the server has: Add says it is there, and the card turns to Added
 *   a bundled case whose file in the workspace is another one: the card says so, and Replace puts the shipped one there
 *
 * It drives the real UI against a real `tensa serve` (nothing but the one list in the last test is
 * answered by the test), on a workspace the server seeded with the five first-run cases, all of
 * which have machines. The catalog is the server's own, so what is held of the cases is what
 * the dialog shows of any case: the size, the analyses, the links that open in a new tab, the
 * references and the buttons.
 */
import { test, expect, type Page } from './fixtures';
import { openCopy } from './sldDrawing';
import { openAnalysis } from './workbench';

/** Key under which the UI remembers that the first-run coach was dismissed. */
const FIRST_RUN_COACH_KEY = 'tensa:first-run-coach-v1';

/** Open the app and wait until it has a session, which opening a case needs. */
async function openApp(page: Page) {
  const sessionCreated = page.waitForResponse(
    (response) =>
      response.request().method() === 'POST' &&
      new URL(response.url()).pathname === '/api/sessions',
  );
  await page.goto('/');
  await sessionCreated;
  await expect(page.getByTestId('saved-cases-list')).toBeVisible();
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript((key) => {
    try {
      window.localStorage.setItem(key, 'dismissed');
    } catch {
      // Storage unavailable: the coach shows, which does not block the test.
    }
  }, FIRST_RUN_COACH_KEY);
});

test('the Project tab opens the example cases, with their sources, licences and references', async ({
  page,
  context,
}) => {
  const uncaughtErrors: string[] = [];
  page.on('pageerror', (error) => uncaughtErrors.push(error.message));
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await openApp(page);

  await page.getByRole('button', { name: 'Example cases…' }).click();
  const dialog = page.getByRole('dialog', { name: 'Example cases' });
  await expect(dialog).toBeVisible();
  // The cursor is in the filter, ready to type.
  await expect(page.getByRole('searchbox', { name: 'Filter the example cases' })).toBeFocused();

  // The five cases of a first run are in the workspace, so each says so. All of them have
  // machines, so they are in the group of dynamic cases with the gallery's other cases that do;
  // the gallery's steady-state cases have none, and are the group of their own, smallest first.
  await expect(dialog.getByTestId('example-group-dynamic')).toBeVisible();
  const steady = dialog.getByTestId('example-group-steady-state');
  await expect(steady).toBeVisible();
  await expect(steady.getByTestId(/^example-card-/)).toHaveCount(10);
  for (const id of [
    'rts24',
    'ieee30',
    'ieee57',
    'rts_gmlc',
    'pegase89',
    'ieee118',
    'activsg200',
    'ieee300',
    'pegase1354',
    'activsg2000',
  ]) {
    await expect(steady.getByTestId(`example-card-${id}`)).toBeVisible();
  }
  // The entries that are only links are a group of their own after the cases, with nothing to
  // add or open, and the count says how many of each there are.
  const links = dialog.getByTestId('example-group-links');
  await expect(links).toBeVisible();
  await expect(links.getByTestId(/^example-card-/)).toHaveCount(11);
  for (const id of [
    'activsg200_dyn',
    'activsg2000_dyn',
    'wecc240',
    'pes_benchmarks',
    'nordic',
    'uw_dynamic',
    'matpower_library',
    'pglib_opf_library',
    'uw_archive',
    'tamu_repository',
    'edinburgh_gb',
  ]) {
    await expect(links.getByTestId(`example-card-${id}`)).toBeVisible();
    await expect(dialog.getByTestId(`example-add-${id}`)).toHaveCount(0);
  }
  await expect(dialog.getByTestId('example-link-wecc240-0')).toHaveAttribute('href', /nlr\.gov/);
  await expect(dialog.getByTestId('example-cases-count')).toHaveText('21 cases, 11 links');
  for (const id of ['ieee14', 'kundur', 'wscc9', 'ieee39', 'npcc']) {
    await expect(dialog.getByTestId(`example-card-${id}`)).toBeVisible();
    await expect(dialog.getByTestId(`example-added-${id}`)).toHaveText('Added');
  }
  // The gallery case is listed with its size, and is not one of them. Nor are the three small ones.
  await expect(dialog.getByTestId('example-card-wecc')).toBeVisible();
  await expect(dialog.getByTestId('example-size-wecc')).toHaveText('179 buses, 29 generators');
  await expect(dialog.getByTestId('example-size-kundur_pss')).toHaveText('10 buses, 4 generators');
  await expect(dialog.getByTestId('example-size-ieee14_fault')).toHaveText(
    '14 buses, 5 generators',
  );
  await expect(dialog.getByTestId('example-size-pjm5bus')).toHaveText('5 buses, 4 generators');
  await expect(dialog.getByTestId('example-size-ieee14_solar')).toHaveText(
    '14 buses, 5 generators',
  );
  await expect(dialog.getByTestId('example-size-ieee14_wt3')).toHaveText('14 buses, 5 generators');
  await expect(dialog.getByTestId('example-size-ieee118')).toHaveText('118 buses, 54 generators');
  await expect(dialog.getByTestId('example-size-ieee30')).toHaveText('30 buses, 6 generators');
  await expect(dialog.getByTestId('example-size-ieee57')).toHaveText('57 buses, 7 generators');
  await expect(dialog.getByTestId('example-size-ieee300')).toHaveText('300 buses, 69 generators');
  await expect(dialog.getByTestId('example-size-rts24')).toHaveText('24 buses, 33 generators');
  await expect(dialog.getByTestId('example-size-rts_gmlc')).toHaveText('73 buses, 160 generators');
  await expect(dialog.getByTestId('example-size-activsg200')).toHaveText(
    '200 buses, 49 generators',
  );
  await expect(dialog.getByTestId('example-size-pegase89')).toHaveText('89 buses, 12 generators');
  await expect(dialog.getByTestId('example-size-pegase1354')).toHaveText(
    '1354 buses, 260 generators',
  );
  await expect(dialog.getByTestId('example-size-activsg2000')).toHaveText(
    '2000 buses, 544 generators',
  );
  // A line under the filter says why they do, though nothing was added in this session.
  await expect(dialog.getByTestId('example-cases-workspace-note')).toContainText(
    'already in your workspace and say Added',
  );
  await expect(dialog.getByTestId('example-size-ieee14')).toHaveText('14 buses, 5 generators');
  await expect(dialog.getByTestId('example-ready-ieee14')).toContainText('Ready for 29 analyses');
  await expect(dialog.getByTestId('example-size-wscc9')).toHaveText('9 buses, 3 generators');
  await expect(dialog.getByTestId('example-size-ieee39')).toHaveText('39 buses, 10 generators');
  await expect(dialog.getByTestId('example-size-npcc')).toHaveText('140 buses, 48 generators');
  await expect(dialog.getByTestId('example-card-wscc9')).toContainText('Dynamic models');
  await expect(dialog.getByTestId('example-card-rts24')).toContainText('Costs');

  // What a link leaves of the window it is followed from: a new tab, with no hold on this one.
  for (const link of [
    dialog.getByTestId('example-source-ieee14'),
    dialog.getByTestId('example-licence-ieee14'),
  ]) {
    await expect(link).toHaveAttribute('target', '_blank');
    await expect(link).toHaveAttribute('rel', 'noopener noreferrer');
    await expect(link).toHaveAttribute('href', /^https:\/\//);
  }

  // Cite shows the references and copies them, as text and as BibTeX.
  await dialog.getByRole('button', { name: /^Cite: IEEE 14-bus, with machines/ }).click();
  await expect(dialog.getByTestId('example-cite-panel-ieee14')).toBeVisible();
  await dialog.getByRole('button', { name: /^Copy as BibTeX: IEEE 14-bus, with machines/ }).click();
  await expect(
    page.locator('[data-sonner-toast]').filter({ hasText: 'Copied the BibTeX' }),
  ).toBeVisible();
  // The panel says it too, in a region a screen reader hears, and keeps saying it.
  await expect(dialog.getByTestId('example-copy-status-ieee14')).toHaveText('Copied as BibTeX.');
  // A clipboard of Windows ends its lines its own way.
  const bibtex = (await page.evaluate(() => navigator.clipboard.readText())).replace(/\r\n/g, '\n');
  expect(bibtex).toContain('@article{cui2021andes');
  expect(bibtex).toContain('10.1109/TPWRS.2020.3017019');
  // Each reference says what it is: the archive the data comes from, the software it runs on.
  expect(bibtex).toMatch(/^% Data source\n@misc\{/);
  expect(bibtex).toContain('% Software\n@article{cui2021andes');
  await expect(dialog.getByTestId('example-cite-role-ieee14-0')).toHaveText('Data source');
  await dialog.getByRole('button', { name: /^Copy as text: IEEE 14-bus, with machines/ }).click();
  await expect
    .poll(() => page.evaluate(() => navigator.clipboard.readText()))
    .toContain('Software: H. Cui, F. Li and K. Tomsovic, "Hybrid Symbolic-Numeric Framework');

  // The filter narrows the list to what is typed.
  await page.getByRole('searchbox', { name: 'Filter the example cases' }).fill('kundur');
  await expect(dialog.getByTestId('example-card-kundur')).toBeVisible();
  await expect(dialog.getByTestId('example-card-kundur_pss')).toBeVisible();
  await expect(dialog.getByTestId('example-card-ieee14')).toBeHidden();
  await expect(dialog.getByTestId('example-cases-count')).toHaveText(/^2 of \d+$/);
  // The card that was hidden has what was opened in it when the filter lets it back.
  await page.getByRole('searchbox', { name: 'Filter the example cases' }).fill('');
  await expect(dialog.getByTestId('example-cite-panel-ieee14')).toBeVisible();
  expect(uncaughtErrors).toEqual([]);
});

test('Open on a card closes the dialog and puts the case on the diagram', async ({ page }) => {
  await openApp(page);
  await page.getByTestId('example-cases-open').click();
  await page.getByRole('button', { name: /^Open: IEEE 14-bus, with machines/ }).click();

  await expect(page.getByTestId('example-cases-dialog')).toHaveCount(0);
  // The 14 buses of the case are drawn, and the Project tab names it as the loaded case.
  await expect(page.getByTestId(/^bus-node-\d+$/)).toHaveCount(14, { timeout: 90_000 });
  await expect(page.getByTestId('case-nav-loaded-name')).toHaveText('ieee14_full.xlsx');
  // ... and says how large it is, as the card did before it was opened.
  await expect(page.getByTestId('case-nav-loaded-size')).toHaveText('14 buses');

  // Asked again, the dialog says which case is the open one.
  await page.getByTestId('example-cases-open').click();
  await expect(page.getByTestId('example-open-now-ieee14')).toHaveText('Open now');
  await expect(page.getByRole('button', { name: /^Open: IEEE 14-bus, with machines/ })).toHaveCount(
    0,
  );
  await expect(
    page.getByRole('button', { name: /^Open: Kundur two-area system, modified/ }),
  ).toBeEnabled();
});

test('a gallery case is added to the workspace from its card, and opened on the diagram', async ({
  page,
}) => {
  await openApp(page);
  await page.getByTestId('example-cases-open').click();
  const dialog = page.getByRole('dialog', { name: 'Example cases' });
  // The WECC case is not seeded, so its card offers Add. (Another run on the same workspace may
  // have added it: the card then says Added at once, and the add is skipped.)
  await expect(dialog.getByTestId('example-card-wecc')).toBeVisible();
  const add = dialog.getByTestId('example-add-wecc');
  if ((await add.count()) > 0) {
    await expect(add).toHaveText('Add to workspace');
    await add.click();
  }
  await expect(dialog.getByTestId('example-added-wecc')).toHaveText('Added');
  // What the server keeps of the case it was asked for: the file, and where it came from.
  const listed = (await (await page.request.get('/api/examples')).json()) as {
    examples: { id: string; in_workspace: boolean; differs: boolean }[];
  };
  expect(listed.examples.find((example) => example.id === 'wecc')).toMatchObject({
    in_workspace: true,
    differs: false,
  });
  await expect(page.getByTestId('saved-cases-row-wecc_full.xlsx')).toBeVisible();

  await dialog.getByTestId('example-open-wecc').click();
  await expect(page.getByTestId('example-cases-dialog')).toHaveCount(0);
  await expect(page.getByTestId(/^bus-node-\d+$/)).toHaveCount(179, { timeout: 90_000 });
  await expect(page.getByTestId('case-nav-loaded-name')).toHaveText('wecc_full.xlsx');
  await expect(page.getByTestId('case-nav-loaded-size')).toHaveText('179 buses');

  // Its tables hold what its entry counts: an exciter on each of the 29 machines (17 EXST1, 8
  // ESDC2A and 4 ESST3A) and an IEEEG1 governor on each.
  await page.getByTestId('bottom-drawer-tab-exciters').click();
  await expect(page.getByTestId('exciters-grid-model-EXST1')).toContainText('17');
  await expect(page.getByTestId('exciters-grid-model-ESDC2A')).toContainText('8');
  await expect(page.getByTestId('exciters-grid-model-ESST3A')).toContainText('4');
  await page.getByTestId('bottom-drawer-tab-governors').click();
  await expect(page.getByTestId('governors-grid-model-IEEEG1')).toContainText('29');
});

test('a small gallery case is added, opened with its governors and the trip its file holds', async ({
  page,
}) => {
  await openApp(page);
  await page.getByTestId('example-cases-open').click();
  const dialog = page.getByRole('dialog', { name: 'Example cases' });
  await expect(dialog.getByTestId('example-card-pjm5bus')).toBeVisible();
  const add = dialog.getByTestId('example-add-pjm5bus');
  if ((await add.count()) > 0) {
    await add.click();
  }
  await expect(dialog.getByTestId('example-added-pjm5bus')).toHaveText('Added');
  await dialog.getByTestId('example-open-pjm5bus').click();
  await expect(page.getByTestId('example-cases-dialog')).toHaveCount(0);
  await expect(page.getByTestId(/^bus-node-\d+$/)).toHaveCount(5, { timeout: 90_000 });
  await expect(page.getByTestId('case-nav-loaded-name')).toHaveText('pjm5bus.xlsx');

  // A TG2 governor on each of its four machines, which the table left out while the topology did
  // not list the model, and a GOV chip on each generator's symbol.
  await page.getByTestId('bottom-drawer-tab-governors').click();
  await expect(page.getByTestId('governors-grid-model-TG2')).toContainText('4');
  await expect(page.getByTestId(/^unit-chip-TG2-\d+$/)).toHaveCount(4);
  // The trip of the second line between buses 1 and 2 at 2 s is the file's, and says so.
  await openAnalysis(page, 'tds');
  const trip = page.getByText('Trip of line Line 1-2 (2) (idx 6)');
  await expect(trip).toBeVisible();
  await expect(page.getByText(/^Set by the case/).first()).toBeVisible();
});

test('the wind turbine gallery case is added and opened, with the four turbine models in the chain of its unit', async ({
  page,
}) => {
  await openApp(page);
  await page.getByTestId('example-cases-open').click();
  const dialog = page.getByRole('dialog', { name: 'Example cases' });
  await expect(dialog.getByTestId('example-card-ieee14_wt3')).toBeVisible();
  const add = dialog.getByTestId('example-add-ieee14_wt3');
  if ((await add.count()) > 0) {
    await add.click();
  }
  await expect(dialog.getByTestId('example-added-ieee14_wt3')).toHaveText('Added');
  await dialog.getByTestId('example-open-ieee14_wt3').click();
  await expect(page.getByTestId('example-cases-dialog')).toHaveCount(0);
  await expect(page.getByTestId(/^bus-node-\d+$/)).toHaveCount(14, { timeout: 90_000 });
  await expect(page.getByTestId('case-nav-loaded-name')).toHaveText('ieee14_wt3.xlsx');

  // The generator at bus 8 is one unit: its converter, the electrical and plant control of the
  // converter, and the drive train, aerodynamics, pitch and torque control of the turbine, each
  // under the one it names. The topology did not list the last four, so the unit showed a
  // converter and nothing of a turbine. A chain that is drawn out is kept with the case, so it
  // is drawn out in a copy of this run's own and the gallery's file keeps its layout.
  await openCopy(page, `wt3-e2e-${Date.now()}`);
  await expect(page.getByTestId(/^bus-node-\d+$/)).toHaveCount(14, { timeout: 90_000 });
  await page.getByRole('button', { name: 'Show the control chain of generator 5' }).click();
  await expect(page.getByTestId('unit-chain-5').getByRole('button')).toHaveText([
    'PV5',
    '└REGCA11REGC',
    '└REECA11REEC',
    '└REPCA11REPC',
    '└WTDTA11WTDT',
    '└WTARA11WTAR',
    '└WTPTA11WTPT',
    '└WTTQA11WTTQ',
  ]);
  // None of them is left in the gutter as a badge of its own.
  await expect(page.locator('[data-orphan="true"]')).toHaveCount(0);
  // The line trip and its reclose are the file's.
  await openAnalysis(page, 'tds');
  const events = page.getByTestId('scheduled-disturbances');
  await expect(events).toContainText('Trip of line Line_1At 1 sSet by the case');
  await expect(events).toContainText('Reconnection of line Line_1At 1.1 sSet by the case');
});

test('the steady-state gallery case is added and opened as a static case, and a power flow leaves six generators past a reactive limit', async ({
  page,
}) => {
  await openApp(page);
  await page.getByTestId('example-cases-open').click();
  const dialog = page.getByRole('dialog', { name: 'Example cases' });
  const steady = dialog.getByTestId('example-group-steady-state');
  // It says it supports a power flow and nothing else.
  await expect(steady.getByTestId('example-card-ieee118')).toContainText('Power flow');
  await expect(steady.getByTestId('example-card-ieee118')).not.toContainText('Time domain');
  const add = dialog.getByTestId('example-add-ieee118');
  if ((await add.count()) > 0) {
    await add.click();
  }
  await expect(dialog.getByTestId('example-added-ieee118')).toHaveText('Added');
  await dialog.getByTestId('example-open-ieee118').click();
  await expect(page.getByTestId('example-cases-dialog')).toHaveCount(0);
  await expect(page.getByTestId('case-nav-loaded-name')).toHaveText('case118.m', {
    timeout: 90_000,
  });
  await expect(page.getByText('118 buses', { exact: true })).toBeVisible();
  await expect(page.getByText('Static-only')).toBeVisible();

  await openAnalysis(page, 'pflow');

  await page.getByTestId('run-pflow-button').click();
  await expect(page.getByTestId('results-drawer-tab-violations')).toContainText('6', {
    timeout: 60_000,
  });
});

test('a steady-state case bundled with TENSA credits its library, is added from the package and opened, and a power flow leaves five violations', async ({
  page,
}) => {
  await openApp(page);
  await page.getByTestId('example-cases-open').click();
  const dialog = page.getByRole('dialog', { name: 'Example cases' });
  const card = dialog.getByTestId('example-card-ieee30');
  await expect(card).toContainText('Power flow');
  await expect(card).not.toContainText('Time domain');
  // The licence is the library's: CC BY 4.0, a link that opens in a new tab and keeps no hold on
  // this one, and the source is pinned to the commit of the release the file was taken from.
  const licence = dialog.getByTestId('example-licence-ieee30');
  await expect(licence).toContainText('CC BY 4.0');
  await expect(licence).toHaveAttribute('href', 'https://creativecommons.org/licenses/by/4.0/');
  await expect(licence).toHaveAttribute('target', '_blank');
  await expect(licence).toHaveAttribute('rel', 'noopener noreferrer');
  await expect(dialog.getByTestId('example-source-ieee30')).toContainText('PGLib-OPF v23.07');
  await expect(dialog.getByTestId('example-source-ieee30')).toHaveAttribute(
    'href',
    /pglib-opf\/blob\/dc6be4b2f85ca0e776952ec22cbd4c22396ea5a3\/pglib_opf_case30_ieee\.m$/,
  );
  // Not seeded: Add copies the file from the package. (A run on the same workspace may have added
  // it already, and the card then says Added at once.)
  const add = dialog.getByTestId('example-add-ieee30');
  if ((await add.count()) > 0) {
    await add.click();
  }
  await expect(dialog.getByTestId('example-added-ieee30')).toHaveText('Added');
  const listed = (await (await page.request.get('/api/examples')).json()) as {
    examples: { id: string; in_workspace: boolean; differs: boolean }[];
  };
  expect(listed.examples.find((example) => example.id === 'ieee30')).toMatchObject({
    in_workspace: true,
    differs: false,
  });
  await dialog.getByTestId('example-open-ieee30').click();
  await expect(page.getByTestId('example-cases-dialog')).toHaveCount(0);
  await expect(page.getByTestId('case-nav-loaded-name')).toHaveText('pglib_opf_case30_ieee.m', {
    timeout: 90_000,
  });
  await expect(page.getByText('30 buses', { exact: true })).toBeVisible();
  await expect(page.getByText('Static-only')).toBeVisible();

  // Line 1-2 over its rating, the slack below its reactive minimum and three generators above
  // their maximum: what the entry's caveats list.
  await openAnalysis(page, 'pflow');
  await page.getByTestId('run-pflow-button').click();
  await expect(page.getByTestId('results-drawer-tab-violations')).toHaveText(/Violations\s*5$/, {
    timeout: 60_000,
  });
});

test('the RTS-GMLC case links its data use agreement, is listed with the whole notice, is added from the package and opened, and a power flow leaves 20 violations', async ({
  page,
}) => {
  await openApp(page);
  await page.getByTestId('example-cases-open').click();
  const dialog = page.getByRole('dialog', { name: 'Example cases' });
  const card = dialog.getByTestId('example-card-rts_gmlc');
  await expect(card).toContainText('Power flow');
  await expect(card).not.toContainText('Time domain');
  // The agreement is the licence: its link opens in a new tab and keeps no hold on this one, the
  // credit it asks for is on the card, and the source is the commit of the release of the file.
  const licence = dialog.getByTestId('example-licence-rts_gmlc');
  await expect(licence).toContainText('NREL Data Use Disclaimer Agreement');
  await expect(licence).toHaveAttribute(
    'href',
    /^https:\/\/github\.com\/GridMod\/RTS-GMLC\/blob\/3ece0d3725c844056132393ee252b3083dd4eab4\/README\.md$/,
  );
  await expect(licence).toHaveAttribute('target', '_blank');
  await expect(licence).toHaveAttribute('rel', 'noopener noreferrer');
  await expect(dialog.getByTestId('example-source-rts_gmlc')).toContainText('RTS-GMLC v0.2.3');
  await expect(dialog.getByTestId('example-source-rts_gmlc')).toHaveAttribute(
    'href',
    /RTS-GMLC\/blob\/3ece0d3725c844056132393ee252b3083dd4eab4\/RTS_Data\/FormattedData\/PSSE\/RTS-GMLC\.RAW$/,
  );
  // The credit the agreement asks for is with the references of the card.
  await dialog.getByTestId('example-cite-rts_gmlc').click();
  const references = dialog.getByTestId('example-cite-panel-rts_gmlc');
  await expect(references).toContainText('Credit DOE/NREL/ALLIANCE');
  await expect(references).toContainText(
    'The IEEE Reliability Test System: A Proposed 2019 Update',
  );
  // The server gives the notice that must go with every copy, whole, and nothing is cut short.
  const listed = (await (await page.request.get('/api/examples')).json()) as {
    examples: {
      id: string;
      in_workspace: boolean;
      differs: boolean;
      licence: { notice?: string | null };
    }[];
  };
  const entry = listed.examples.find((example) => example.id === 'rts_gmlc');
  expect(entry?.licence.notice).toMatch(/^DATA USE DISCLAIMER AGREEMENT\n/);
  expect(entry?.licence.notice).toContain('provided that this entire notice appears in all copies');
  expect(entry?.licence.notice?.endsWith('ARISES OUT OF OR IN**')).toBe(true);
  expect(listed.examples.filter((example) => example.licence.notice)).toHaveLength(1);
  // Not seeded: Add copies the file from the package. (A run on the same workspace may have added
  // it already, and the card then says Added at once.)
  const add = dialog.getByTestId('example-add-rts_gmlc');
  if ((await add.count()) > 0) {
    await add.click();
  }
  await expect(dialog.getByTestId('example-added-rts_gmlc')).toHaveText('Added');
  const after = (await (await page.request.get('/api/examples')).json()) as typeof listed;
  expect(after.examples.find((example) => example.id === 'rts_gmlc')).toMatchObject({
    in_workspace: true,
    differs: false,
  });
  await dialog.getByTestId('example-open-rts_gmlc').click();
  await expect(page.getByTestId('example-cases-dialog')).toHaveCount(0);
  await expect(page.getByTestId('case-nav-loaded-name')).toHaveText('RTS-GMLC.RAW', {
    timeout: 90_000,
  });
  await expect(page.getByText('73 buses', { exact: true })).toBeVisible();
  await expect(page.getByText('Static-only')).toBeVisible();

  // The 20 generators above their reactive maximum, which a power flow that does not enforce
  // limits leaves: what the entry's caveats list.
  await openAnalysis(page, 'pflow');
  await page.getByTestId('run-pflow-button').click();
  await expect(page.getByTestId('results-drawer-tab-violations')).toHaveText(/Violations\s*20$/, {
    timeout: 60_000,
  });
});

test('the Exciters and Governors tables list the exciters and governors the catalog counts, on IEEE 39 and Kundur', async ({
  page,
}) => {
  // IEEE 39 has a TGOV1N governor on each of its ten machines, which the table left out.
  await openApp(page);
  await page.getByTestId('saved-cases-row-ieee39_full.xlsx').click();
  await expect(page.getByTestId(/^bus-node-\d+$/)).toHaveCount(39, { timeout: 90_000 });
  await page.getByTestId('bottom-drawer-tab-governors').click();
  await expect(page.getByTestId('governors-grid-model-TGOV1N')).toContainText('10');
  await page.getByTestId('bottom-drawer-tab-exciters').click();
  await expect(page.getByTestId('exciters-grid-model-IEEEX1')).toContainText('10');

  // Kundur has an EXDC2 exciter on each of its four machines.
  await page.getByTestId('saved-cases-row-kundur_full.xlsx').click();
  await expect(page.getByTestId('case-nav-loaded-name')).toHaveText('kundur_full.xlsx');
  await expect(page.getByTestId(/^bus-node-\d+$/)).toHaveCount(10, { timeout: 90_000 });
  await page.getByTestId('bottom-drawer-tab-exciters').click();
  await expect(page.getByTestId('exciters-grid-model-EXDC2')).toContainText('4');
});

test('the command palette finds the dialog, and Escape closes it and gives the keyboard back', async ({
  page,
}) => {
  await openApp(page);
  await page.keyboard.press('Control+k');
  await page.getByTestId('command-palette-input').fill('example');
  const command = page.getByTestId('command-palette-item-workspace.example-cases');
  await expect(command).toHaveText(/Example cases/);
  await page.keyboard.press('Enter');

  await expect(page.getByRole('dialog', { name: 'Example cases' })).toBeVisible();
  await expect(page.getByTestId('example-card-ieee14')).toBeVisible();
  await expect(page.getByRole('searchbox', { name: 'Filter the example cases' })).toBeFocused();

  await page.keyboard.press('Escape');
  await expect(page.getByTestId('example-cases-dialog')).toHaveCount(0);
  // The dialog hands the keyboard back a tick after it has left the page, and from the palette it
  // goes to the More button of the top bar, which is the control the palette gave it back to
  // before the dialog took it. The test says where, so a keyboard sent to the page fails it.
  await expect(page.getByTestId('topbar-menu-more-trigger')).toBeFocused();

  // The same dialog from the keyboard on the Project tab: the key that opened it opens it
  // again, and the focus comes back to the button.
  const button = page.getByTestId('example-cases-open');
  await button.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByTestId('example-cases-dialog')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('example-cases-dialog')).toHaveCount(0);
  await expect(button).toBeFocused();
});

test('Add on a case the list calls missing says the server has it, and the card turns to Added', async ({
  page,
}) => {
  // The list says WSCC 9 is not in the workspace, as it would for a workspace another tab changed;
  // the server, which holds the file, answers the add with a conflict. After that the list is
  // true again.
  let listIsStale = true;
  await page.route('**/api/examples', async (route) => {
    const response = await route.fetch();
    const body = (await response.json()) as {
      examples: { id: string; in_workspace: boolean }[];
    };
    if (listIsStale) {
      for (const example of body.examples) {
        if (example.id === 'wscc9') example.in_workspace = false;
      }
    }
    await route.fulfill({ response, json: body });
  });
  await page.route('**/api/examples/wscc9/add*', async (route) => {
    listIsStale = false;
    await route.continue();
  });
  await openApp(page);

  await page.getByTestId('example-cases-open').click();
  const add = page.getByRole('button', { name: /^Add to workspace: WSCC 9-bus/ });
  await expect(add).toBeVisible();
  await add.click();

  await expect(page.getByTestId('example-added-wscc9')).toHaveText('Added');
  await expect(page.getByTestId('example-note-wscc9')).toHaveText(
    'wscc9.xlsx is already in the workspace.',
  );
  // Focus goes to the button that replaced the one that was pressed.
  await expect(page.getByRole('button', { name: /^Open: WSCC 9-bus/ })).toBeFocused();
  // A read of the list that is still in flight when the test ends is not left to fail the next.
  await page.unrouteAll({ behavior: 'ignoreErrors' });
});

test('a WSCC 9 file that an earlier TENSA left in the workspace says it is a different file, and Replace puts this one there', async ({
  page,
}) => {
  const uncaughtErrors: string[] = [];
  page.on('pageerror', (error) => uncaughtErrors.push(error.message));
  await openApp(page);

  // What a workspace made by 0.5.0 holds under the name: another file. (Its bytes are not a
  // case, which nothing here opens.) The server compares them with the file it ships.
  const stale = await page.request.post('/api/workspace/files?name=wscc9.xlsx&overwrite=true', {
    data: Buffer.from('a network with no machines, as an earlier TENSA seeded it'),
    headers: { 'Content-Type': 'application/octet-stream' },
  });
  expect(stale.ok()).toBe(true);

  try {
    await page.getByTestId('example-cases-open').click();
    const dialog = page.getByRole('dialog', { name: 'Example cases' });
    await expect(dialog.getByTestId('example-differs-wscc9')).toHaveText('Different file');
    await expect(dialog.getByTestId('example-added-wscc9')).toHaveCount(0);
    await expect(dialog.getByTestId('example-differs-note-wscc9')).toContainText(
      'The wscc9.xlsx in your workspace is not the file this version of TENSA ships',
    );
    // The two cases that hold the files that were shipped say Added, as before.
    await expect(dialog.getByTestId('example-added-ieee14')).toHaveText('Added');
    await expect(dialog.getByTestId('example-cases-workspace-note')).toContainText(
      'One case holds a file that is not the one this version of TENSA ships',
    );

    // Replace asks first, and Keep my file leaves the file as it is.
    await dialog.getByRole('button', { name: /^Replace with this version: WSCC 9-bus/ }).click();
    await expect(dialog.getByTestId('example-replace-confirm-wscc9')).toContainText(
      'Your file is overwritten and cannot be brought back.',
    );
    await expect(dialog.getByRole('button', { name: 'Keep my file' })).toBeFocused();
    await dialog.getByRole('button', { name: 'Keep my file' }).click();
    await expect(dialog.getByTestId('example-replace-confirm-wscc9')).toHaveCount(0);
    await expect(dialog.getByTestId('example-differs-wscc9')).toBeVisible();

    // Confirmed, the shipped file goes over it: the card says Added, and so does the next read.
    await dialog.getByRole('button', { name: /^Replace with this version: WSCC 9-bus/ }).click();
    await dialog.getByTestId('example-replace-confirm-yes-wscc9').click();
    await expect(dialog.getByTestId('example-added-wscc9')).toHaveText('Added');
    await expect(dialog.getByTestId('example-differs-wscc9')).toHaveCount(0);
    await expect(dialog.getByTestId('example-note-wscc9')).toContainText('Replaced wscc9.xlsx.');
    await expect(dialog.getByRole('button', { name: /^Open: WSCC 9-bus/ })).toBeFocused();

    const listed = (await (await page.request.get('/api/examples')).json()) as {
      examples: { id: string; in_workspace: boolean; differs: boolean }[];
    };
    const wscc9 = listed.examples.find((example) => example.id === 'wscc9');
    expect(wscc9).toMatchObject({ in_workspace: true, differs: false });

    // Open loads it, and the nine buses of the case are drawn.
    await dialog.getByRole('button', { name: /^Open: WSCC 9-bus/ }).click();
    await expect(page.getByTestId(/^bus-node-\d+$/)).toHaveCount(9, { timeout: 90_000 });
  } finally {
    // Whatever happened above, the workspace the other specs share holds the shipped file.
    await page.request.post('/api/examples/wscc9/add?overwrite=true');
  }
  expect(uncaughtErrors).toEqual([]);
});
