/**
 * The analyses whose answers show in the same places whether one engine was asked or
 * several, and the results that came with a run on several: those the server keeps no
 * working state of, so nothing more can be read of them (a mode's participation, the state
 * matrix).
 */
export const HAS_OWN_PLACE: ReadonlySet<string> = new Set(['pflow', 'eig', 'tds']);

const shared = new WeakSet<object>();

export function markShared<T extends object>(result: T): T {
  shared.add(result);
  return result;
}

export function isShared(result: object): boolean {
  return shared.has(result);
}
