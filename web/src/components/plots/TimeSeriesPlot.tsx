import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import type uPlot from 'uplot';
import { useShallow } from 'zustand/react/shallow';
import { useRunsStore } from '@/store/runs';
import {
  usePlotStore,
  parseColumnName,
  chartKeyOf,
  chartTitle,
  findClosestFrameIdx,
  seriesLabel,
} from '@/store/plot';
import type { DeltaCursors, ParsedSeries, VarGroup } from '@/store/plot';
import type { RunRecord } from '@/store/runs';
import { useUnitsStore } from '@/store/units';
import type { UnitMode } from '@/lib/units';
import { UPlot } from './UPlot';
import { RunLegendChip } from './RunLegendChip';
import { ExternalTraceChip } from './ExternalTraceChip';
import { alignRuns, resampleOnto } from './multiRunAlign';
import type { AlignableRun, AlignedRuns } from './multiRunAlign';
import { primaryRunOf, resolveOverlayRuns, usePlotRunId } from './overlayRuns';
import { SECONDARY_SCALE, planGroupAxes, scaleColumn } from './axes';
import type { AxisPlan, GroupAxes, PlannedSeries } from './axes';
import { deltaCursorPlugin } from './cursorPlugin';
import { CursorControls, CursorTable, CursorTimes } from './CursorReadout';
import { buildCursorRows, clampToRuns, cursorHint } from './cursorRows';
import { yScales } from './yRange';
import { ExportMenu } from '@/components/export/ExportMenu';
import { useExportCaseName } from '@/components/export/useExportCaseName';
import { RUN_VALUES_UNITS_COMMENT, timeSeriesToCsv } from '@/components/export/exportToCsv';
import { elementToPng } from '@/components/export/exportToPng';
import { exportRunToComtrade } from '@/components/export/exportToComtrade';
import { Button } from '@/components/ui/button';
import { openRunHistory } from '@/lib/runHistory';
import { openTdsPanel } from '@/lib/openTdsPanel';
import { runIdToStrokeStyle } from '@/lib/runIdToColor';
import { useLatest } from '@/lib/useLatest';
import { runLabel } from '@/lib/runLabel';
import { useTheme } from '@/lib/useTheme';
import type { ResolvedTheme } from '@/store/theme';
import { useExternalOverlaysStore } from '@/store/externalOverlays';
import type { ExternalOverlayTrace } from '@/store/externalOverlays';
import { useCompareViewStore } from '@/store/compareView';
import { LazyMount } from '@/components/ui/Lazy';
import { lazyNamed } from '@/lib/lazyNamed';
import { cn } from '@/lib/cn';

// The import dialog is a chunk of its own, fetched the first time it is
// opened; this file never imports it statically.
const ExternalResultsDialog = lazyNamed(
  () => import('./ExternalResultsDialog'),
  'ExternalResultsDialog',
  'overlay',
);

/** What the plot exports as: its series as text or as a COMTRADE record, or its picture. */
const PLOT_FORMATS = ['csv', 'png', 'comtrade'] as const;

/**
 * Stacked uPlot instances — one per non-empty variable group — sharing
 * a sync key so the cursor moves in lockstep across all stacks.
 *
 * Reads from ``useRunsStore`` (active run + overlay set) and
 * ``usePlotStore`` (selected series + group expand state). When no run
 * is active OR no series selected, renders the empty-state copy.
 *
 * **Multi-run overlay (Unit 9, v2.0):** when more than one run is plotted
 * (the pinned runs of ``overlayRunIds`` and the active run, which is drawn
 * with them whether it is pinned or not; see ``resolveOverlayRuns``) the
 * plot renders one series family per run, each coloured by
 * a runId-stable hash (see ``runIdToStrokeStyle``). All overlay runs
 * share the variable selection (the picker shows a per-run filter
 * row above the tree when overlay > 1 — see ``VariableTreePicker``).
 * When ``overlayRunIds`` is empty, the plot falls back to the active
 * run only.
 *
 * Axes and units: a group that mixes quantities of different size (a bus's
 * voltage and its angle, a machine's speed and its rotor angle) gives each its
 * own y axis, the angle on the right and in degrees (dashed on a single run's
 * chart; an overlay draws a run's angle in the run's own stroke, see
 * ``buildMultiRunGroupChart``), and the display units (``store/units.ts``) pick
 * pu or kV and Hz for the left one. Each run converts with the bases it was
 * started with. See ``axes.ts``.
 *
 * Mismatched timelines: each run keeps its own t-column, so a run
 * with ``tf=5`` simply ends at t=5 in the stacked plot's shared
 * x-axis (uPlot's ``AlignedData`` accepts NaN gaps; we instead use
 * one ``Series`` per (run, var) pair so the absent rows are simply
 * not plotted past their end).
 *
 * Re-render strategy: this component re-renders when a displayed run
 * changes (new frames append) and on plot-store changes (selection
 * toggle); frames of a run that is not displayed leave it alone.
 * The frame-append path is the hot one (30 Hz max). For each render
 * we pass freshly-sliced typed arrays into ``<UPlot>`` whose data
 * effect calls ``setData`` — uPlot handles redraw efficiently from
 * there. We intentionally do NOT re-create the uPlot instance on data
 * change (only when the options change: the series set, a series
 * colour, the theme or the sync key; see ``useStableOptions``).
 */
