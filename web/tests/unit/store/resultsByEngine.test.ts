/** The results several engines have of one case: which is shown, and which are kept beside it. */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { EigResult, PflowResult } from '@/api/types';
import { useAnalyzeStore } from '@/store/analyze';
import { usePflowStore } from '@/store/pflow';
import { useStaleResultsStore } from '@/store/staleResults';

const flow = (engine: string, over: Partial<PflowResult> = {}) =>
  ({
    engine,
    run_id: `pf-${engine}`,
    converged: true,
    iterations: 3,
    mismatch: 0,
    bus_voltages: {},
    bus_angles: {},
    summary: {},
    ...over,
  }) as unknown as PflowResult;

const modes = (engine: string) =>
  ({ engine, mode_count: 4, eigenvalues: [] }) as unknown as EigResult;

/** As an edit leaves it: the results on the page are of the case before it. */
const makeStale = (routine: 'pflow' | 'eig') =>
  useStaleResultsStore.setState({ stale: new Set([routine]) });

beforeEach(() => {
  usePflowStore.getState().clearPflow();
  useAnalyzeStore.getState().clearEigResult();
  useStaleResultsStore.setState({ stale: new Set() });
});

describe('the power flows of several engines', () => {
  it('shows the last one and puts another back when it is picked', () => {
    const { setLastRun, keep, show } = usePflowStore.getState();
    const [andes, pandapower] = [flow('andes'), flow('pandapower')];
    setLastRun(andes);
    keep(pandapower);
    expect(usePflowStore.getState().lastRun).toBe(andes);
    show('pandapower');
    expect(usePflowStore.getState().lastRun).toBe(pandapower);
    expect(usePflowStore.getState().lastSolved).toBe(pandapower);
    show('veragrid');
    expect(usePflowStore.getState().lastRun).toBe(pandapower);
  });

  it('drops the one of an engine whose next run did not converge', () => {
    const { setLastRun } = usePflowStore.getState();
    setLastRun(flow('andes'));
    setLastRun(flow('andes', { converged: false, summary: null }));
    expect(usePflowStore.getState().byEngine).toEqual({});
  });

  it('does not take the end of a time-domain run for a power flow', () => {
    usePflowStore.getState().setLastRun(flow('andes', { summary: null }));
    expect(usePflowStore.getState().byEngine).toEqual({});
  });

  it('keeps none of another case beside a new one', () => {
    usePflowStore.getState().setLastRun(flow('andes'));
    makeStale('pflow');
    usePflowStore.getState().setLastRun(flow('pandapower'));
    expect(Object.keys(usePflowStore.getState().byEngine)).toEqual(['pandapower']);
  });
});

describe('the modes of several engines', () => {
  it('lets go of the picked mode when those of another engine are shown', () => {
    const { setEigResult, keepEig, showEig, setSelectedModeId } = useAnalyzeStore.getState();
    setEigResult(modes('andes'));
    keepEig(modes('veragrid'));
    setSelectedModeId(2);
    showEig('veragrid');
    expect(useAnalyzeStore.getState().eigResult?.engine).toBe('veragrid');
    expect(useAnalyzeStore.getState().selectedModeId).toBeNull();
  });

  it('keeps none of another case beside a new one', () => {
    useAnalyzeStore.getState().setEigResult(modes('andes'));
    makeStale('eig');
    useAnalyzeStore.getState().setEigResult(modes('veragrid'));
    expect(Object.keys(useAnalyzeStore.getState().eigByEngine)).toEqual(['veragrid']);
  });
});

describe('a result that is shown again', () => {
  it('is as old as it was', async () => {
    const { wireStoreCascade } = await import('@/store');
    wireStoreCascade();
    usePflowStore.getState().setLastRun(flow('andes'));
    usePflowStore.getState().keep(flow('pandapower'));
    const fresh = vi.fn();
    makeStale('pflow');
    const stop = useStaleResultsStore.subscribe(fresh);
    usePflowStore.getState().show('pandapower');
    stop();
    expect(fresh).not.toHaveBeenCalled();
    expect(useStaleResultsStore.getState().stale.has('pflow')).toBe(true);
  });
});
