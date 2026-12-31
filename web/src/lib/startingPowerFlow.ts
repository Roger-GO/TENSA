/**
 * The power flow an analysis starts from. An answer depends on what its own request asks,
 * so the settings of the power flow form go with every analysis that starts from one: what
 * the page shows as set is what runs, whether or not a power flow ran before.
 */
import type { PflowRunRequest } from '@/api/types';
import { enginePflowMethods, engineStartsFromPflow, engineTakesPflowField } from '@/lib/engines';
import { dcIgnores, pflowRequestBody } from '@/lib/pflowOptions';
import { usePflowOptionsStore } from '@/store/pflowOptions';
import { useSessionStore } from '@/store/session';

/**
 * The `pflow` field of a request for `routine` in `engine`, with what that engine takes, or
 * nothing where nothing was set. The solver of a DC power flow is left out: its voltages are
 * no solution of the AC equations, and nothing starts from them.
 */
export function startingPowerFlow(
  routine: 'eig' | 'tds' | 'cpf' | 'se',
  engine: string | null,
): { pflow?: PflowRunRequest } {
  const { engines } = useSessionStore.getState();
  if (!engineStartsFromPflow(engines, engine, routine)) return {};
  const { options } = usePflowOptionsStore.getState();
  const settings = pflowRequestBody(
    dcIgnores(options.method) ? { ...options, method: null } : options,
    {
      methods: enginePflowMethods(engines, engine),
      takes: (field) => engineTakesPflowField(engines, engine, field),
    },
  );
  return Object.keys(settings).length === 0 ? {} : { pflow: settings };
}
