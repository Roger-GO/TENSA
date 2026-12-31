/**
 * What a test says of the engines: the list the server gives (`GET /engines`), and
 * the ones an analysis is set to run on, as the Analysis tab sets them.
 */
import type { AnalysisRoutine } from '@/api/analysisTypes';
import type { EngineCapabilities, EngineList } from '@/api/types';
import { useAnalysesStore } from '@/store/analyses';
import { useSessionStore } from '@/store/session';

export function engineEntry(
  name: string,
  over: Partial<EngineCapabilities> = {},
): EngineCapabilities {
  return {
    name,
    available: true,
    unavailable_reason: null,
    slow_start: false,
    versions: {},
    formats: { read: [], write: [] },
    routines: ['pflow', 'tds', 'eig'],
    ops: [],
    ...over,
  };
}

export const engineList = (...engines: EngineCapabilities[]): EngineList => ({ engines });

/** The engines there are, and the ones a routine was chosen to run on. */
export function chooseEngines(
  routine: AnalysisRoutine,
  chosen: string[],
  ...engines: EngineCapabilities[]
): void {
  useSessionStore.setState({ engines: engineList(...engines) });
  useAnalysesStore.setState({ engines: { [routine]: chosen } });
}

/** As a test finds them: no list yet, and nothing chosen. */
export function forgetEngines(): void {
  useSessionStore.setState({ engines: null });
  useAnalysesStore.setState({ engines: {}, listed: null });
}
