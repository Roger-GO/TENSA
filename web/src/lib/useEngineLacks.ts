import { useCallback } from 'react';
import { useTopologySchema } from '@/api/queries';
import { engineHas, kindInfoOf } from '@/lib/kindEngines';

/**
 * Whether `engine` has no model of a kind, so that its runs cannot act on a device of it.
 * Nothing is said of a kind before the schema is there, or with no engine.
 */
export function useEngineLacks(engine: string | null): (kind: string) => boolean {
  const schema = useTopologySchema().data;
  return useCallback(
    (kind: string) => {
      const info = kindInfoOf(kind, schema);
      return engine !== null && info !== null && !engineHas(info, engine);
    },
    [engine, schema],
  );
}
