/**
 * What a run left in the session is taken back before the next one, and before the
 * system is saved: the disturbances posted for it, which a second post would double, and
 * the state it ended in. Every edit stays. What a snapshot restore brought along goes on
 * the page's list first, so nothing is lost with it.
 *
 * And the topology is read again where the session was busy, or the page would go on
 * with the values from before a change that was taken.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { MockInstance } from 'vitest';
import { act, renderHook, waitFor } from '@testing-library/react';
import { QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import {
  makeQueryClient,
  useRestoreSnapshot,
  useSaveCase,
  useStartAfresh,
  useTopology,
} from '@/api/queries';
import { parseSessionId, parseWorkspacePath } from '@/api/types';
import type { DisturbanceSpec, TopologySummary } from '@/api/types';
import { __resetCascadeForTests } from '@/store';
import { useAnalyzeStore } from '@/store/analyze';
import { useCaseStore } from '@/store/case';
import { blankFaultSpec, useDisturbanceStore } from '@/store/disturbance';
import { useEditJournalStore } from '@/store/editJournal';
import { useSessionStore } from '@/store/session';
import { useStaleResultsStore } from '@/store/staleResults';

const SESSION = parseSessionId('sess-1');
const BASE = '/api/sessions/sess-1';
const FAULT: DisturbanceSpec = { ...blankFaultSpec(), bus_idx: 7 };
const OTHER: DisturbanceSpec = { ...blankFaultSpec(), bus_idx: 9, tf: 2, tc: 2.1 };

function topology(more: Partial<TopologySummary> = {}): TopologySummary {
  return {
    state: 'pre-setup',
    buses: [],
    lines: [],
    transformers: [],
    generators: [],
    loads: [],
    shunts: [],
    ...more,
  };
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

const busy = () =>
  json(
    {
      title: 'Conflict',
      status: 409,
      detail: 'session is busy',
      recovery: { kind: 'wait-for-job', label: 'Wait' },
    },
    409,
  );

describe('taking back what a run left', () => {
  let fetchSpy: MockInstance<typeof fetch>;
  let calls: string[];
  let held: DisturbanceSpec[];
  /** How many of the next requests are refused because the session is busy. */
  let refusals: number;

  function hook<T>(use: () => T) {
    const client = makeQueryClient();
    function Wrapper({ children }: { children: ReactNode }) {
      return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
    }
    return renderHook(use, { wrapper: Wrapper });
  }

  const listed = () => useDisturbanceStore.getState().disturbances.map((d) => d.spec);

  beforeEach(() => {
    __resetCascadeForTests();
    calls = [];
    held = [];
    refusals = 0;
    useSessionStore.setState({ sessionId: SESSION });
    useCaseStore.setState({
      selection: { primaryPath: parseWorkspacePath('ieee14.xlsx'), addfiles: [] },
      topology: topology(),
    });
    fetchSpy = vi
      .spyOn(globalThis as unknown as { fetch: typeof fetch }, 'fetch')
      .mockImplementation(async (input, init) => {
        const key = `${init?.method ?? 'GET'} ${String(input).replace(BASE, '')}`;
        calls.push(key);
        if (refusals > 0) {
          refusals -= 1;
          return busy();
        }
        if (key === 'GET /disturbances') return json({ disturbances: held });
        if (key.startsWith('POST /reload')) {
          held = [];
          return json(topology());
        }
        if (key === 'GET /topology') return json(topology({ state: 'committed' }));
        if (key.startsWith('POST /snapshot/restore')) {
          return json({
            used_dill: false,
            fallback_reason: null,
            disturbances_replayed: held.length,
            metadata: { has_layout: false },
            layout: null,
          });
        }
        if (key === 'POST /save') return json({ filename: 'copy.xlsx', bytes_written: 1 }, 201);
        return json({});
      });
  });

  afterEach(() => {
    fetchSpy.mockRestore();
    useSessionStore.setState({ sessionId: null });
    useCaseStore.setState({ selection: null, topology: null });
    __resetCascadeForTests();
  });

  it('asks for nothing before the first run', async () => {
    const { result } = hook(() => useStartAfresh());
    await act(() => result.current.mutateAsync(SESSION));
    expect(calls).toEqual([]);
  });

  it.each<[string, () => void]>([
    ['disturbances were posted before', () => useDisturbanceStore.getState().setLeftovers(true)],
    [
      'the case holds the state of a run',
      () => useCaseStore.setState({ topology: topology({ state: 'committed' }) }),
    ],
  ])('reads the case again with its edits kept where %s', async (_when, seed) => {
    seed();
    useEditJournalStore
      .getState()
      .record({ op: 'edit', model: 'PQ', idx: 'PQ_1', params: { p0: 1 } });
    useAnalyzeStore.getState().setSeMeasurementsCount(12);
    useStaleResultsStore.setState({ stale: new Set() });
    const entries = useEditJournalStore.getState().entries;

    const { result } = hook(() => useStartAfresh());
    await act(() => result.current.mutateAsync(SESSION));

    expect(calls).toEqual(['POST /reload?keep_edits=true']);
    expect(useDisturbanceStore.getState().leftovers).toBe(false);
    // It is the same case: no edit is lost, and no result became one of another case.
    expect(useEditJournalStore.getState().entries).toEqual(entries);
    expect(useStaleResultsStore.getState().stale.size).toBe(0);
    // The measurements were of the system before.
    expect(useAnalyzeStore.getState().seMeasurementsCount).toBeNull();
    expect(useAnalyzeStore.getState().seMeasurementsDropped).toBe('run');
  });

  it('asks again while a read holds the session', async () => {
    useDisturbanceStore.getState().setLeftovers(true);
    refusals = 2;
    const { result } = hook(() => useStartAfresh());
    await act(() => result.current.mutateAsync(SESSION));
    expect(calls).toEqual(Array(3).fill('POST /reload?keep_edits=true'));
  });

  it('puts the disturbances a snapshot brought on the list, each once, and keeps them through the next run', async () => {
    useDisturbanceStore.getState().addDisturbance(FAULT);
    held = [{ ...FAULT, bus_idx: '7' } as DisturbanceSpec, OTHER];
    const { result } = hook(() => ({ restore: useRestoreSnapshot(), afresh: useStartAfresh() }));
    await act(() => result.current.restore.mutateAsync({ sessionId: SESSION, name: 'a' }));
    await waitFor(() => expect(listed()).toEqual([FAULT, OTHER]));

    // The session holds them already: the next run takes them off and posts the list.
    calls = [];
    await act(() => result.current.afresh.mutateAsync(SESSION));
    expect(calls).toEqual(['POST /reload?keep_edits=true']);
    expect(held).toEqual([]);
    expect(listed()).toEqual([FAULT, OTHER]);
  });

  it('reads what a snapshot brought before the next run where that failed after the restore', async () => {
    held = [OTHER];
    useCaseStore.setState({
      topology: topology({ events: [{ source: 'restored' }] as unknown as never }),
    });
    useDisturbanceStore.setState({ leftovers: true, adopted: false });
    const { result } = hook(() => useStartAfresh());
    await act(() => result.current.mutateAsync(SESSION));
    expect(calls).toEqual(['GET /disturbances', 'POST /reload?keep_edits=true']);
    expect(listed()).toEqual([OTHER]);
  });

  describe('a save', () => {
    const save = async () => {
      const { result } = hook(() => useSaveCase());
      await act(() =>
        result.current.mutateAsync({
          sessionId: SESSION,
          body: { filename: 'copy.xlsx', format: 'xlsx', overwrite: false },
        }),
      );
    };

    it('takes the disturbances of a run off the system first, and keeps them on the list', async () => {
      useDisturbanceStore.getState().addDisturbance(FAULT);
      useDisturbanceStore.getState().setLeftovers(true);
      held = [FAULT];
      await save();
      expect(calls.slice(0, 3)).toEqual([
        'GET /disturbances',
        'POST /reload?keep_edits=true',
        'POST /save',
      ]);
      expect(listed()).toEqual([FAULT]);
    });

    it('leaves the state of a run that had no disturbance alone', async () => {
      useDisturbanceStore.getState().setLeftovers(true);
      await save();
      expect(calls.slice(0, 2)).toEqual(['GET /disturbances', 'POST /save']);
    });

    it('asks for nothing else where nothing was run', async () => {
      await save();
      expect(calls[0]).toBe('POST /save');
    });
  });

  it('reads the topology again where the session was busy', async () => {
    refusals = 3;
    const { result } = hook(() => useTopology(SESSION));
    await waitFor(() => expect(result.current.data?.state).toBe('committed'), { timeout: 5_000 });
    expect(calls).toEqual(Array(4).fill('GET /topology'));
  });
});
