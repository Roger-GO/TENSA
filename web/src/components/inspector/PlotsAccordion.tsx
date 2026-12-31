import { useEffect, useMemo, useRef, useState } from 'react';
import { formatMvar } from '@/lib/reactivePower';
import { ChartLineIcon, EmptyState } from '@/components/ui/EmptyState';
import { useCaseStore } from '@/store/case';
import type { SelectedElement } from '@/store/case';
import { seriesName } from '@/store/plot';
import { useRunsStore } from '@/store/runs';
import { usePflowStore } from '@/store/pflow';
import { useUnitsStore } from '@/store/units';
import type { RunRecord } from '@/store/runs';
import { cn } from '@/lib/cn';
import { findTopologyEntry, generatorRowKey } from '@/lib/topology';
import {
  busBaseKv,
  displayDecimals,
  radToDeg,
  speedDisplay,
  unitBasesOf,
  voltageDisplay,
  type UnitBases,
} from '@/lib/units';
import { InlineSparkline } from './InlineSparkline';

/**
 * PlotsAccordion (v3 Unit 9).
 *
 * Renders the per-element Plots section of the RightInspector accordion.
 * Three-tier data-source cascade per the F-FEAS-6 resolution:
 *
 *   1. Active TDS run + matching column → ``InlineSparkline`` from the
 *      run's history, under the element's key (``seriesName`` in
 *      ``store/plot.ts``), whichever engine ran it. A machine and its
 *      static generator are one unit there.
 *   2. PF result (no active TDS) → static scalar badge from the
 *      ``pflow.lastRun`` summary.
 *   3. Neither → ``<EmptyState />`` ("Run power flow or TDS to populate plots.")
 *
 * Voltage and speed read in pu or in kV and Hz with the display units
 * (``lib/units.ts``); angles read in degrees. A run's samples convert with the
 * bases the run was started with, the PF badge with those of the open case.
 *
 * Implementation detail: the runs store is updated per-frame as TDS rows
 * stream in. Subscribing directly via Zustand triggers a render every
 * frame which churns the DOM. Per the plan this component throttles via
 * ``requestAnimationFrame`` — at most one render per animation frame —
 * and caps the rendered samples at 200 to keep the SVG path bounded.
 */

const SAMPLE_CAP = 200;

// Plot channels exist only for static elements; a controller selection
// falls through `KindContent`'s default branch to the empty state (a
// controller's signals plot under its parent device).
type SelectedKind = SelectedElement['kind'];

/** The last ``SAMPLE_CAP`` values a run holds of a column, or null when it has no such column. */
function latestSamples(run: RunRecord | undefined, columnName: string): Float64Array | null {
  const col = run?.columns[columnName];
  if (!run || !col) return null;
  const view = col.subarray(0, run.seqCount);
  const start = view.length > SAMPLE_CAP ? view.length - SAMPLE_CAP : 0;
  return view.slice(start);
}

/**
 * Subscribe to the active run's column slice with a frame throttle.
 * Returns the latest sliced ``Float64Array`` (or null when no run /
 * column is available). The hook re-renders at most once per
 * ``requestAnimationFrame`` regardless of how many appends fire on the
 * runs store between frames.
 */
function useThrottledColumn(columnName: string | null): Float64Array | null {
  const activeRunId = useRunsStore((s) => s.activeRunId);
  // Sampled once as the run or the column is picked, so the panel paints
  // immediately on first selection without waiting for the next frame append;
  // with the number of frames the run held then.
  const picked = useMemo(() => {
    if (!activeRunId || !columnName) return { samples: null, frames: 0 };
    const run = useRunsStore.getState().runs[activeRunId];
    return { samples: latestSamples(run, columnName), frames: run?.seqCount ?? 0 };
  }, [activeRunId, columnName]);
  // What the subscription below sampled since, with the pick it is of: the
  // same run and column picked again later is sampled again.
  const [snapshot, setSnapshot] = useState<{
    of: typeof picked;
    samples: Float64Array | null;
  } | null>(null);
  const rafRef = useRef<number | null>(null);
  const pendingRef = useRef<Float64Array | null>(null);

  useEffect(() => {
    if (!activeRunId || !columnName) return;

    const flush = () => {
      rafRef.current = null;
      const next = pendingRef.current;
      pendingRef.current = null;
      if (next === null) return;
      setSnapshot({ of: picked, samples: next });
    };

    const schedule = (next: Float64Array) => {
      pendingRef.current = next;
      if (rafRef.current !== null) return;
      // jsdom + vitest run with a polyfilled rAF that's effectively
      // setTimeout(0); production wires the real frame loop. Either way
      // we only enqueue once per pending slice.
      rafRef.current = requestAnimationFrame(flush);
    };

    // Frames appended between the render that sampled the column and this
    // subscription are caught up with at the next frame.
    const run = useRunsStore.getState().runs[activeRunId];
    const now = run && run.seqCount !== picked.frames ? latestSamples(run, columnName) : null;
    if (now !== null) schedule(now);

    const unsubscribe = useRunsStore.subscribe((state) => {
      const run: RunRecord | undefined = state.runs[activeRunId];
      if (!run) {
        if (pendingRef.current !== null) pendingRef.current = null;
        setSnapshot({ of: picked, samples: null });
        return;
      }
      const next = latestSamples(run, columnName);
      if (next !== null) schedule(next);
    });

    return () => {
      unsubscribe();
      if (rafRef.current !== null) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
      pendingRef.current = null;
    };
  }, [activeRunId, columnName, picked]);

  return snapshot?.of === picked ? snapshot.samples : picked.samples;
}