export interface TimeSeriesPlotProps {
  /**
   * Optional override for the run id rendered. Defaults to the active
   * run from the runs store. Tests pass an explicit value to bypass
   * the store coupling.
   *
   * When set, this overrides the multi-run overlay set — the plot
   * renders the explicit run only. This preserves the legacy
   * single-run test surface.
   */
  runId?: string;
  className?: string;
  /**
   * Multi-run colour mode (Unit 18 of the v2.0 plan).
   *
   * - ``"hash"`` (default) — each run's series gets a stable colour
   *   from the runId-hash palette (Unit 9 multi-run overlay).
   * - ``"gradient"`` — colours are interpolated across the run set in
   *   insertion order (sweep iterations are inserted in
   *   parameter-value order, so the gradient maps to the parameter
   *   axis).
   */
  colorMode?: 'hash' | 'gradient';
  /**
   * Controls for the plot, drawn at the left of the row above the charts, the
   * export menu's row. They are controls, not part of the picture, so a PNG
   * export leaves them out. They show in the empty states too, where they are
   * the way to get something drawn.
   */
  toolbar?: ReactNode;
  /**
   * Controls drawn beside the export menu, at the end of that row, where they
   * do not push the toolbar onto another line of a narrow panel. Like the
   * toolbar, they are left out of a PNG export and show in the empty states.
   */
  actions?: ReactNode;
}

/**
 * Pick a colour from a perceptually-uniform gradient (oklch hue ramp)
 * for a given (index, total) pair. Maps 0 → magenta, 0.5 → green,
 * 1 → blue. Used by the sweep results viewer (Unit 18) so the
 * parameter axis is visible at a glance.
 */
function gradientColorFor(index: number, total: number): string {
  if (total <= 1) return 'oklch(0.55 0.20 265)';
  const t = index / (total - 1);
  // Hue ramp from 320 (magenta) → 145 (green) → 265 (blue).
  // Two-segment piecewise linear keeps the ramp readable.
  const hue = t < 0.5 ? 320 - t * 2 * (320 - 145) : 145 + (t - 0.5) * 2 * (265 - 145);
  return `oklch(0.60 0.18 ${hue.toFixed(0)})`;
}

/**
 * Single-run-mode (legacy) palette: distinguishable colors for variables
 * within one run. When the plot is in multi-run mode we instead colour
 * by the runId-hash; vars within one run share the run's colour and
 * differ only by uPlot's built-in series legend ordering.
 *
 * Two arrays — one tuned for a light background (lightness ~0.45–0.65)
 * and one bumped for dark mode (~0.65–0.78) so the strokes stay
 * legible against the dark tokens. Each slot keeps the same hue so
 * a series's identity is preserved across theme switches; only the L
 * channel changes. Exported for tests so the dark / light swap is
 * assertable without rendering the full plot.
 */
// eslint-disable-next-line react-refresh/only-export-components
export const PALETTE_LIGHT: readonly string[] = [
  'oklch(0.55 0.20 28)', // red-orange
  'oklch(0.65 0.18 75)', // amber
  'oklch(0.65 0.18 145)', // green
  'oklch(0.60 0.18 200)', // cyan
  'oklch(0.55 0.22 265)', // blue
  'oklch(0.55 0.22 320)', // magenta
  'oklch(0.45 0.10 0)', // muted red
  'oklch(0.50 0.13 100)', // olive
  'oklch(0.50 0.13 175)', // teal
  'oklch(0.50 0.18 295)', // purple
];

// eslint-disable-next-line react-refresh/only-export-components
export const PALETTE_DARK: readonly string[] = [
  'oklch(0.72 0.18 28)', // red-orange
  'oklch(0.78 0.16 75)', // amber
  'oklch(0.75 0.16 145)', // green
  'oklch(0.72 0.16 200)', // cyan
  'oklch(0.70 0.20 265)', // blue
  'oklch(0.70 0.20 320)', // magenta
  'oklch(0.65 0.10 0)', // muted red
  'oklch(0.68 0.12 100)', // olive
  'oklch(0.68 0.12 175)', // teal
  'oklch(0.65 0.16 295)', // purple
];

/**
 * What the stacked charts share through their sync key: the time axis, so the
 * pointer, a drag-zoom and a double-click reset in one chart apply to every chart.
 * Not the y scale: each chart reads a different quantity, so the same y value
 * means nothing in another chart, and uPlot would draw the pointer's horizontal
 * line at that value there (its default syncs the first series' scale).
 */
const SYNC_SCALES: [string, null] = ['x', null];

/** Stroke colours of the A and B cursor lines on each theme. */
const CURSOR_COLORS: Record<ResolvedTheme, { a: string; b: string }> = {
  light: { a: 'oklch(0.5 0.2 265)', b: 'oklch(0.55 0.22 28)' },
  dark: { a: 'oklch(0.75 0.17 265)', b: 'oklch(0.75 0.17 28)' },
};

/** Pick a stable color from the palette by series-name hash. */
function colorFor(name: string, theme: ResolvedTheme): string {
  const palette = theme === 'dark' ? PALETTE_DARK : PALETTE_LIGHT;
  let h = 0;
  for (let i = 0; i < name.length; i++) {
    h = (h * 31 + name.charCodeAt(i)) >>> 0;
  }
  return palette[h % palette.length]!;
}

/** The selected series of ``runs`` that a chart draws, each with the bases of its run. */
function plannedSeries(
  runs: readonly RunRecord[],
  selected: readonly ParsedSeries[],
): PlannedSeries[] {
  const out: PlannedSeries[] = [];
  for (const run of runs) {
    for (const series of selected) {
      if (run.columns[series.name]) out.push({ series, bases: run.bases });
    }
  }
  return out;
}

/** The time axis, then one y axis per quantity: the first on the left, a second on the right. */
function axesOptions(plan: GroupAxes): uPlot.Axis[] {
  return [
    { label: 't (s)' },
    ...plan.axes.map((axis): uPlot.Axis =>
      axis.side === 'left'
        ? { scale: axis.scale, label: axis.label }
        : { scale: axis.scale, label: axis.label, side: 1, grid: { show: false } },
    ),
  ];
}

/**
 * The part of a trace inside ``[tMin, tMax]``. The store keeps every sample of
 * an imported series; a chart uses the ones inside the plotted run's time
 * range, so the chart's x range stays the run's and a longer run plotted later
 * shows more of the series. ``trace.t`` is sorted ascending (once, at import),
 * so the part is one slice. ``null`` when no sample is inside.
 */
