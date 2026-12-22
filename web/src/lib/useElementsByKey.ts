import { useMemo } from 'react';
import { elementsByKey, type KeyedElement } from '@/lib/elementKeys';
import { useCaseStore } from '@/store/case';

/** The elements of the open case by key. */
export function useElementsByKey(): ReadonlyMap<string, KeyedElement> {
  const topology = useCaseStore((s) => s.topology);
  return useMemo(() => elementsByKey(topology), [topology]);
}
