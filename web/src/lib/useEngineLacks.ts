import { useCallback } from 'react';
import { useTopologySchema } from '@/api/queries';
import { engineHas, kindInfoOf } from '@/lib/kindEngines';
import { useSessionStore } from '@/store/session';

/**
 * Whether the engine of the session has no model of a kind, so that its runs
 * cannot trip, change or sweep a device of it: the server refuses one that
 * asks. Nothing is said of a kind before the schema is there, or without a
 * session.
 */
export function useEngineLacks(): (kind: string) => boolean {
  const engine = useSessionStore((s) => s.engine);
  const schema = useTopologySchema().data;
  return useCallback(
    (kind: string) => {
      const info = kindInfoOf(kind, schema);
      return engine !== null && info !== null && !engineHas(info, engine);
    },
    [engine, schema],
  );
}
