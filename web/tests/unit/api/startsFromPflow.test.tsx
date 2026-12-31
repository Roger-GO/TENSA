/** Every request for an analysis that starts from a power flow has the settings of the page's. */
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { MockInstance } from 'vitest';
import { act, renderHook } from '@testing-library/react';
import { QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import {
  makeQueryClient,
  useCpfQvRun,
  useCpfRun,
  useEigRun,
  useEigSweepRun,
  useSeGenerateMeasurements,
  useTdsInit,
} from '@/api/queries';
import { parseSessionId } from '@/api/types';
import { DEFAULT_PFLOW_OPTIONS } from '@/lib/pflowOptions';
import { usePflowOptionsStore } from '@/store/pflowOptions';

const sessionId = parseSessionId('sess-1');
let fetchSpy: MockInstance<typeof fetch>;

beforeEach(() => {
  usePflowOptionsStore.getState().setOptions({ tolerance: 1e-9 });
  fetchSpy = vi
    .spyOn(globalThis as unknown as { fetch: typeof fetch }, 'fetch')
    .mockImplementation(() => Promise.resolve(new Response('{}', { status: 200 })));
});
afterEach(() => {
  fetchSpy.mockRestore();
  usePflowOptionsStore.getState().setOptions(DEFAULT_PFLOW_OPTIONS);
});

type Ask = { mutateAsync: (vars: never) => Promise<unknown> };
const SWEEP = { sessionId, model: 'GENROU', idx: '1', param: 'M', values: [1] };

it.each<[string, () => Ask, unknown]>([
  ['eig', useEigRun, sessionId],
  ['eig/sweep', useEigSweepRun, SWEEP],
  ['cpf', useCpfRun, { sessionId }],
  ['cpf/qv', useCpfQvRun, { sessionId, busIdx: '1' }],
  ['se/measurements/generate', useSeGenerateMeasurements, { sessionId }],
  ['tds/init', useTdsInit, { sessionId }],
])('%s', async (path, use, vars) => {
  const client = makeQueryClient();
  const { result } = renderHook(use, {
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    ),
  });
  await act(async () => {
    // What the answer holds is not what this is about.
    await result.current.mutateAsync(vars as never).catch(() => undefined);
  });
  const [url, init] = fetchSpy.mock.calls[0] ?? [];
  expect(String(url)).toBe(`/api/sessions/sess-1/${path}`);
  expect(JSON.parse(String(init?.body))).toMatchObject({ pflow: { tolerance: 1e-9 } });
});
