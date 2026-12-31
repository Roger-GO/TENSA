/**
 * A result is old while the case is another than the one it was made on, and no longer: an
 * undo that brings that case back, and a redo that does, make it current again. Nothing that
 * only looks like the same case does.
 */
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { parseWorkspacePath } from '@/api/types';
import type { RunAnalysisRequest, RunAnalysisResponse } from '@/api/analysisTypes';
import { staleResultsText } from '@/lib/staleWording';
import { useAnalysesStore } from '@/store/analyses';
import { useCaseStore } from '@/store/case';
import { useEditJournalStore, type JournalOp } from '@/store/editJournal';
import { useStaleResultsStore } from '@/store/staleResults';

const edit = (idx: string, ...params: string[]): JournalOp => ({
  op: 'edit',
  model: idx.startsWith('PQ') ? 'PQ' : 'Bus',
  idx,
  params: Object.fromEntries(params.map((name) => [name, 1])),
});
const did = (...ops: JournalOp[]) => {
  for (const op of ops) useEditJournalStore.getState().record(op);
};
const ran = () => useStaleResultsStore.getState().markFresh('pflow');
const isOld = () => useStaleResultsStore.getState().stale.has('pflow');
const says = () => {
  const { madeOn, changes } = useStaleResultsStore.getState();
  return staleResultsText(madeOn.pflow, changes).replace('Results of the case before ', '');
};
const UNDO: JournalOp = { op: 'undo' };
const REDO: JournalOp = { op: 'redo' };

beforeEach(() => {
  useCaseStore.setState({
    selection: { primaryPath: parseWorkspacePath('ieee14.xlsx'), addfiles: [] },
  });
  useEditJournalStore.getState().reset();
});
afterEach(() => {
  useCaseStore.setState({ selection: null });
  useEditJournalStore.getState().reset();
  useAnalysesStore.getState().clear();
});

describe('which results are old', () => {
  it('is current again once Undo has brought back the case it was made on', () => {
    did(edit('PQ_1', 'p0'));
    ran();
    did(edit('PQ_1', 'p0'), edit('4', 'Vn'));
    expect(isOld()).toBe(true);
    did(UNDO);
    expect(isOld()).toBe(true);
    did(UNDO);
    expect(isOld()).toBe(false);
    // One further back is a case the result is not of.
    did(UNDO);
    expect(isOld()).toBe(true);
    did(REDO);
    expect(isOld()).toBe(false);
    did(REDO);
    expect(isOld()).toBe(true);
  });

  it('is old after another edit in the place of the one that was taken back', () => {
    did(edit('PQ_1', 'p0'));
    ran();
    did(UNDO, edit('PQ_1', 'p0'));
    expect(isOld()).toBe(true);
  });

  it('is old after the file was read again, though nothing had been changed', () => {
    ran();
    did({ op: 'reload' });
    expect(isOld()).toBe(true);
    expect(says()).toBe('your last change');
  });

  it('takes a system without a file, built again with its edits, for the one it is', () => {
    useCaseStore.setState({ selection: { primaryPath: null, addfiles: [], blank: true } });
    did(edit('4', 'Vn'));
    ran();
    did({ op: 'reload' });
    expect(isOld()).toBe(false);
  });

  it('keeps apart what Undo takes back and what was placed on the case', () => {
    did(edit('PQ_1', 'p0'));
    ran();
    useEditJournalStore.getState().markOpaque();
    // Undo takes back the edit and leaves the placement: neither case is the one of the run.
    did(UNDO);
    expect(isOld()).toBe(true);
    did(REDO);
    expect(isOld()).toBe(true);
  });

  it('does not take a system that was replaced for the one before it', () => {
    ran();
    useEditJournalStore.getState().markReplaced();
    expect(isOld()).toBe(true);
    did(UNDO);
    expect(isOld()).toBe(true);
  });

  it('is old when a session that was built again lacks some of the edits', () => {
    did(edit('PQ_1', 'p0'), edit('4', 'Vn'));
    ran();
    useEditJournalStore.getState().truncateAfter(2);
    expect(isOld()).toBe(false);
    useEditJournalStore.getState().truncateAfter(1);
    expect(isOld()).toBe(true);
  });

  it('says the same of a run on chosen engines, by the case it began on', () => {
    const request = { routine: 'opf', engines: ['andes'] } as unknown as RunAnalysisRequest;
    const answer = { routine: 'opf', outcomes: [], comparisons: [] } as RunAnalysisResponse;
    const stale = () => useAnalysesStore.getState().runs.opf?.stale;
    const id = useAnalysesStore.getState().begin(request, 's');
    did(edit('PQ_1', 'p0'));
    useAnalysesStore.getState().end(id, request, answer);
    expect(stale()).toBe(true);
    did(UNDO);
    expect(stale()).toBe(false);
    did(REDO);
    expect(stale()).toBe(true);
  });
});

describe('what is said over an old result', () => {
  it.each<[JournalOp, string]>([
    [edit('PQ_1', 'p0'), 'you changed p0 of PQ_1'],
    [edit('4', 'vmax', 'vmin'), 'you changed vmax and vmin of Bus 4'],
    [edit('PQ_1', 'a', 'b', 'c', 'd'), 'you changed 4 values of PQ_1'],
    [{ op: 'add', model: 'Bus', params: { idx: 9 } }, 'you added Bus 9'],
    [{ op: 'add', model: 'PQ', params: {} }, 'you added a PQ'],
    [{ op: 'delete', model: 'Line', idx: 'Line_3' }, 'you deleted Line_3'],
    [{ op: 'fill', values: { 'bus:4': { vmax: 1.1 } } }, 'you filled in vmax of bus:4'],
    [
      { op: 'fill', values: { 'bus:4': { vmax: 1.1 }, 'bus:5': { vmax: 1.1 } } },
      'you filled in values of 2 elements',
    ],
  ])('names the change when it was one: %j', (op, words) => {
    ran();
    did(op);
    expect(says()).toBe(words);
  });

  it('counts several, and names the one that was taken back', () => {
    did(edit('PQ_1', 'p0'));
    ran();
    did(edit('4', 'Vn'), edit('5', 'Vn'), edit('6', 'Vn'));
    expect(says()).toBe('your last 3 changes');
    did(UNDO, UNDO);
    expect(says()).toBe('you changed Vn of Bus 4');
    did(UNDO, UNDO);
    expect(says()).toBe('you took back the change of p0 of PQ_1');
    // Neither case comes before the other.
    did(edit('4', 'Vn'));
    expect(says()).toBe('your last changes');
  });
});
