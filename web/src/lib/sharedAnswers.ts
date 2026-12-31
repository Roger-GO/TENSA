/**
 * The results that came with a run on chosen engines, which has a tab of its own open: the
 * tab of the power flow or of the eigenvalues does not come forward for them.
 */
const shared = new WeakSet<object>();

export function markShared<T extends object>(result: T): T {
  shared.add(result);
  return result;
}

export function isShared(result: object): boolean {
  return shared.has(result);
}
