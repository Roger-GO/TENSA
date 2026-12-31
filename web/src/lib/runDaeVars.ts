import type { TdsControllerEntry } from '@/lib/tdsControllers';

/**
 * The `dae_vars` of a run: what the user picked, then what its controllers
 * record, each once, cut at the most a run records (the picks come first).
 * Apart from `tdsControllers.ts`, which only a run with controllers needs, so
 * that the Run button does not bring that file into the first load.
 */
export function runDaeVars(
  picked: readonly string[],
  controllers: readonly TdsControllerEntry[],
  max: number,
): string[] {
  const names = new Set<string>(picked);
  for (const controller of controllers) {
    for (const name of controller.record) names.add(name);
  }
  return [...names].slice(0, max);
}
