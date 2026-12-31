import { describe, expect, it } from 'vitest';
import type { TopologySummary } from '@/api/types';
import { endOfRun } from '@/lib/runEnd';
import type { RunRecord } from '@/store/runs';

const run = (columns: Record<string, number[]>) =>
  ({
    runId: 'r1',
    engine: 'veragrid',
    seqCount: 2,
    columnNames: Object.keys(columns),
    // Longer than what is in it, as a stream leaves it.
    columns: Object.fromEntries(
      Object.entries(columns).map(([name, y]) => [name, Float64Array.from([...y, 0])]),
    ),
  }) as unknown as RunRecord;

describe('endOfRun', () => {
  it('is the last voltage and angle of each bus, by the idx the case has it under', () => {
    const topology = {
      buses: [{ idx: 'North', name: 'North', kind: 'Bus', key: 'bus:7' }],
    } as unknown as TopologySummary;
    const end = endOfRun(
      run({ 'voltage|bus:7': [1, 0.97], 'angle|bus:7': [0, 0.2], 'p|gen:1-1': [40, 41] }),
      topology,
    );
    expect(end).toMatchObject({
      run_id: 'r1',
      engine: 'veragrid',
      bus_voltages: { North: 0.97 },
      bus_angles: { North: 0.2 },
    });
  });

  it('is nothing for a run that recorded no bus voltage', () => {
    expect(endOfRun(run({ 'rotor_speed|gen:1-1': [1, 1] }), null)).toBeNull();
  });
});
