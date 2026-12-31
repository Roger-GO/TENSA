/**
 * Guards the code splitting of the production bundle.
 *
 * The entry chunk is whatever `src/main.tsx` reaches through static imports;
 * a module reached only through `import()` becomes a chunk of its own, fetched
 * when it is first used. One stray static import of a lazily loaded module
 * (or of a heavy package such as `apache-arrow` from code that loads eagerly)
 * pulls the whole thing back into the first load and nothing fails, so this
 * test walks the import graph the way the bundler does and pins the split.
 *
 * What is lazy, and why it is safe to load late, is documented where each
 * `lazyNamed(...)` call sits (and in `RunStream.ts` for the Arrow decoder).
 */
import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';

// Vitest runs from ``web/``, where ``src/`` is.
const SRC = path.resolve(process.cwd(), 'src');
const ENTRY = path.join(SRC, 'main.tsx');

/** `import x from 'm'`, `import 'm'`, `export * from 'm'`; not `import type`. */
const STATIC_IMPORT =
  /(?:^|\n)[ \t]*(?:import|export)[ \t]+(?!type\b)(?:[^'";]*?\s+from\s+)?['"]([^'"]+)['"]/g;
const DYNAMIC_IMPORT = /\bimport\(\s*['"]([^'"]+)['"]\s*\)/g;

const EXTENSIONS = ['', '.ts', '.tsx', '/index.ts', '/index.tsx'];

function resolveSource(from: string, specifier: string): string | null {
  let base: string;
  if (specifier.startsWith('@/')) base = path.join(SRC, specifier.slice(2));
  else if (specifier.startsWith('.')) base = path.resolve(path.dirname(from), specifier);
  else return null;
  for (const ext of EXTENSIONS) {
    const candidate = base + ext;
    if (existsSync(candidate) && /\.(ts|tsx)$/.test(candidate)) return candidate;
  }
  return null;
}

function packageName(specifier: string): string {
  const parts = specifier.split('/');
  return specifier.startsWith('@') ? parts.slice(0, 2).join('/') : (parts[0] ?? specifier);
}

interface Reach {
  files: Set<string>;
  packages: Set<string>;
}

/** Every source file and npm package reachable from the entry (or from `start`). */
function reachableFromEntry(includeDynamic: boolean, start: string = ENTRY): Reach {
  const files = new Set<string>();
  const packages = new Set<string>();
  const queue = [start];
  while (queue.length > 0) {
    const file = queue.pop()!;
    if (files.has(file)) continue;
    files.add(file);
    const text = readFileSync(file, 'utf8');
    const specifiers = [...text.matchAll(STATIC_IMPORT)].map((m) => m[1]!);
    if (includeDynamic) specifiers.push(...[...text.matchAll(DYNAMIC_IMPORT)].map((m) => m[1]!));
    for (const specifier of specifiers) {
      const resolved = resolveSource(file, specifier);
      if (resolved !== null) queue.push(resolved);
      else if (!specifier.startsWith('.') && !specifier.startsWith('@/')) {
        packages.add(packageName(specifier.split('?')[0]!));
      }
    }
  }
  return { files, packages };
}

/** Modules that must stay out of the entry chunk. */
const LAZY_MODULES = [
  'components/analyses/AnalysisPanel.tsx',
  'components/plots/PlotPanelContent.tsx',
  'components/data-grid/DataGrid.tsx',
  'components/data-grid/BusesGrid.tsx',
  'components/data-grid/LinesGrid.tsx',
  'components/data-grid/GeneratorsGrid.tsx',
  'components/data-grid/LoadsGrid.tsx',
  'components/data-grid/ShuntsGrid.tsx',
  'components/analyze/AnalyzePanel.tsx',
  'components/pflow/PflowPanel.tsx',
  'components/pflow/PflowComparePanel.tsx',
  'components/compare/CompareView.tsx',
  'lib/pflowCompare.ts',
  'lib/resultsArchive.ts',
  'lib/exportHtmlReport.ts',
  'lib/htmlReport.ts',
  'components/plots/TimeSeriesPlot.tsx',
  'components/plots/ExternalResultsDialog.tsx',
  'components/plots/ResponseMetricsPanel.tsx',
  'components/sld/SldCanvas.tsx',
  // Reading, fitting and capturing a layout, which only the diagram does:
  // what the first screen reads of one is in `sidecarCore.ts`.
  'components/sld/sidecar.ts',
  // The per-element power-flow overlay helpers, which only the diagram uses;
  // the App root's frame-overlay hook is in `frameOverlay.ts`.
  'components/sld/overlay.ts',
  // The Components tab of the left sidebar, fetched the first time its tab is
  // shown; what a drop target reads of it is in `componentDnd.ts`.
  'components/shell/ComponentLibrary.tsx',
  'components/snapshot/SaveSnapshotDialog.tsx',
  'components/snapshot/LoadSnapshotDialog.tsx',
  'components/bundle/BundleExportDialog.tsx',
  'components/bundle/BundleImportDialogBody.tsx',
  'components/reports/ReportDialog.tsx',
  'components/history/HistoryDrawer.tsx',
  'components/sweep/SweepDialog.tsx',
  'components/pmu/PmuPlacementDialog.tsx',
  'components/profiles/ProfileImportDialog.tsx',
  'components/shell/CommandPalette.tsx',
  'components/shell/ShortcutCheatsheet.tsx',
  // The Inspector and what only it shows.
  'components/inspector/RightInspector.tsx',
  'components/inspector/ElementFormFields.tsx',
  'components/inspector/PlotsAccordion.tsx',
  'components/inspector/DisturbancesAccordion.tsx',
  'components/elements/DeleteElementButton.tsx',
  // The Add element panel and its forms.
  'components/elements/AddElementPanel.tsx',
  'components/elements/ElementForm.tsx',
  'components/elements/elementHelp.ts',
  // What only some visits show: the coach of the first one, the results over
  // the whole window, and the words for a run with frequency controllers.
  'components/shell/FirstRunCoach.tsx',
  'components/shell/ResultsView.tsx',
  'lib/tdsControllers.ts',
  // Judging a power flow against its limits, which the first one that is solved asks for.
  'lib/violations.ts',
  // The drawer's Activity and Messages tabs.
  'components/shell/ActivityPanel.tsx',
  'components/messages/MessagesPanel.tsx',
  // Dialogs of the first screen's menus and lists.
  'components/case/SaveSystemDialog.tsx',
  'components/examples/ExampleCasesDialog.tsx',
  'components/examples/ExampleCard.tsx',
  'components/ybus/YbusDialog.tsx',
  'components/networkMatrix/NetworkMatrixDialog.tsx',
  'components/models/ModelDocDialog.tsx',
  'components/shell/SwitchEngineConfirmDialog.tsx',
  'components/tds/TdsInitResultDialog.tsx',
  'components/disturbance/AddEventDialog.tsx',
  'components/disturbance/DisturbanceForm.tsx',
  // What answers a failed run, fetched once a case is open.
  'components/pflow/ConvergenceErrorPanel.tsx',
  'components/pflow/RuntimeCrashModal.tsx',
  'components/tds/NumericalErrorBanner.tsx',
  'components/error/ProblemDetailsErrorSurface.tsx',
  'components/error/RecoveryActionButton.tsx',
  'streaming/arrow.ts',
];

/**
 * Lazy modules that the lazy module which opens them must not import
 * statically either, so they are a chunk of their own and not part of the
 * opener's: `[opener, module]`.
 */
const LAZY_WITHIN_LAZY: readonly (readonly [string, string])[] = [
  ['components/plots/TimeSeriesPlot.tsx', 'components/plots/ExternalResultsDialog.tsx'],
];

/** Heavy packages whose only importers are lazy modules. */
const LAZY_PACKAGES = [
  'apache-arrow',
  'uplot',
  'html-to-image',
  'cmdk',
  '@xyflow/react',
  'elkjs',
  'react-window',
];

describe('code splitting', () => {
  const eager = reachableFromEntry(false);
  const all = reachableFromEntry(true);
  const rel = (file: string) => path.relative(SRC, file).split(path.sep).join('/');
  const eagerFiles = new Set([...eager.files].map(rel));
  const allFiles = new Set([...all.files].map(rel));

  it('walks a real graph (the entry reaches the app shell and the lazy modules)', () => {
    expect(eagerFiles.has('App.tsx')).toBe(true);
    expect(eagerFiles.has('components/shell/AppShell.tsx')).toBe(true);
    expect(eager.packages.has('react')).toBe(true);
    for (const module of LAZY_MODULES) {
      expect(allFiles.has(module), `${module} is no longer imported anywhere`).toBe(true);
    }
    for (const pkg of LAZY_PACKAGES) {
      expect(all.packages.has(pkg), `${pkg} is no longer imported anywhere`).toBe(true);
    }
  });

  it.each(LAZY_MODULES)('keeps %s out of the entry chunk', (module) => {
    expect(
      eagerFiles.has(module),
      `${module} is statically imported from the entry; load it with lazyNamed(() => import(...))`,
    ).toBe(false);
  });

  it.each(LAZY_WITHIN_LAZY)('keeps %s from importing %s statically', (opener, module) => {
    const fromOpener = reachableFromEntry(false, path.join(SRC, opener));
    const reached = new Set([...fromOpener.files].map(rel));
    expect(allFiles.has(module), `${module} is no longer imported anywhere`).toBe(true);
    expect(
      reached.has(module),
      `${module} is statically imported from ${opener}; load it with lazyNamed(() => import(...))`,
    ).toBe(false);
  });

  it.each(LAZY_PACKAGES)('keeps the %s package out of the entry chunk', (pkg) => {
    expect(
      eager.packages.has(pkg),
      `${pkg} is statically imported from code that loads eagerly`,
    ).toBe(false);
  });

  it('reaches the Model documentation dialog only through import()', () => {
    // Its button sits in the element form, which loads late too, so a static
    // import of the dialog there would not reach the entry: it would load the
    // dialog with every form instead of the first time it is opened.
    const dialog = path.join(SRC, 'components/models/ModelDocDialog.tsx');
    const importers = [...all.files].filter((file) =>
      [...readFileSync(file, 'utf8').matchAll(STATIC_IMPORT)].some(
        (m) => resolveSource(file, m[1]!) === dialog,
      ),
    );
    expect(importers.map(rel)).toEqual([]);
    expect(allFiles.has('components/models/ModelDocDialog.tsx')).toBe(true);
  });
});