function clampTraceToRange(
  trace: ExternalOverlayTrace,
  tMin: number,
  tMax: number,
): ExternalOverlayTrace | null {
  let lo = 0;
  let hi = trace.t.length;
  while (lo < hi && trace.t[lo]! < tMin) lo += 1;
  while (hi > lo && trace.t[hi - 1]! > tMax) hi -= 1;
  if (lo >= hi) return null;
  return { ...trace, t: trace.t.subarray(lo, hi), y: trace.y.subarray(lo, hi) };
}

/** The parts of ``traces`` inside ``[tMin, tMax]``, leaving out a trace with none there. */
function tracesInRange(
  traces: readonly ExternalOverlayTrace[],
  tMin: number,
  tMax: number,
): ExternalOverlayTrace[] {
  if (!(tMin <= tMax)) return [];
  return traces.flatMap((trace) => {
    const clamped = clampTraceToRange(trace, tMin, tMax);
    return clamped === null ? [] : [clamped];
  });
}

/** The stretch of time the runs cover; a run with no rows yet is left out. */
function runsTimeRange(runs: readonly RunRecord[]): { tMin: number; tMax: number } {
  let tMin = Infinity;
  let tMax = -Infinity;
  for (const run of runs) {
    if (run.seqCount === 0) continue;
    tMin = Math.min(tMin, run.t[0]!);
    tMax = Math.max(tMax, run.t[run.seqCount - 1]!);
  }
  return { tMin, tMax };
}

/** A y column of a chart: a typed array, or a column laid out by ``placeOnAxis``. */
type ChartColumn = uPlot.TypedArray | (number | null | undefined)[];

/**
 * A column laid onto a shared time axis that holds other series' times too.
 * Row ``k`` of ``values`` goes to ``rowToAxis[k]`` and every other point of the
 * axis is ``undefined``, which uPlot draws the line straight across, leaves out
 * when it ranges the axis, and the cursor readout passes over: the series is
 * drawn through its own samples and nothing else, at its own times. With
 * ``gapsAsNull`` a value that is not a number (an imported sample the export
 * did not carry as one) is ``null``, where uPlot breaks the line.
 */
function placeOnAxis(
  values: ArrayLike<number>,
  rowToAxis: Int32Array,
  axisLength: number,
  factor = 1,
  gapsAsNull = false,
): (number | null | undefined)[] {
  const out = new Array<number | null | undefined>(axisLength).fill(undefined);
  for (let k = 0; k < rowToAxis.length; k += 1) {
    const value = values[k]!;
    out[rowToAxis[k]!] = gapsAsNull && Number.isNaN(value) ? null : value * factor;
  }
  return out;
}

/** The uPlot series of one imported trace: dashed, after the run series. */
function externalTraceSeries(
  trace: ExternalOverlayTrace,
  leftScale: string,
  theme: ResolvedTheme,
): uPlot.Series {
  return {
    label: trace.label,
    scale: trace.axis === 'right' ? SECONDARY_SCALE : leftScale,
    stroke: colorFor(trace.label, theme),
    width: 1.5,
    points: { show: false },
    dash: [6, 4],
  };
}

/**
 * Build the uPlot options + data for one variable group, single-run mode.
 * Each series gets a unique colour from the variable-name palette. A series
 * on the right-hand axis (an angle) is dashed, so the two axes can be told
 * apart without reading the legend.
 */
function buildGroupChart(
  run: RunRecord,
  group: VarGroup,
  selected: readonly ParsedSeries[],
  syncKey: string,
  theme: ResolvedTheme,
  mode: UnitMode,
  externalTraces: readonly ExternalOverlayTrace[] = [],
): { options: uPlot.Options; data: uPlot.AlignedData; axes: readonly AxisPlan[] } {
  const plan = planGroupAxes(group, plannedSeries([run], selected), mode);
  // Slice typed arrays to the logical seq count (the typed arrays are
  // over-allocated by the runs slice's geometric growth strategy).
  const len = run.seqCount;
  const tSlice = run.t.subarray(0, len);
  // With external traces the chart's x column is the union of the run's
  // timeline and the traces', each trace cut to the run's time range first:
  // it keeps its own time base, and only the samples inside the range are
  // used, so the x range stays the run's and a longer run plotted later shows
  // more of a series. ``alignRuns`` reads ``seqCount``, which a trace carries
  // as its length. The run's own arrays are only read.
  const inRange = len > 0 ? tracesInRange(externalTraces, tSlice[0]!, tSlice[len - 1]!) : [];
  const aligned =
    inRange.length > 0
      ? alignRuns([run, ...inRange.map((trace) => ({ t: trace.t, seqCount: trace.t.length }))])
      : null;
  const dataCols: [Float64Array, ...ChartColumn[]] = [aligned ? aligned.t : tSlice];

  const series: uPlot.Series[] = [{ label: 't' }];
  for (const parsed of selected) {
    const { name } = parsed;
    const col = run.columns[name];
    if (!col) continue;
    const { scale, factor } = plan.place({ series: parsed, bases: run.bases });
    dataCols.push(
      aligned
        ? placeOnAxis(col, aligned.rowToAxis[0]!, aligned.t.length, factor)
        : scaleColumn(col.subarray(0, len), factor),
    );
    series.push({
      label: seriesLabel(parsed),
      scale,
      stroke: colorFor(name, theme),
      width: 1.5,
      points: { show: false },
      ...(scale === SECONDARY_SCALE ? { dash: [6, 4] } : {}),
    });
  }

  if (aligned) {
    const leftScale = plan.axes.find((a) => a.side === 'left')!.scale;
    for (let k = 0; k < inRange.length; k += 1) {
      const trace = inRange[k]!;
      dataCols.push(placeOnAxis(trace.y, aligned.rowToAxis[k + 1]!, aligned.t.length, 1, true));
      series.push(externalTraceSeries(trace, leftScale, theme));
    }
  }

  const options: uPlot.Options = {
    width: 600,
    height: 200,
    series,
    scales: {
      x: { time: false },
      ...yScales(plan.axes),
    },
    axes: axesOptions(plan),
    cursor: {
      sync: { key: syncKey, setSeries: false, scales: SYNC_SCALES },
      drag: { x: true, y: false, uni: 50 },
    },
    legend: { show: true },
  };

  return { options, data: dataCols, axes: plan.axes };
}

