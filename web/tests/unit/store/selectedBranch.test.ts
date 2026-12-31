/**
 * A branch is selected as what the topology lists it as. A transformer is one by the
 * server's rule, so an add, an edit of its tap, an undo or a redo can put it in the other
 * list with its idx kept, and Properties would then look for it where it is not.
 */
import { afterEach, describe, expect, it } from 'vitest';
import type { TopologyEntry, TopologySummary } from '@/api/types';
import { useCaseStore } from '@/store/case';

const branch = (idx: string): TopologyEntry => ({ idx, name: idx, kind: 'Line', params: {} });

const topology = (lines: string[], transformers: string[]): TopologySummary => ({
  state: 'pre-setup',
  buses: [],
  lines: lines.map(branch),
  transformers: transformers.map(branch),
  generators: [],
  loads: [],
  shunts: [],
});

const store = () => useCaseStore.getState();

afterEach(() => useCaseStore.setState({ topology: null, selectedElement: null }));

describe('the selected branch', () => {
  it('follows the topology from one list to the other, and back', () => {
    store().setSelectedElement({ kind: 'line', idx: 'T1' });
    store().setTopology(topology(['L1'], ['T1']));
    expect(store().selectedElement).toEqual({ kind: 'transformer', idx: 'T1' });
    store().setTopology(topology(['L1', 'T1'], []));
    expect(store().selectedElement).toEqual({ kind: 'line', idx: 'T1' });
  });

  it('comes back as the transformer it is when a redo adds it again', () => {
    store().setTopology(topology([], ['T1']));
    store().setSelectedElement({ kind: 'line', idx: 'T1' });
    expect(store().selectedElement?.kind).toBe('transformer');
    store().setTopology(topology([], []));
    expect(store().selectedElement).toEqual({ kind: 'transformer', idx: 'T1' });
    store().setTopology(topology([], ['T1']));
    expect(store().selectedElement).toEqual({ kind: 'transformer', idx: 'T1' });
  });

  it('leaves every other selection alone', () => {
    const load = { kind: 'load', idx: 'T1' } as const;
    store().setTopology(topology([], ['T1']));
    store().setSelectedElement(load);
    expect(store().selectedElement).toBe(load);
  });
});
