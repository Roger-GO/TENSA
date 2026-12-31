/**
 * The disturbances scheduled for the next time-domain run.
 *
 * They are those of a study document (``DisturbanceSpec``), which name an element by its key:
 * the same list acts in every engine. ``lib/disturbances`` has the words for them.
 *
 * Lifecycle:
 *
 * - Each disturbance carries a client-generated ``id`` (UUID v4 from the
 *   ``uuid`` package). The id stays stable across edits
 *   so React-list keys and timeline-marker refs survive a spec mutation.
 *   The server gives each an idx of its own; this id is the page's.
 * - ``dirty`` is true whenever the local list has unsynced changes
 *   relative to what the server last took. It flips to true on
 *   every add/update/remove, and back to false on ``markCommitted``.
 *   ``clearDisturbances`` is the "clean slate" path — it resets to empty
 *   AND clears ``dirty`` because there's nothing to commit anymore.
 * - ``committed`` tracks whether the current list (or the most recently
 *   committed prior shape) has been posted to the server. It's true
 *   immediately after a successful commit; the next add/update/remove
 *   flips it back to false (because the local list has diverged again).
 *
 * - Deleting an element takes the disturbances that act on it off the list
 *   (``removeWith``): committed, they would name a device that is gone, and
 *   the run would fail on it. They are remembered by the element deleted, so
 *   undoing the delete puts them back (``restoreWith``) and redoing it takes
 *   them off again (``removeAgainWith``), with any put on the list in between
 *   that act on what the delete takes.
 *
 * - A reload of the page keeps the list, as it keeps the edits: every change is
 *   written to the tab's ``sessionStorage``, and once the case is open again
 *   ``useReopenAfterReload`` puts it back (``restoreAfterReload``).
 *
 * - ``held``: the session holds disturbances, posted for a run before or brought
 *   by a snapshot. The next run takes them off before it posts the list
 *   (``useTakeOffDisturbances``), which would otherwise double them.
 *
 * - A snapshot restore and a bundle import bring disturbances of their own into
 *   the session. They are put on the list (``adopt``), so the user sees, edits
 *   and deletes them like the others, and a run that takes them off
 *   posts them again with the rest.
 *
 * Nothing is posted here. A run posts the list (``postDisturbances`` in
 * ``api/queries/heldDisturbances.ts``) and reports with ``markCommitted``.
 *
 * The list is in the order the disturbances were added. What is shown is in time order, and two
 * at one time in the order they were added (``sortedDisturbances``).
 */
import { create } from 'zustand';
import { v4 as uuidv4 } from 'uuid';
import type { DisturbanceSpec } from '@/api/types';
import {
  actsOn,
  disturbanceTime,
  sameDisturbance,
  type DeviceRef,
  type DisturbedCase,
} from '@/lib/disturbances';

/** One disturbance of the list. */
export interface DisturbanceLocal {
  /** Client-generated UUID v4. Stable across spec edits. */
  id: string;
  spec: DisturbanceSpec;
}

/** The disturbances of ``list`` that act on one of ``devices``, in list order. */
export function disturbancesActingOn(
  list: readonly DisturbanceLocal[],
  devices: readonly DeviceRef[],
  /** The case that still has the devices. */
  about: DisturbedCase,
): DisturbanceLocal[] {
  return list.filter((d) => devices.some((device) => actsOn(d.spec, device, about)));
}

/** The key ``removeWith`` and its two counterparts remember a deleted element by. */
export function deletedElementKey(model: string, idx: string | number): string {
  return `${model} ${String(idx)}`;
}

export interface DisturbanceState {
  /** Current local disturbance list, in insertion order. */
  disturbances: DisturbanceLocal[];
  /**
   * The disturbances a delete took off the list, by the element deleted
   * (``deletedElementKey``), each with the place it had in the list.
   */
  removedWith: Record<string, { index: number; disturbance: DisturbanceLocal }[]>;
  /** True when the local list has changes not posted to the server yet. */
  dirty: boolean;
  /** True when the current list (or a superset thereof) was committed. */
  committed: boolean;
  /** True when the session holds disturbances: those of a run before, or of a snapshot. */
  held: boolean;
  /** True once the disturbances a snapshot or a bundle brought are on the list. */
  adopted: boolean;

  /**
   * Append a new disturbance (with a freshly-generated id). The newly-
   * added disturbance is appended; sorting for display is the consumer's
   * responsibility.
   */
  addDisturbance: (spec: DisturbanceSpec) => DisturbanceLocal;