/**
 * Build the uPlot options + data for one variable group, multi-run mode.
 *
 * uPlot's ``AlignedData`` requires every series to share a single x
 * (time) column. Since overlay runs may have mismatched timelines, the
 * caller aligns them once (``alignRuns``: the **union of all timestamps**,
 * ascending and without repeats, plus where each run's rows sit on it) and
 * this resamples each (run, var) onto that shared axis, using NaN for the
 * timestamps before the run's first sample and after its last. uPlot
 * renders NaN as a gap, so a run with ``tf=5`` simply has no line past t=5
 * in the shared plot.
 *
 * The alignment does not depend on the group or the variables, so it is
 * made once per render and shared by every stacked chart, not rebuilt for
 * each of them.
 *
 * A series on the right-hand axis (an angle) is not dashed here, unlike the
 * single-run chart. In the hash colour mode the dash is part of what names a
 * run, so a dash for the axis would pass for another run's; in gradient mode
 * nothing is dashed. The axes' own labels and the legend tell the quantities
 * apart.
 */
function buildMultiRunGroupChart(
  runs: readonly RunRecord[],
  aligned: AlignedRuns,
  group: VarGroup,
  selected: readonly ParsedSeries[],
  syncKey: string,
  colorMode: 'hash' | 'gradient' = 'hash',
  mode: UnitMode = 'pu',
  externalTraces: readonly ExternalOverlayTrace[] = [],
  theme: ResolvedTheme = 'light',
): { options: uPlot.Options; data: uPlot.AlignedData; axes: readonly AxisPlan[] } {
  const plan = planGroupAxes(group, plannedSeries(runs, selected), mode);
  const tUnion = aligned.t;
  const dataCols: [Float64Array, ...ChartColumn[]] = [tUnion];
  const series: uPlot.Series[] = [{ label: 't' }];

  for (let runIdx = 0; runIdx < runs.length; runIdx += 1) {
    const run = runs[runIdx]!;
    // Per-run colour override (Unit 20): if the researcher picked a
    // custom swatch in the legend, ``run.colorOverride`` is set and
    // wins over the hash-derived hue. The dash pattern still comes
    // from the runId hash so two custom-coloured runs that happened
    // to land on the same dash family stay visually distinct.
    const style = runIdToStrokeStyle(run.runId, run.colorOverride);
    const gradientColor = colorMode === 'gradient' ? gradientColorFor(runIdx, runs.length) : null;
    const stroke = gradientColor ?? style.color;
    const rowToAxis = aligned.rowToAxis[runIdx]!;
    for (const parsed of selected) {
      const { name } = parsed;
      const col = run.columns[name];
      if (!col) continue;
      // Each run converts with its own bases: a pinned run can belong to
      // another case than the open one.
      const { scale, factor } = plan.place({ series: parsed, bases: run.bases });
      // Resample: copy known values (in the axis's unit), leave NaN elsewhere.
      // With imported traces on the axis too, the other points are left
      // undefined instead, so the cursor readout reads the run at a time that
      // falls next to a trace's sample (see ``placeOnAxis``).
      dataCols.push(
        externalTraces.length > 0
          ? placeOnAxis(col, rowToAxis, tUnion.length, factor)
          : resampleOnto(col, rowToAxis, tUnion.length, factor),
      );
      // Series label encodes the run's label + var name so the legend
      // distinguishes the same var across runs.
      const seriesProps: uPlot.Series = {
        label: `${runLabel(run)} · ${seriesLabel(parsed)}`,
        scale,
        stroke,
        width: 1.5,
        points: { show: false },
      };
      // uPlot's Series.dash is typed as number[] — only set when non-empty
      // so the default solid behaviour kicks in. Skip the dash pattern
      // entirely in gradient mode — the colour ramp already conveys
      // run identity, dashes would be visual noise.
      if (colorMode === 'hash' && style.dash.length > 0) {
        seriesProps.dash = [...style.dash];
      }
      series.push(seriesProps);
    }
  }

  // The imported traces come once, after every run's series, dashed, each at
  // its own times: ``aligned`` was made with the traces' samples inside the
  // runs' time range after the runs (``externalTraces`` are those parts).
  if (externalTraces.length > 0) {
    const leftScale = plan.axes.find((a) => a.side === 'left')!.scale;
    for (let k = 0; k < externalTraces.length; k += 1) {
      const trace = externalTraces[k]!;
      dataCols.push(
        placeOnAxis(trace.y, aligned.rowToAxis[runs.length + k]!, tUnion.length, 1, true),
      );
      series.push(externalTraceSeries(trace, leftScale, theme));
    }
  }

  const options: uPlot.Options = {
    width: 600,
    height: 200,
    series,
    scales: {
      x: { time: false },
      ...yScales(plan.axes),
    },
    axes: axesOptions(plan),
    cursor: {
      sync: { key: syncKey, setSeries: false, scales: SYNC_SCALES },
      drag: { x: true, y: false, uni: 50 },
    },
    legend: { show: true },
  };

  return { options, data: dataCols, axes: plan.axes };
}

/**
 * Which axis reads what, for the chart header: a chart with two axes says so, since
 * the right-hand one is easy to miss on a small chart. ``dashRight`` is whether the
 * series on it are drawn dashed (a single run's chart; see ``buildGroupChart``).
 */
function axesNote(axes: readonly AxisPlan[], dashRight: boolean): string | null {
  const left = axes.find((a) => a.side === 'left');
  const right = axes.find((a) => a.side === 'right');
  if (!left || !right) return null;
  return `${left.label} on the left axis, ${right.label} on the right axis${dashRight ? ' (dashed)' : ''}`;
}

/** The caller's controls, left out of a PNG export; renders nothing without any. */
function Toolbar({ children }: { children: ReactNode }) {
  if (children === undefined || children === null) return null;
  return (
    <div data-export-ignore="" className="flex flex-wrap items-center gap-2">
      {children}
    </div>
  );
}