/** The unit bases of the active run: what its streamed values convert to actual units with. */
function useActiveRunBases(): UnitBases | undefined {
  return useRunsStore((s) => (s.activeRunId ? s.runs[s.activeRunId]?.bases : undefined));
}

/** The column of a quantity of the element a run names `runKey`. */
function columnOf(quantity: string, runKey: string | null): string | null {
  return runKey === null ? null : seriesName(quantity, runKey);
}

/**
 * What a run names an element by. A unit and its machine are one there, under the key of the
 * unit; a second machine on the same unit has series of its own, under its own key.
 */
function runKeyOf(key: string | null | undefined): string | null {
  if (key == null) return null;
  return /\/machine~\d+$/.test(key) ? key : (key.split('/', 1)[0] ?? key);
}

interface KindContentProps {
  kind: SelectedKind;
  idx: string;
  /** What a run names the element by: its key, and its unit's for a machine. */
  runKey: string | null;
  /** Row of the PF result's `generator_outputs` that a generator reads. */
  pflowKey: string;
  /** The open case's unit bases, for the values read off the PF result. */
  bases: UnitBases | undefined;
}

function BusContent({
  idx,
  runKey,
  bases,
}: {
  idx: string;
  runKey: string | null;
  bases: UnitBases | undefined;
}) {
  const samples = useThrottledColumn(columnOf('voltage', runKey));
  const pflow = usePflowStore((s) => s.lastRun);
  const unitMode = useUnitsStore((s) => s.mode);
  const runBases = useActiveRunBases();

  if (samples && samples.length >= 2) {
    const display = voltageDisplay(unitMode, busBaseKv(runBases, idx));
    const decimals = displayDecimals(display, 4);
    return (
      <InlineSparkline
        values={Array.from(samples, (v) => v * display.factor)}
        label={`Voltage (${display.unit})`}
        valueFormat={(v) => v.toFixed(decimals)}
      />
    );
  }
  if (pflow && pflow.converged) {
    const v = pflow.bus_voltages[idx];
    if (v !== undefined && Number.isFinite(v)) {
      const display = voltageDisplay(unitMode, busBaseKv(bases, idx));
      return (
        <div data-testid="plots-static-badge" className="flex flex-col gap-1">
          <span className="text-muted-foreground text-[10px] tracking-wide uppercase">
            Voltage ({display.unit})
          </span>
          <span className="text-foreground font-mono text-lg">
            {(v * display.factor).toFixed(displayDecimals(display, 4))}
          </span>
          <span className="text-muted-foreground text-[10px]">From PF result</span>
        </div>
      );
    }
  }
  return <PlotsEmpty />;
}

function GeneratorContent({ runKey, pflowKey }: { runKey: string | null; pflowKey: string }) {
  const omegaSamples = useThrottledColumn(columnOf('rotor_speed', runKey));
  const deltaSamples = useThrottledColumn(columnOf('rotor_angle', runKey));
  const pflow = usePflowStore((s) => s.lastRun);
  const unitMode = useUnitsStore((s) => s.mode);
  const runBases = useActiveRunBases();

  const hasOmega = omegaSamples && omegaSamples.length >= 2;
  const hasDelta = deltaSamples && deltaSamples.length >= 2;
  if (hasOmega || hasDelta) {
    const speed = speedDisplay(unitMode, runBases?.freqHz);
    const speedDecimals = displayDecimals(speed, 4);
    return (
      <div className="flex flex-col gap-3">
        {hasOmega ? (
          <InlineSparkline
            values={Array.from(omegaSamples!, (v) => v * speed.factor)}
            label={speed.unit === 'Hz' ? 'f (Hz)' : 'ω (pu)'}
            valueFormat={(v) => v.toFixed(speedDecimals)}
          />
        ) : null}
        {hasDelta ? (
          <InlineSparkline
            values={Array.from(deltaSamples!, radToDeg)}
            label="δ (°)"
            valueFormat={(v) => v.toFixed(2)}
          />
        ) : null}
      </div>
    );
  }

  if (pflow && pflow.converged) {
    const gen = pflow.generator_outputs?.[pflowKey];
    if (gen) {
      return (
        <div data-testid="plots-static-badge" className="flex flex-col gap-2">
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-muted-foreground text-[10px] tracking-wide uppercase">P</span>
            <span className="text-foreground font-mono text-sm">{gen.p.toFixed(2)} MW</span>
          </div>
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-muted-foreground text-[10px] tracking-wide uppercase">Q</span>
            <span className="text-foreground font-mono text-sm">{formatMvar(gen.q)}</span>
          </div>
          <span className="text-muted-foreground text-[10px]">From PF result</span>
        </div>
      );
    }
  }
  return <PlotsEmpty />;
}

