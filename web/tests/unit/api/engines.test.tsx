/**
 * The engines query: `useEngines` reads `GET /engines`; and a session, which is asked
 * for without an engine because it has none.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { MockInstance } from 'vitest';
import { act, renderHook, waitFor } from '@testing-library/react';
import { QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { makeQueryClient, useCreateSession, useEngines } from '@/api/queries';
import { useSessionStore } from '@/store/session';
import type { EngineList } from '@/api/types';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function makeWrapper() {
  const client = makeQueryClient();
  function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  }
  return { client, Wrapper };
}

const ENGINES: EngineList = {
  engines: [
    {
      name: 'andes',
      available: true,
      unavailable_reason: null,
      slow_start: false,
      versions: { andes: '2.0.0' },
      formats: { read: ['raw'], write: ['raw'] },
      routines: ['pflow', 'tds', 'eig', 'cpf', 'se'],
      ops: [],
    },
  ],
};

describe('engine hooks', () => {
  let fetchSpy: MockInstance<typeof fetch>;

  beforeEach(() => {
    fetchSpy = vi.spyOn(globalThis as unknown as { fetch: typeof fetch }, 'fetch');
    useSessionStore.setState({ sessionId: null, workspaceId: null });
  });
  afterEach(() => {
    fetchSpy.mockRestore();
    useSessionStore.setState({ sessionId: null, workspaceId: null });
  });

  it('useEngines returns the list from GET /api/engines', async () => {
    fetchSpy.mockResolvedValueOnce(jsonResponse(ENGINES));
    const { Wrapper } = makeWrapper();
    const { result } = renderHook(() => useEngines(), { wrapper: Wrapper });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data).toEqual(ENGINES);
    const [url, init] = fetchSpy.mock.calls[0]! as [string, RequestInit];
    expect(url).toBe('/api/engines');
    expect(init.method).toBe('GET');
  });

  it('useCreateSession names no engine, whatever the page knows of them', async () => {
    fetchSpy.mockResolvedValueOnce(
      jsonResponse({
        session_id: 'sess-1',
        state: 'live',
        workspace_id: 'ws-1',
      }),
    );
    useSessionStore.setState({ engines: ENGINES });
    const { Wrapper } = makeWrapper();
    const { result } = renderHook(() => useCreateSession(), { wrapper: Wrapper });
    await act(async () => {
      await result.current.mutateAsync();
    });
    const [, init] = fetchSpy.mock.calls[0]! as [string, RequestInit];
    expect(init.body).toBe('{}');
    expect(useSessionStore.getState().sessionId).toBe('sess-1');
  });
});