/** The caller's ``actions`` and the export menu, at the end of the toolbar's row. */
function RowEnd({ actions, children }: { actions: ReactNode; children: ReactNode }) {
  if (actions === undefined || actions === null) return children;
  return (
    <div className="flex flex-wrap items-center gap-2">
      <div data-export-ignore="" className="flex flex-wrap items-center gap-2">
        {actions}
      </div>
      {children}
    </div>
  );
}

/**
 * Empty-state placeholder shown when no series are selected (or no run).
 * ``children`` is a control under the message, for a state that has one way
 * out worth a button (the runs kept in the run history, the settings of a
 * first run). It takes the height left under the toolbar's row and no less
 * than its own, so in a short panel it pushes what follows down and does not
 * lie over it.
 */
function EmptyPlotMessage({ message, children }: { message: string; children?: ReactNode }) {
  return (
    <div
      data-testid="time-series-plot-empty"
      className={cn(
        'flex w-full flex-1 flex-col items-center justify-center gap-2 py-2 text-center',
        'text-muted-foreground text-sm',
      )}
    >
      <span>{message}</span>
      {children}
    </div>
  );
}

/**
 * Keep returning the first of a run of structurally identical values.
 *
 * ``buildGroupChart`` and ``buildMultiRunGroupChart`` make a fresh
 * ``options`` object on every call, and a frame append makes every call
 * a new one. ``<UPlot>`` rebuilds its instance whenever the ``options``
 * reference changes, so passing those objects straight through destroys
 * and recreates the chart at the frame rate. The options only describe
 * the chart (series labels and colours, scales, axes, the sync key), so
 * comparing their JSON is enough to tell "same chart, new data" from "the
 * series set, theme or sync key changed". Options must stay plain data
 * (no formatter functions) for this to be a faithful comparison; the one
 * function they hold, the y range (``yRange.ts``), is the same module-level
 * function every time, so leaving it out of the comparison hides nothing.
 */
function useStableOptions(options: uPlot.Options): uPlot.Options {
  const key = JSON.stringify(options);
  const [stable, setStable] = useState({ key, options });
  if (stable.key === key) return stable.options;
  // Another chart: kept from this render on (React renders again at once, before
  // anything is committed, and that render returns the same object).
  setStable({ key, options });
  return options;
}

/**
 * One chart in the stacked uPlot column. Wraps ``<UPlot>`` and drives
 * the underlying uPlot instance's cursor imperatively when ``scrubT``
 * is set: the cursor's index is the closest frame index for the run
 * timeline (binary searched). When ``scrubT === null`` (live mode)
 * we leave the cursor alone — uPlot's built-in cursor follows the
 * pointer, and the plot's data tail is the head of stream.
 */
function GroupChart({
  chartKey,
  title,
  note,
  options,
  data,
  run,
  scrubT,
  cursors,
  cursorsArmed,
  onPlaceCursor,
  theme,
}: {
  chartKey: string;
  title: string;
  note: string | null;
  options: uPlot.Options;
  data: uPlot.AlignedData;
  run: RunRecord;
  scrubT: number | null;
  cursors: DeltaCursors;
  cursorsArmed: boolean;
  onPlaceCursor: (t: number) => void;
  theme: ResolvedTheme;
}) {
  const uplotRef = useRef<uPlot | null>(null);
  const stableOptions = useStableOptions(options);

  // The cursor plugin is built once per chart and reads what it needs from this
  // ref when it draws or is clicked, so the cursors, the mode and the theme can
  // change without rebuilding the chart (``options`` must stay plain data for
  // ``useStableOptions``, and the plugin is functions).
  const cursorSource = useLatest({ cursors, armed: cursorsArmed, place: onPlaceCursor, theme });
  const withCursors = useMemo<uPlot.Options>(
    () => ({
      ...stableOptions,
      plugins: [
        deltaCursorPlugin({
          cursors: () => cursorSource.current.cursors,
          armed: () => cursorSource.current.armed,
          place: (t) => cursorSource.current.place(t),
          colors: () => CURSOR_COLORS[cursorSource.current.theme],
        }),
      ],
    }),
    [stableOptions, cursorSource],
  );
  // The lines are drawn by the plugin; a moved cursor needs one more draw. Not
  // when the chart has just been built: uPlot is still to make its first draw, and
  // a ``redraw`` that does not recalculate the axes would cancel the sizing that
  // draw does, leaving it with axes it never measured. When it is needed the axes
  // are recalculated, as they are for the first draw.
  const drawnFor = useRef({ a: cursors.a, b: cursors.b, theme });
  useEffect(() => {
    const was = drawnFor.current;
    if (was.a === cursors.a && was.b === cursors.b && was.theme === theme) return;
    drawnFor.current = { a: cursors.a, b: cursors.b, theme };
    uplotRef.current?.redraw(false, true);
  }, [cursors.a, cursors.b, theme]);

  // The chart is a canvas, which a screen reader or a script cannot find or press.
  // What takes a click is the element over the plot area (``over``), so that is the
  // element that is named: a click aimed at the name lands where the cursor plugin
  // listens, and the box it clicks in the middle of is the plot, not the legend and
  // axes around it (a chart whose legend wraps has those at the middle of the whole
  // chart). It says what the next click does while the mode is on. A chart that has
  // just been rebuilt has a new ``over``, so ``withCursors`` is a dependency too.
  const chartName = cursorsArmed ? `${title} chart. ${cursorHint(cursors)}` : `${title} chart`;
  useEffect(() => {
    const over = uplotRef.current?.over;
    if (!over) return;
    over.setAttribute('role', 'group');
    over.setAttribute('aria-label', chartName);
  }, [withCursors, chartName]);

  useEffect(() => {
    const inst = uplotRef.current;
    if (!inst) return;
    if (scrubT === null) {
      // Live mode: leave the cursor alone — uPlot's pointer-driven
      // cursor handles hover, and the plot's data tail is the head of
      // stream so a moving "live cursor" would be visually redundant
      // with the right edge of the chart anyway. The next user
      // interaction (hover, click) will move the cursor.
      return;
    }
    // Translate scrubT → frame index → x-pixel (via uPlot's valToPos).
    // We do the index lookup ourselves (not uPlot's valToIdx) because
    // the runs slice may over-allocate the t typed array; we know the
    // logical seqCount and don't want the uPlot data array's length
    // to shadow it (they should match in practice but the binary
    // search is cheap and self-documenting).
    const idx = findClosestFrameIdx(run.t, run.seqCount, scrubT);
    if (idx < 0) return;
    const t = run.t[idx];
    if (t === undefined) return;
    // valToPos returns CSS pixels (canvasPixels=false) — what setCursor wants.
    // jsdom: the underlying canvas has zero size, but our jsdom test
    // shim mocks uPlot entirely, so the call is captured by the spy
    // and never reaches the real implementation.
    let left: number;
    try {
      left = inst.valToPos(t, 'x');
    } catch {
      // Some uPlot mocks (and the very-first render before scales are
      // set up) can throw; fall back to 0 — the cursor is a transient
      // visual cue, not load-bearing for correctness.
      left = 0;
    }
    inst.setCursor({ left, top: 0 }, false);
  }, [scrubT, run]);

  return (
    <div
      key={chartKey}
      data-testid={`time-series-plot-group-${chartKey}`}
      data-cursors-armed={cursorsArmed ? 'true' : 'false'}
      className={cn(
        'border-border flex min-h-[260px] flex-1 flex-col overflow-hidden rounded border',
        cursorsArmed ? '[&_.u-over]:cursor-crosshair' : '',
      )}
    >
      <div
        className={cn(
          'border-border flex h-7 shrink-0 items-center justify-between gap-3 border-b px-2',
          'text-xs',
        )}
      >
        <span className="text-foreground font-medium whitespace-nowrap">{title}</span>
        {note !== null ? (
          <span
            data-testid={`time-series-plot-axes-${chartKey}`}
            className="text-muted-foreground truncate"
          >
            {note}
          </span>
        ) : null}
      </div>
      {/* The chart takes what the card has under its header. It is laid out by the
          card (flex), not sized from its own content, and the chart fills it
          absolutely: ``UPlot`` sizes itself to this box, and a box that grew
          with the chart would make it grow again. */}
      <div className="relative min-h-0 flex-1">
        <UPlot options={withCursors} data={data} uplotRef={uplotRef} className="absolute inset-0" />
      </div>
    </div>
  );
}

