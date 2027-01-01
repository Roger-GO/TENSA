/**
 * The state a time-domain run ended in, as the operating point the tables and the diagram
 * show: the last voltages the run recorded, which are there whichever engine ran it.
 */
import type { PflowResult, TopologySummary } from '@/api/types';
import { busIdxByKey } from '@/components/sld/voltage';
import { parseColumnName } from '@/store/plot';
import type { RunRecord } from '@/store/runs';

/** Null for a run that recorded no bus voltage. */
export function endOfRun(run: RunRecord, topology: TopologySummary | null): PflowResult | null {
  const last = run.seqCount - 1;
  if (last < 0) return null;
  const idxOf = topology === null ? undefined : busIdxByKey(topology);
  const bus_voltages: Record<string, number> = {};
  const bus_angles: Record<string, number> = {};
  for (const name of run.columnNames) {
    const series = parseColumnName(name);
    if (series === null || series.group !== 'bus_v') continue;
    const value = run.columns[name]?.[last];
    if (value === undefined || !Number.isFinite(value)) continue;
    const idx = idxOf?.get(series.neutral?.key ?? '') ?? series.elementIdx;
    (series.field === 'v' ? bus_voltages : bus_angles)[idx] = value;
  }
  if (Object.keys(bus_voltages).length === 0) return null;
  return {
    run_id: run.runId,
    engine: run.engine ?? '',
    converged: true,
    iterations: 0,
    mismatch: 0,
    bus_voltages,
    bus_angles,
  };
}
