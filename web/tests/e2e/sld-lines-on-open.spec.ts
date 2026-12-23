/**
 * A diagram never opens without its lines.
 *
 *   put a layout that only places the buses beside a case -> open the case
 *   again and again, in every way a page opens one -> each time every branch
 *   and the connector of every device is drawn
 *
 * React Flow reads the size and the handles of a node when the browser reports
 * that node to its ResizeObserver, and draws an edge only between nodes whose
 * handles it holds. When the report came between a render of the diagram and
 * the moment its nodes were handed over, the handles were lost and the diagram
 * stood there without one line. Which comes first is a race that only a real
 * browser runs: eleven openings of this case and this layout in twenty-five
 * lost it, which is why the case is opened more than once here.
 * `tests/unit/components/sld/SldCanvasMeasured.test.tsx` holds the order that
 * lost the lines, without the chance.
 */
import { test, expect, type Page, reloadWithCase } from './fixtures';
import { DEVICES, drawing, openCase, openCopy } from './sldDrawing';

const CASE_FILE = 'kundur_full.xlsx';
const OTHER_CASE = 'wscc9.xlsx';

/** How many times each way of opening the case is tried. */
const ROUNDS = 3;

/**
 * Where the buses of Kundur's two-area system stand, by idx, and nothing else:
 * the diagram places the devices and routes the lines itself as it opens,
 * which is what makes it hand its nodes over again right after the first time.
 */
const BUSES = {
  7: { x: 224, y: 0 },
  8: { x: 432, y: 0 },
  6: { x: 128, y: 176 },
  9: { x: 528, y: 176 },
  5: { x: 32, y: 304 },
  2: { x: 240, y: 304 },
  3: { x: 416, y: 304 },
  10: { x: 576, y: 304 },
  1: { x: -64, y: 432 },
  4: { x: 608, y: 432 },
};

/** Key under which the UI remembers that the first-run coach was dismissed. */
const FIRST_RUN_COACH_KEY = 'tensa:first-run-coach-v1';

test.use({ viewport: { width: 1460, height: 960 } });

test.beforeEach(async ({ page }) => {
  await page.addInitScript((key) => {
    try {
      window.localStorage.setItem(key, 'dismissed');
    } catch {
      // Storage unavailable: the coach shows, which does not block the test.
    }
  }, FIRST_RUN_COACH_KEY);
});

/** The lines of the diagram by id: its branches, and the connector of each of its devices. */
async function linesOf(page: Page): Promise<{ drawn: string[]; connectors: string[] }> {
  const { nodes, edges } = await drawing(page);
  return {
    drawn: Object.keys(edges).sort(),
    connectors: Object.entries(nodes)
      .filter(([, node]) => DEVICES.has(node.type))
      .map(([id]) => `stub-${id}`)
      .sort(),
  };
}

/** Wait for the ten buses, then hold the diagram to `lines`; `way` says how it was opened. */
async function expectLines(page: Page, lines: string[], way: string): Promise<void> {
  await expect(page.getByTestId(/^bus-node-\d+$/)).toHaveCount(10, { timeout: 90_000 });
  await expect
    .poll(async () => (await linesOf(page)).drawn, { message: way, timeout: 10_000 })
    .toEqual(lines);
}

test('a case with a saved layout opens with all its lines, however often and however it is opened', async ({
  page,
}) => {
  test.setTimeout(300_000);
  // A name of this run's own: the server's workspace outlives the test.
  const stem = `lines-on-open-e2e-${Date.now()}`;
  const copy = `${stem}.xlsx`;

  await page.goto('/');
  await openCase(page, CASE_FILE);
  const loaded = page.waitForResponse(
    (response) =>
      response.request().method() === 'POST' && new URL(response.url()).pathname.endsWith('/case'),
  );
  await openCopy(page, stem);
  // What there is to draw is read from the system and not from a drawing.
  const topology = (await (await loaded).json()) as {
    lines: { idx: string | number }[];
    transformers: { idx: string | number }[];
  };
  const branches = [
    ...topology.lines.map(({ idx }) => `line-${idx}`),
    ...topology.transformers.map(({ idx }) => `transformer-${idx}`),
  ];
  expect(branches.length).toBeGreaterThan(10);
  await expect(page.getByTestId(/^bus-node-\d+$/)).toHaveCount(10, { timeout: 90_000 });
  const { connectors } = await linesOf(page);
  expect(connectors.length).toBeGreaterThan(5);
  const lines = [...branches, ...connectors].sort();

  const health = (await (await page.request.get('/api/health')).json()) as {
    andes_version: string;
  };
  const placed = await page.request.put('/api/workspace/layout', {
    params: { case_path: copy },
    data: {
      schema_version: '2',
      andes_version: health.andes_version,
      coordinates: BUSES,
      last_modified: new Date().toISOString(),
    },
  });
  expect(placed.status()).toBe(204);

  for (let round = 1; round <= ROUNDS; round += 1) {
    await reloadWithCase(page);
    await expectLines(page, lines, `reload of the page, round ${round}`);

    await openCase(page, OTHER_CASE);
    await expect(page.getByTestId(/^bus-node-\d+$/)).toHaveCount(9, { timeout: 90_000 });
    await openCase(page, copy);
    await expectLines(page, lines, `opened after another case, round ${round}`);
  }
});