function LineContent({ idx, runKey }: { idx: string; runKey: string | null }) {
  const pSamples = useThrottledColumn(columnOf('p_from', runKey));
  const qSamples = useThrottledColumn(columnOf('q_from', runKey));
  const pflow = usePflowStore((s) => s.lastRun);

  const hasP = pSamples && pSamples.length >= 2;
  const hasQ = qSamples && qSamples.length >= 2;
  if (hasP || hasQ) {
    return (
      <div className="flex flex-col gap-3">
        {hasP ? (
          <InlineSparkline
            values={Array.from(pSamples!)}
            label="P (MW)"
            valueFormat={(v) => v.toFixed(2)}
          />
        ) : null}
        {hasQ ? (
          <InlineSparkline
            values={Array.from(qSamples!)}
            label="Q (MVAr)"
            valueFormat={(v) => v.toFixed(2)}
          />
        ) : null}
      </div>
    );
  }
  if (pflow && pflow.converged) {
    const flow = pflow.line_flows?.[idx];
    if (flow) {
      return (
        <div data-testid="plots-static-badge" className="flex flex-col gap-2">
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-muted-foreground text-[10px] tracking-wide uppercase">P</span>
            <span className="text-foreground font-mono text-sm">{flow.p.toFixed(2)} MW</span>
          </div>
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-muted-foreground text-[10px] tracking-wide uppercase">Q</span>
            <span className="text-foreground font-mono text-sm">{formatMvar(flow.q)}</span>
          </div>
          <span className="text-muted-foreground text-[10px]">From PF result</span>
        </div>
      );
    }
  }
  return <PlotsEmpty />;
}

function LoadContent({ idx }: { idx: string }) {
  const pflow = usePflowStore((s) => s.lastRun);
  if (pflow && pflow.converged) {
    const ld = pflow.load_consumption?.[idx];
    if (ld) {
      return (
        <div data-testid="plots-static-badge" className="flex flex-col gap-2">
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-muted-foreground text-[10px] tracking-wide uppercase">P</span>
            <span className="text-foreground font-mono text-sm">{ld.p.toFixed(2)} MW</span>
          </div>
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-muted-foreground text-[10px] tracking-wide uppercase">Q</span>
            <span className="text-foreground font-mono text-sm">{formatMvar(ld.q)}</span>
          </div>
          <span className="text-muted-foreground text-[10px]">From PF result</span>
        </div>
      );
    }
  }
  return <PlotsEmpty />;
}

function PlotsEmpty() {
  return (
    <EmptyState
      icon={<ChartLineIcon />}
      title="No plot data"
      description="Run power flow or TDS to populate this section."
      emptyStateKey="plots-accordion-empty"
      className="py-4"
    />
  );
}

function KindContent({ kind, idx, runKey, pflowKey, bases }: KindContentProps) {
  switch (kind) {
    case 'bus':
      return <BusContent idx={idx} runKey={runKey} bases={bases} />;
    case 'generator':
      return <GeneratorContent runKey={runKey} pflowKey={pflowKey} />;
    case 'line':
    case 'transformer':
      return <LineContent idx={idx} runKey={runKey} />;
    case 'load':
      return <LoadContent idx={idx} />;
    case 'shunt':
    default:
      return <PlotsEmpty />;
  }
}

export interface PlotsAccordionProps {
  className?: string;
}

export function PlotsAccordion({ className }: PlotsAccordionProps) {
  const selectedElement = useCaseStore((s) => s.selectedElement);
  const topology = useCaseStore((s) => s.topology);
  if (!selectedElement) {
    return (
      <div data-testid="plots-accordion" className={cn('flex flex-col gap-2', className)}>
        <PlotsEmpty />
      </div>
    );
  }
  // A dynamic machine has no PF row of its own: it reads its static generator's.
  const entry = topology ? findTopologyEntry(topology, selectedElement) : null;
  return (
    <div data-testid="plots-accordion" className={cn('flex flex-col gap-2', className)}>
      <KindContent
        kind={selectedElement.kind}
        idx={selectedElement.idx}
        runKey={runKeyOf(entry?.key)}
        pflowKey={entry ? generatorRowKey(entry) : selectedElement.idx}
        bases={unitBasesOf(topology)}
      />
    </div>
  );
}