  /**
   * Replace an existing disturbance's spec by id. Preserves the id; if
   * the id is unknown, no-op (defensive — protects against late-arriving
   * dialog saves after a delete).
   */
  updateDisturbance: (id: string, spec: DisturbanceSpec) => void;

  /**
   * Put disturbances the session holds on the list, those that are not on it.
   */
  adopt: (specs: readonly DisturbanceSpec[]) => void;

  /** Note that the session holds disturbances, or that it holds none any more. */
  setHeld: (held: boolean) => void;

  /** Drop one disturbance by id. */
  removeDisturbance: (id: string) => void;

  /** Drop everything. Resets dirty AND committed (clean slate). */
  clearDisturbances: () => void;

  /**
   * Take the disturbances with these ``ids`` off the list because the element
   * ``key`` names was deleted, and remember them under it, in place of what an
   * earlier delete of that element was remembered to have taken.
   */
  removeWith: (key: string, ids: readonly string[]) => void;

  /**
   * Put back what ``removeWith`` took off for ``key`` (the delete was undone).
   * Returns how many came back. They stay remembered, for a redo.
   */
  restoreWith: (key: string) => number;

  /**
   * Take off again what ``restoreWith`` put back for ``key`` (the delete was
   * redone), and with them the disturbances with the ids in ``also``: the ones
   * put on the list since the undo that act on what the delete takes. What
   * goes is what is remembered from then on, so the next undo puts back those
   * and no other. Returns how many went.
   */
  removeAgainWith: (key: string, also?: readonly string[]) => number;

  /** Put back the list a reload of the page interrupted. Returns how many came back. */
  restoreAfterReload: () => number;

  /** Mark the current list as committed (the server took it). */
  markCommitted: () => void;

  /**
   * Force the dirty flag. Used if posting it fails partway
   * through and the local list needs to be flagged dirty again so the UI
   * doesn't show "all synced".
   */
  markDirty: () => void;
}

/**
 * Indirection over ``uuid.v4()`` so tests can assert on deterministic
 * ids without ``vi.mock``-ing the entire ``uuid`` module (which would
 * affect every other slice that reads it). Default delegates to
 * ``uuid.v4``.
 */
let uuidFactory: () => string = () => uuidv4();

function generateId(): string {
  return uuidFactory();
}

/**
 * Test-only helper: override the UUID factory so test cases can assert on
 * deterministic ids. Pass ``null`` to restore real UUID generation.
 */
export function __setUuidFactoryForTests(fn: (() => string) | null): void {
  uuidFactory = fn ?? (() => uuidv4());
}

export const DISTURBANCES_STORAGE_KEY = 'tensa:disturbances-v2';

const KINDS: ReadonlySet<string | undefined> = new Set<DisturbanceSpec['kind']>([
  'bus_fault',
  'branch_trip',
  'branch_close',
  'gen_trip',
  'load_step',
  'setpoint',
  'set',
]);

type KeptDisturbances = Pick<DisturbanceState, 'disturbances' | 'removedWith'>;

function readKept(): KeptDisturbances | null {
  try {
    const raw = sessionStorage.getItem(DISTURBANCES_STORAGE_KEY);
    if (raw === null) return null;
    const { disturbances, removedWith } = JSON.parse(raw) as Partial<KeptDisturbances>;
    const whole = (d: Partial<DisturbanceLocal> | null) =>
      typeof d?.id === 'string' && KINDS.has(d.spec?.kind);
    if (!Array.isArray(disturbances) || !disturbances.every(whole)) return null;
    return { disturbances, removedWith: removedWith ?? {} };
  } catch {
    return null; // No storage, or something else under the key: nothing was kept.
  }
}

/** What the page had scheduled when it was reloaded, until the case is open again. */
let beforeReload = readKept();

/** Test-only helper: read the kept list again, as a page that starts does. */
export function __rereadDisturbancesForTests(): void {
  beforeReload = readKept();
}

