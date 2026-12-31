/**
 * The disturbances slice: adding, changing and removing, what is saved and what is not, the
 * order they are listed in, and what a deleted element does to the ones that act on it.
 */
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import {
  __setUuidFactoryForTests,
  deletedElementKey,
  disturbancesActingOn,
  sortedDisturbances,
  useDisturbanceStore,
} from '@/store/disturbance';
import type { DisturbanceSpec } from '@/api/types';
import { blankFault, blankTrip, disturbedCase } from '@/lib/disturbances';

const trip = (target: string, t: number): DisturbanceSpec => ({ kind: 'branch_trip', target, t });

let counter = 0;
function reset() {
  counter = 0;
  __setUuidFactoryForTests(() => `id-${++counter}`);
  useDisturbanceStore.setState({
    disturbances: [],
    removedWith: {},
    dirty: false,
    committed: false,
  });
}

beforeEach(reset);
afterEach(() => {
  __setUuidFactoryForTests(null);
});

describe('disturbance store — happy paths', () => {
  it('addDisturbance appends, sets dirty=true, committed=false', () => {
    const created = useDisturbanceStore.getState().addDisturbance(blankFault());
    const state = useDisturbanceStore.getState();
    expect(state.disturbances).toHaveLength(1);
    expect(state.disturbances[0]?.id).toBe(created.id);
    expect(state.disturbances[0]?.id).toBe('id-1');
    expect(state.dirty).toBe(true);
    expect(state.committed).toBe(false);
  });

  it('updateDisturbance preserves id and replaces spec', () => {
    const created = useDisturbanceStore.getState().addDisturbance(blankFault());
    const next = blankFault('bus:5');
    useDisturbanceStore.getState().updateDisturbance(created.id, next);
    const state = useDisturbanceStore.getState();
    expect(state.disturbances).toHaveLength(1);
    expect(state.disturbances[0]?.id).toBe(created.id);
    expect(state.disturbances[0]?.spec).toBe(next);
  });

  it('removeDisturbance drops the entry; dirty stays true', () => {
    const a = useDisturbanceStore.getState().addDisturbance(blankFault());
    const b = useDisturbanceStore.getState().addDisturbance(blankTrip());
    useDisturbanceStore.getState().removeDisturbance(a.id);
    const state = useDisturbanceStore.getState();
    expect(state.disturbances).toHaveLength(1);
    expect(state.disturbances[0]?.id).toBe(b.id);
    expect(state.dirty).toBe(true);
  });

  it('removeDisturbance with unknown id is a no-op', () => {
    useDisturbanceStore.getState().addDisturbance(blankFault());
    useDisturbanceStore.getState().markCommitted();
    useDisturbanceStore.getState().removeDisturbance('does-not-exist');
    const state = useDisturbanceStore.getState();
    expect(state.disturbances).toHaveLength(1);
    // Dirty stays as it was (false after markCommitted) — defensive no-op.
    expect(state.dirty).toBe(false);
    expect(state.committed).toBe(true);
  });

  it('updateDisturbance with unknown id is a no-op', () => {
    useDisturbanceStore.getState().addDisturbance(blankFault());
    useDisturbanceStore.getState().markCommitted();
    useDisturbanceStore.getState().updateDisturbance('does-not-exist', blankTrip());
    expect(useDisturbanceStore.getState().dirty).toBe(false);
    expect(useDisturbanceStore.getState().committed).toBe(true);
  });

  it('clearDisturbances empties the list and resets flags', () => {
    useDisturbanceStore.getState().addDisturbance(blankFault());
    useDisturbanceStore.getState().clearDisturbances();
    const state = useDisturbanceStore.getState();
    expect(state.disturbances).toHaveLength(0);
    expect(state.dirty).toBe(false);
    expect(state.committed).toBe(false);
  });

  it('markCommitted flips dirty=false, committed=true', () => {
    useDisturbanceStore.getState().addDisturbance(blankFault());
    useDisturbanceStore.getState().markCommitted();
    const state = useDisturbanceStore.getState();
    expect(state.dirty).toBe(false);
    expect(state.committed).toBe(true);
  });

  it('subsequent edit after commit re-flips dirty=true', () => {
    const created = useDisturbanceStore.getState().addDisturbance(blankFault());
    useDisturbanceStore.getState().markCommitted();
    expect(useDisturbanceStore.getState().dirty).toBe(false);
    expect(useDisturbanceStore.getState().committed).toBe(true);

    const next = blankFault('bus:9');
    useDisturbanceStore.getState().updateDisturbance(created.id, next);
    const state = useDisturbanceStore.getState();
    expect(state.dirty).toBe(true);
    expect(state.committed).toBe(false);
  });

  it('markDirty bumps dirty without touching committed', () => {
    useDisturbanceStore.getState().addDisturbance(blankFault());
    useDisturbanceStore.getState().markCommitted();
    useDisturbanceStore.getState().markDirty();
    const state = useDisturbanceStore.getState();
    expect(state.dirty).toBe(true);
    // markDirty does NOT clear committed — Unit 7 needs the prior-commit
    // signal even after a partial-failure retry.
    expect(state.committed).toBe(true);
  });
});