export function TimeSeriesPlot({
  runId,
  className,
  colorMode = 'hash',
  toolbar,
  actions,
}: TimeSeriesPlotProps) {
  // The active run, or the first pinned one when no run is active.
  const effectiveRunId = usePlotRunId(runId);
  const { resolvedTheme } = useTheme();

  // Resolve the set of runs to render (see ``resolveOverlayRuns`` for the
  // priority). The intersection of the picker selection (in plot store) is
  // shared across all overlay runs.
  //
  // Selecting the resolved runs with shallow equality, not the whole runs
  // map, keeps the plot (and every chart it would rebuild) out of changes
  // to a run that is not on it.
  const overlayRuns = useRunsStore(useShallow((s) => resolveOverlayRuns(s, runId)));
  // The runs' column-name lists, which do not change while a run streams
  // (``overlayRuns`` is a new array on every frame of a displayed run,
  // these are not).
  const columnLists = useRunsStore(
    useShallow((s) => resolveOverlayRuns(s, runId).map((r) => r.columnNames)),
  );

  const isMultiRun = overlayRuns.length > 1;
  // The one run the single-run parts follow (the CSV and COMTRADE exports, the
  // scrub cursor): the active run while there is one, see ``primaryRunOf``.
  const primaryRun = primaryRunOf(overlayRuns, effectiveRunId);
  // Runs kept after Clear run from view, a case change or a reload of the page, which
  // nothing plots until one is started or pinned: the empty plot says how many
  // there are and has a button that opens the run history.
  const retainedRunCount = useRunsStore((s) => Object.keys(s.runs).length);

  const selected = usePlotStore((s) =>
    effectiveRunId ? s.selectedByRun[effectiveRunId] : undefined,
  );
  const scrubT = usePlotStore((s) =>
    effectiveRunId ? (s.scrubByRun[effectiveRunId] ?? null) : null,
  );
  const storedCursors = usePlotStore((s) =>
    effectiveRunId ? s.cursorsByRun[effectiveRunId] : undefined,
  );
  const cursorsArmed = usePlotStore((s) => s.cursorsArmed);
  const placeCursor = usePlotStore((s) => s.placeCursor);
  const setCursor = usePlotStore((s) => s.setCursor);
  const cursors = useMemo<DeltaCursors>(
    () => ({ a: storedCursors?.a ?? null, b: storedCursors?.b ?? null }),
    [storedCursors],
  );
  const onPlaceCursor = useCallback(
    (t: number) => {
      if (effectiveRunId) placeCursor(effectiveRunId, t);
    },
    [effectiveRunId, placeCursor],
  );
  // The runs as of the latest frame, for a time typed into a cursor's box to be
  // held to what they cover without the callback changing with every frame.
  const runsRef = useLatest(overlayRuns);
  const onSetCursor = useCallback(
    (which: keyof DeltaCursors, t: number | null) => {
      if (effectiveRunId) {
        setCursor(effectiveRunId, which, t === null ? null : clampToRuns(t, runsRef.current));
      }
    },
    [effectiveRunId, setCursor, runsRef],
  );
  const caseName = useExportCaseName();
  const containerRef = useRef<HTMLDivElement>(null);
  const unitMode = useUnitsStore((s) => s.mode);
  // The imported external traces and the dialog's open flag.
  const externalTraces = useExternalOverlaysStore((s) => s.traces);
  const externalDialogOpen = useExternalOverlaysStore((s) => s.dialogOpen);
  const openExternalDialog = useExternalOverlaysStore((s) => s.openDialog);
  const closeExternalDialog = useExternalOverlaysStore((s) => s.closeDialog);

  // Group the selected series by chart (``chartKeyOf``: a streamed group is one
  // chart, an ANDES variable is one chart per variable) using the column-name
  // parser. In single-run mode we use the run's columnNames for stable order;
  // in multi-run mode we use the union of column names across overlay
  // runs (still ordered by primary run first, then any extras).
  //
  // Keyed on the column lists rather than the runs, so a streamed frame does
  // not redo the walk over every column name (1208 on the WECC case).
  const groupedSelections = useMemo(() => {
    if (columnLists.length === 0 || !selected) {
      return new Map<string, { group: VarGroup; series: ParsedSeries[] }>();
    }
    const groups = new Map<string, { group: VarGroup; series: ParsedSeries[] }>();
    const seen = new Set<string>();
    const orderedNames: string[] = [];
    for (const columnNames of columnLists) {
      for (const name of columnNames) {
        if (seen.has(name)) continue;
        seen.add(name);
        orderedNames.push(name);
      }
    }
    for (const name of orderedNames) {
      if (!selected.has(name)) continue;
      const parsed = parseColumnName(name);
      if (!parsed) continue;
      const key = chartKeyOf(parsed);
      const bucket = groups.get(key);
      if (bucket) bucket.series.push(parsed);
      else groups.set(key, { group: parsed.group, series: [parsed] });
    }
    return groups;
  }, [columnLists, selected]);

  const syncKey = effectiveRunId ? `tds-run-${effectiveRunId}` : 'tds-run-empty';

  // CSV export builds a long-form `(time, variable, value)` table over
  // the currently-selected series. Slices the run's typed-array columns
  // to the logical seqCount before serialising. When the run is in
  // `connection: "lagged"` state the runs slice has already evicted
  // some early rows; we surface a generic warning header (the runs
  // slice does not currently track the dropped count — Unit 2
  // plan-divergence: per-run dropped-row tracking deferred).
  //
  // CSV export is single-run only — it exports the primary run (the
  // active one, or the first pinned when none is active). Multi-run CSV
  // would need to combine timelines and is deferred to Unit 18.
  const onExportCsv = useCallback(() => {
    const run = primaryRun;
    if (!run || !selected || selected.size === 0) return null;
    const len = run.seqCount;
    if (len === 0) return null;
    const tSlice = run.t.subarray(0, len);
    const orderedNames: string[] = [];
    for (const name of run.columnNames) {
      if (selected.has(name)) orderedNames.push(name);
    }
    const cols: Record<string, ArrayLike<number>> = {};
    for (const name of orderedNames) {
      const col = run.columns[name];
      if (!col) continue;
      cols[name] = col.subarray(0, len);
    }
    // Lagged-run signal: the runs slice flips `connection` to `"lagged"`
    // when active-run eviction kicks in, but doesn't expose the row
    // count. Pass `1` so the warning header is emitted; downstream
    // tooling can detect truncation even without an exact count.
    const droppedRowCount = run.connection === 'lagged' ? 1 : undefined;
    return timeSeriesToCsv({
      t: tSlice,
      columns: cols,
      droppedRowCount,
      comments: [RUN_VALUES_UNITS_COMMENT],
    });
  }, [primaryRun, selected]);

  // COMTRADE export of the same series: the substrate writes them as an IEEE
  // C37.111 record. Single-run, like the CSV.
  const onExportComtrade = useCallback(() => {
    const run = primaryRun;
    if (!run || !selected || selected.size === 0) return null;
    return exportRunToComtrade(run, [...selected]);
  }, [primaryRun, selected]);

  // PNG export rasterises the chart container (uPlot canvas + axis
  // labels + legend) via html-to-image. Returns null when the chart
  // hasn't laid out yet so the menu surfaces "No data to export".
  const onExportPng = useCallback(async () => {
    const el = containerRef.current;
    if (!el) return null;
    return await elementToPng(el);
  }, []);

  // Build per-group chart props. The ``options`` made here are a new
  // object on every pass; ``GroupChart`` hands <UPlot /> the same one
  // while they stay structurally equal, so the construction effect
  // inside <UPlot /> only re-fires when the series set, a series colour,
  // the theme or the sync key changes. Data updates flow through the
  // data prop and trigger uPlot.setData inside the wrapper.
  const charts = useMemo(() => {
    if (overlayRuns.length === 0) return [];
    const out: Array<{
      key: string;
      title: string;
      note: string | null;
      options: uPlot.Options;
      data: uPlot.AlignedData;
      axes: readonly AxisPlan[];
    }> = [];
    // One time axis serves every stacked chart, so merge the runs' timelines
    // once here and not once per group. The external traces are merged with
    // them, cut to the runs' time range: each keeps its own time base, and
    // only the samples inside the range land on the axis, so the x range
    // stays the runs' (a longer run plotted later shows more of a series).
    const { tMin, tMax } = runsTimeRange(overlayRuns);
    const shownTraces = isMultiRun ? tracesInRange(externalTraces, tMin, tMax) : [];
    const alignable: readonly AlignableRun[] = [
      ...overlayRuns,
      ...shownTraces.map((trace) => ({ t: trace.t, seqCount: trace.t.length })),
    ];
    const aligned = isMultiRun && groupedSelections.size > 0 ? alignRuns(alignable) : null;
    for (const [key, { group, series }] of groupedSelections) {
      const title = chartTitle(group, new Set(series.map((p) => p.field)));
      if (aligned) {
        const { axes, ...chart } = buildMultiRunGroupChart(
          overlayRuns,
          aligned,
          group,
          series,
          syncKey,
          colorMode,
          unitMode,
          shownTraces,
          resolvedTheme,
        );
        out.push({ key, title, note: axesNote(axes, false), axes, ...chart });
      } else {
        const { axes, ...chart } = buildGroupChart(
          primaryRun!,
          group,
          series,
          syncKey,
          resolvedTheme,
          unitMode,
          externalTraces,
        );
        out.push({ key, title, note: axesNote(axes, true), axes, ...chart });
      }
    }
    return out;
    // ``overlayRuns`` reference changes every frame append (Zustand
    // returns a new object), so this memo recomputes each frame —
    // that's the intended hot path; the memo's role here is just
    // structuring. Building the options again is cheap; what must not
    // happen is ``<UPlot />`` seeing a new options object each time.
  }, [
    overlayRuns,
    isMultiRun,
    primaryRun,
    groupedSelections,
    syncKey,
    colorMode,
    resolvedTheme,
    unitMode,
    externalTraces,
  ]);

  // The value of every plotted series under each cursor, in the units the charts
  // show. Read from the charts' own data, so it needs no unit logic of its own.
  // The readout is there from the moment the mode is turned on, not from the
  // first click: the strip of times sits above the charts, and one that appeared
  // when A was placed would push them down from under the pointer on its way to
  // placing B. The table of values goes under them, out of the pointer's way.
  const showReadout = cursorsArmed || cursors.a !== null || cursors.b !== null;
  const cursorRows = useMemo(
    () => (showReadout ? buildCursorRows(charts, cursors) : []),
    [charts, cursors, showReadout],
  );

  if (!effectiveRunId || overlayRuns.length === 0) {
    return (
      <div className={cn('flex h-full w-full flex-col', className)}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Toolbar>{toolbar}</Toolbar>
          <RowEnd actions={actions}>
            <ExportMenu formats={PLOT_FORMATS} disabled panel="time-series" label="Export plot" />
          </RowEnd>
        </div>
        {retainedRunCount > 0 ? (
          <EmptyPlotMessage
            message={`No run is plotted. ${
              retainedRunCount === 1
                ? '1 earlier run is kept in the run history: pin it there to plot it'
                : `${retainedRunCount} earlier runs are kept in the run history: pin one there to plot it`
            }, or run a TDS.`}
          >
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={openRunHistory}
              data-testid="time-series-plot-open-history"
            >
              Open run history
            </Button>
          </EmptyPlotMessage>
        ) : (
          <EmptyPlotMessage message="Run a TDS to see results">
            <span className="text-xs">
              How long the run goes, its step and what it records are set in the Analysis tab, under
              Time domain.
            </span>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={openTdsPanel}
              data-testid="time-series-plot-open-tds-settings"
            >
              Open TDS settings
            </Button>
          </EmptyPlotMessage>
        )}
      </div>
    );
  }

  if (charts.length === 0) {
    return (
      <div className={cn('flex h-full w-full flex-col', className)}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Toolbar>{toolbar}</Toolbar>
          <RowEnd actions={actions}>
            <ExportMenu formats={PLOT_FORMATS} disabled panel="time-series" label="Export plot" />
          </RowEnd>
        </div>
        <EmptyPlotMessage message="Select variables to plot" />
      </div>
    );
  }

  return (
    <div
      ref={containerRef}
      data-testid="time-series-plot"
      data-run-id={effectiveRunId}
      data-overlay-count={overlayRuns.length}
      data-scrub-t={scrubT === null ? '' : String(scrubT)}
      data-color-mode={colorMode}
      className={cn('flex h-full w-full flex-col gap-2', className)}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Toolbar>{toolbar}</Toolbar>
          <CursorControls runId={effectiveRunId} />
          {/* With several runs each has a chip. One alone says what it is, its engine too. */}
          {!isMultiRun && primaryRun !== null && primaryRun !== undefined ? (
            <span data-testid="time-series-plot-run" className="text-muted-foreground text-xs">
              {runLabel(primaryRun)}
            </span>
          ) : null}
          {isMultiRun || externalTraces.length > 0 ? (
            <div
              data-testid="time-series-plot-legend"
              className="flex flex-wrap items-center gap-1"
            >
              {/* A chip reads its own pin: the active run is here without one. */}
              {isMultiRun
                ? overlayRuns.map((r) => <RunLegendChip key={r.runId} runId={r.runId} />)
                : null}
              {externalTraces.map((trace) => (
                <ExternalTraceChip
                  key={trace.id}
                  trace={trace}
                  color={colorFor(trace.label, resolvedTheme)}
                />
              ))}
            </div>
          ) : null}
        </div>
        <RowEnd actions={actions}>
          <ExportMenu
            formats={PLOT_FORMATS}
            label="Export plot"
            panel="time-series"
            // A run kept from another case is named for its own case.
            caseName={primaryRun?.caseName ?? caseName}
            runId={effectiveRunId}
            onExportCsv={onExportCsv}
            onExportPng={onExportPng}
            onExportComtrade={onExportComtrade}
            extraActions={[
              {
                id: 'import-external',
                label: 'Import external result…',
                hint: 'Overlay a TSAT or PSS/E export (.xlsx) on this plot',
                onSelect: openExternalDialog,
              },
              {
                id: 'compare-results',
                label: 'Compare results…',
                hint: 'Two runs or results files side by side, with tolerances',
                onSelect: () => useCompareViewStore.getState().openCompareView(),
              },
            ]}
          />
        </RowEnd>
      </div>
      {showReadout ? <CursorTimes cursors={cursors} onSet={onSetCursor} /> : null}
      {charts.map(({ key, title, note, options, data }) => (
        <GroupChart
          key={key}
          chartKey={key}
          title={title}
          note={note}
          options={options}
          data={data}
          run={primaryRun!}
          scrubT={scrubT}
          cursors={cursors}
          cursorsArmed={cursorsArmed}
          onPlaceCursor={onPlaceCursor}
          theme={resolvedTheme}
        />
      ))}
      {showReadout ? <CursorTable cursors={cursors} rows={cursorRows} /> : null}
      <LazyMount when={externalDialogOpen} onLoadFailed={closeExternalDialog}>
        <ExternalResultsDialog />
      </LazyMount>
    </div>
  );
}