export const useDisturbanceStore = create<DisturbanceState>((set, get) => ({
  disturbances: [],
  removedWith: {},
  dirty: false,
  committed: false,
  held: false,
  adopted: false,

  addDisturbance: (spec) => {
    const next: DisturbanceLocal = { id: generateId(), spec };
    set({
      disturbances: [...get().disturbances, next],
      dirty: true,
      committed: false,
    });
    return next;
  },

  updateDisturbance: (id, spec) => {
    const list = get().disturbances;
    let found = false;
    const updated = list.map((d) => {
      if (d.id !== id) return d;
      found = true;
      return { ...d, spec };
    });
    if (!found) return;
    set({
      disturbances: updated,
      dirty: true,
      committed: false,
    });
  },

  adopt: (specs) => {
    const list = get().disturbances;
    const added = specs
      .filter((spec) => !list.some((d) => sameDisturbance(d.spec, spec)))
      .map((spec) => ({ id: generateId(), spec }));
    set({
      ...(added.length === 0 ? {} : { disturbances: [...list, ...added] }),
      dirty: true,
      committed: false,
      held: true,
      adopted: true,
    });
  },

  // What was adopted is the session's own until they are taken off,
  // and from then on it is only on the list.
  setHeld: (held) => set(held ? { held } : { held, adopted: false }),

  removeDisturbance: (id) => {
    const list = get().disturbances;
    const next = list.filter((d) => d.id !== id);
    if (next.length === list.length) return;
    set({
      disturbances: next,
      dirty: true,
      committed: false,
    });
  },

  clearDisturbances: () => {
    set({
      disturbances: [],
      removedWith: {},
      dirty: false,
      committed: false,
      held: false,
      adopted: false,
    });
  },

  removeWith: (key, ids) => {
    const list = get().disturbances;
    const wanted = new Set(ids);
    const removed = list
      .map((disturbance, index) => ({ index, disturbance }))
      .filter(({ disturbance }) => wanted.has(disturbance.id));
    if (removed.length === 0) {
      // What an earlier delete of the same element took is not this one's to
      // put back: the list has held the element again since, without them.
      if (key in get().removedWith) {
        const { [key]: _earlier, ...others } = get().removedWith;
        set({ removedWith: others });
      }
      return;
    }
    set({
      disturbances: list.filter((d) => !wanted.has(d.id)),
      removedWith: { ...get().removedWith, [key]: removed },
      dirty: true,
      committed: false,
    });
  },

  restoreWith: (key) => {
    const remembered = get().removedWith[key];
    if (remembered === undefined) return 0;
    const next = [...get().disturbances];
    const present = new Set(next.map((d) => d.id));
    let restored = 0;
    // Lowest place first, so each lands where it stood among the ones before it.
    for (const { index, disturbance } of [...remembered].sort((a, b) => a.index - b.index)) {
      if (present.has(disturbance.id)) continue;
      next.splice(Math.min(index, next.length), 0, disturbance);
      restored += 1;
    }
    if (restored > 0) set({ disturbances: next, dirty: true, committed: false });
    return restored;
  },

  removeAgainWith: (key, also = []) => {
    const remembered = (get().removedWith[key] ?? []).map((r) => r.disturbance.id);
    const before = get().disturbances.length;
    // Remembered afresh, as the list stands now: one of them taken off by hand
    // since the undo is not the next undo's to put back.
    get().removeWith(key, [...remembered, ...also]);
    return before - get().disturbances.length;
  },

  restoreAfterReload: () => {
    const kept = beforeReload;
    beforeReload = null;
    if (kept === null) return 0;
    set({ ...kept, dirty: true, committed: false });
    return kept.disturbances.length;
  },

  markCommitted: () => {
    set({ dirty: false, committed: true });
  },

  markDirty: () => {
    set({ dirty: true });
  },
}));

useDisturbanceStore.subscribe((state, before) => {
  if (state.disturbances === before.disturbances && state.removedWith === before.removedWith) {
    return;
  }
  try {
    const { disturbances, removedWith } = state;
    if (disturbances.length === 0 && Object.keys(removedWith).length === 0) {
      sessionStorage.removeItem(DISTURBANCES_STORAGE_KEY);
    } else {
      sessionStorage.setItem(
        DISTURBANCES_STORAGE_KEY,
        JSON.stringify({ disturbances, removedWith }),
      );
    }
  } catch {
    // Storage unavailable or full: a reload of the page then loses the list.
  }
});

/**
 * Sort disturbances by (time ascending, insertion order). Pure helper —
 * the store's array is in insertion order; consumers that want display
 * order call this. Two at the exact same time keep the order they were added in.
 */
export function sortedDisturbances(list: DisturbanceLocal[]): DisturbanceLocal[] {
  // Tag with original index, sort stably by time, then drop the tag.
  return list
    .map((d, i) => ({ d, i }))
    .sort((a, b) => {
      const ta = disturbanceTime(a.d.spec);
      const tb = disturbanceTime(b.d.spec);
      if (ta === tb) return a.i - b.i;
      return ta - tb;
    })
    .map(({ d }) => d);
}