describe('sortedDisturbances — time order with insertion-order tie-break', () => {
  it('sorts by the time each starts at', () => {
    const a = useDisturbanceStore.getState().addDisturbance(trip('branch:1-2-1', 5));
    const b = useDisturbanceStore.getState().addDisturbance(blankFault());
    const c = useDisturbanceStore.getState().addDisturbance(trip('branch:1-2-2', 2.5));
    const sorted = sortedDisturbances(useDisturbanceStore.getState().disturbances);
    expect(sorted.map((d) => d.id)).toEqual([b.id, c.id, a.id]);
  });

  it('preserves insertion order on ties', () => {
    const first = useDisturbanceStore.getState().addDisturbance(blankFault());
    const second = useDisturbanceStore.getState().addDisturbance(blankTrip());
    const third = useDisturbanceStore.getState().addDisturbance(blankTrip('branch:1-2-2'));
    const sorted = sortedDisturbances(useDisturbanceStore.getState().disturbances);
    expect(sorted.map((d) => d.id)).toEqual([first.id, second.id, third.id]);
  });
});

describe('disturbances and a deleted element', () => {
  const fault = (bus: string) => blankFault(`bus:${bus}`);
  const store = () => useDisturbanceStore.getState();

  it('finds the disturbances on any of the devices, in list order', () => {
    const about = disturbedCase({
      state: 'pre-setup',
      buses: [{ idx: 3, name: '3', kind: 'Bus', key: 'bus:3', params: {} }],
      lines: [{ idx: 'L1', name: 'L1', kind: 'Line', key: 'branch:1-2-1', params: {} }],
      transformers: [],
      generators: [],
      loads: [],
    });
    const a = store().addDisturbance(fault('3'));
    store().addDisturbance(fault('5'));
    const c = store().addDisturbance(blankTrip('branch:1-2-1'));
    const found = disturbancesActingOn(
      store().disturbances,
      [
        { model: 'Line', idx: 'L1' },
        { model: 'Bus', idx: 3 },
      ],
      about,
    );
    expect(found).toEqual([a, c]);
    expect(disturbancesActingOn(store().disturbances, [], about)).toEqual([]);
  });

  it('removeWith takes them off as an uncommitted change and remembers them by the element', () => {
    const a = store().addDisturbance(fault('3'));
    const b = store().addDisturbance(fault('5'));
    const c = store().addDisturbance(blankTrip('branch:1-2-1'));
    store().markCommitted();
    const key = deletedElementKey('Bus', 3);

    store().removeWith(key, [a.id, c.id]);

    expect(store().disturbances).toEqual([b]);
    expect(store().dirty).toBe(true);
    expect(store().committed).toBe(false);
    expect(store().removedWith[key]?.map((r) => r.disturbance.id)).toEqual([a.id, c.id]);
  });

  it('removeWith with nothing to take leaves the list, and what it holds as committed, alone', () => {
    store().addDisturbance(fault('5'));
    store().markCommitted();
    const before = store();

    store().removeWith(deletedElementKey('Bus', 3), []);

    expect(store().disturbances).toBe(before.disturbances);
    expect(store().committed).toBe(true);
    expect(store().removedWith).toEqual({});
  });

  it('a later delete of the same element that takes nothing forgets what the first took', () => {
    const a = store().addDisturbance(fault('3'));
    const key = deletedElementKey('Bus', 3);
    store().removeWith(key, [a.id]);
    store().restoreWith(key);
    // The element is back, and the user takes the fault off the list by hand.
    store().removeDisturbance(a.id);
    store().markCommitted();

    store().removeWith(key, []);

    // An undo of the second delete has nothing of the first to bring back.
    expect(store().removedWith).toEqual({});
    expect(store().restoreWith(key)).toBe(0);
    expect(store().disturbances).toEqual([]);
    expect(store().committed).toBe(true);
  });

  it('restoreWith puts them back where they stood, and removeAgainWith takes them off again', () => {
    const a = store().addDisturbance(fault('3'));
    const b = store().addDisturbance(fault('5'));
    const c = store().addDisturbance(blankTrip('branch:1-2-1'));
    const key = deletedElementKey('Bus', '3');
    store().removeWith(key, [a.id, c.id]);
    // The timeline goes on being edited while the element is gone.
    const d = store().addDisturbance(fault('7'));

    expect(store().restoreWith(key)).toBe(2);
    expect(store().disturbances).toEqual([a, b, c, d]);
    // Restoring twice does not double them.
    expect(store().restoreWith(key)).toBe(0);
    expect(store().disturbances).toHaveLength(4);

    expect(store().removeAgainWith(key)).toBe(2);
    expect(store().disturbances).toEqual([b, d]);
    expect(store().removeAgainWith(key)).toBe(0);
  });

  it('removeAgainWith also takes the ones named to it, and remembers them for the next undo', () => {
    const a = store().addDisturbance(fault('3'));
    const b = store().addDisturbance(fault('5'));
    const key = deletedElementKey('Bus', 3);
    store().removeWith(key, [a.id]);
    store().restoreWith(key);
    // Put on the timeline after the undo, on the element that is back.
    const late = store().addDisturbance(blankFault('bus:3'));
    store().markCommitted();

    expect(store().removeAgainWith(key, [late.id])).toBe(2);

    expect(store().disturbances).toEqual([b]);
    expect(store().committed).toBe(false);
    expect(store().removedWith[key]?.map((r) => r.disturbance.id)).toEqual([a.id, late.id]);
    // The undo after it brings both back, each where it stood.
    expect(store().restoreWith(key)).toBe(2);
    expect(store().disturbances).toEqual([a, b, late]);
  });

  it('removeAgainWith forgets one taken off by hand while the element was back', () => {
    const a = store().addDisturbance(fault('3'));
    const b = store().addDisturbance(blankFault('bus:3'));
    const key = deletedElementKey('Bus', 3);
    store().removeWith(key, [a.id, b.id]);
    store().restoreWith(key);
    store().removeDisturbance(a.id);

    expect(store().removeAgainWith(key)).toBe(1);

    // The undo after the redo brings back what the redo took, not the first delete's.
    expect(store().restoreWith(key)).toBe(1);
    expect(store().disturbances).toEqual([b]);
  });

  it('removeAgainWith remembers the ones named to it for an element nothing went with before', () => {
    const b = store().addDisturbance(fault('5'));
    const key = deletedElementKey('Bus', 3);
    const late = store().addDisturbance(fault('3'));

    expect(store().removeAgainWith(key, [late.id, 'not-on-the-list'])).toBe(1);

    expect(store().disturbances).toEqual([b]);
    expect(store().restoreWith(key)).toBe(1);
    expect(store().disturbances).toEqual([b, late]);
  });

  it('an element nothing was removed with restores nothing', () => {
    store().addDisturbance(fault('5'));
    expect(store().restoreWith(deletedElementKey('Bus', 9))).toBe(0);
    expect(store().removeAgainWith(deletedElementKey('Bus', 9))).toBe(0);
    expect(store().disturbances).toHaveLength(1);
  });

  it('a number and its text name the same deleted element', () => {
    // The request carries the idx as text; the undo step may carry a number.
    expect(deletedElementKey('Bus', 3)).toBe(deletedElementKey('Bus', '3'));
    expect(deletedElementKey('Bus', 3)).not.toBe(deletedElementKey('PV', 3));
  });

  it('clearDisturbances forgets what was removed with deleted elements', () => {
    const a = store().addDisturbance(fault('3'));
    const key = deletedElementKey('Bus', 3);
    store().removeWith(key, [a.id]);

    store().clearDisturbances();

    expect(store().removedWith).toEqual({});
    expect(store().restoreWith(key)).toBe(0);
  });
});
