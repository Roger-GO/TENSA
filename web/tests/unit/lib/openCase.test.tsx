/**
 * Opening a case file: which workspace files count as cases, and what the hook
 * does with a pick. The saved-cases list and the palette's Open case page share
 * both, so both are pinned here as well as through them.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, renderHook, waitFor } from '@testing-library/react';

import { isPrimaryCase, pairedDynamics, useOpenCase } from '@/lib/openCase';
import { toast } from '@/lib/toast';
import { useCaseStore } from '@/store/case';
import { useReloadedCaseStore } from '@/store/reloadedCase';
import { useSessionStore } from '@/store/session';
import { parseSessionId, parseWorkspacePath } from '@/api/types';
import type { WorkspaceFile } from '@/api/types';
import { ProblemDetailsError } from '@/api/client';

const mutateAsync = vi.fn();
let pending = false;
vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return { ...actual, useLoadCase: () => ({ mutateAsync, isPending: pending }) };
});

const file = (name: string, format: string): WorkspaceFile =>
  ({ name, format, size_bytes: 1, modified_iso: '2026-10-01T00:00:00Z' }) as WorkspaceFile;

beforeEach(() => {
  mutateAsync.mockReset();
  mutateAsync.mockResolvedValue({});
  pending = false;
  useSessionStore.setState({ sessionId: parseSessionId('s1') });
  useSessionStore.setState({ recoveryInProgress: false, recoveryFailed: false, startFailed: null });
  useCaseStore.setState({ selection: null, loadingPath: null });
  useReloadedCaseStore.setState({ reopening: false });
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('isPrimaryCase', () => {
  it('accepts the four case formats', () => {
    for (const f of ['xlsx', 'raw', 'json', 'm']) {
      expect(isPrimaryCase(file(`case.${f}`, f))).toBe(true);
    }
  });

  it('rejects layout sidecars, which are json, and formats a session cannot load', () => {
    expect(isPrimaryCase(file('case.raw.layout.json', 'json'))).toBe(false);
    expect(isPrimaryCase(file('case.dyr', 'dyr'))).toBe(false);
    expect(isPrimaryCase(file('notes.txt', 'txt'))).toBe(false);
  });
});

describe('pairedDynamics', () => {
  it('finds the .dyr of the same name in the same folder, whatever the case of the letters', () => {
    const names = ['a/kundur.dyr', 'kundur_full.dyr', 'KUNDUR.DYR', 'kundur.raw'];
    expect(pairedDynamics('kundur.raw', names)).toEqual(['KUNDUR.DYR']);
    expect(pairedDynamics('a/kundur.RAW', names)).toEqual(['a/kundur.dyr']);
    expect(pairedDynamics('other.raw', names)).toEqual([]);
    expect(pairedDynamics('kundur.m', names)).toEqual([]);
  });
});

describe('useOpenCase', () => {
  it('offers a pair that cannot be loaded without its dynamic file', async () => {
    const error = vi.spyOn(toast, 'error').mockReturnValue('id');
    mutateAsync.mockRejectedValueOnce(new Error('no EXDC2'));
    const { result } = renderHook(() => useOpenCase());
    result.current.openCase('k.raw', ['k.dyr']);
    await waitFor(() => expect(error).toHaveBeenCalled());
    const action = error.mock.calls[0]?.[1]?.action as { onClick: () => void };
    act(() => action.onClick());
    await waitFor(() =>
      expect(mutateAsync.mock.calls[1]?.[0]).toMatchObject({
        request: { primary_path: 'k.raw', addfiles: null },
      }),
    );
  });

  it('loads the file with no addfiles, and records the case once it has loaded', async () => {
    let finish: (value: unknown) => void = () => {};
    mutateAsync.mockReturnValue(new Promise((resolve) => (finish = resolve)));
    const { result } = renderHook(() => useOpenCase());
    result.current.openCase('cases/ieee14.raw');
    expect(mutateAsync).toHaveBeenCalledTimes(1);
    expect(mutateAsync.mock.calls[0]?.[0]).toEqual({
      sessionId: 's1',
      request: { primary_path: 'cases/ieee14.raw', addfiles: null },
    });
    // Not recorded while the load runs.
    expect(useCaseStore.getState().selection).toBeNull();
    finish({});
    await waitFor(() =>
      expect(useCaseStore.getState().selection).toMatchObject({
        primaryPath: 'cases/ieee14.raw',
        addfiles: [],
      }),
    );
  });

  it('says which file was opened once it has loaded, and nothing before', async () => {
    // A copy of the open case draws the same diagram, and the header that
    // names the loaded case may be scrolled out of view where the row was
    // clicked: nothing on screen said the click had taken.
    const success = vi.spyOn(toast, 'success').mockReturnValue('id');
    let finish: (value: unknown) => void = () => {};
    mutateAsync.mockReturnValue(new Promise((resolve) => (finish = resolve)));
    const { result } = renderHook(() => useOpenCase());
    result.current.openCase('cases/wscc9-ux-walk.xlsx');
    expect(success).not.toHaveBeenCalled();
    finish({});
    await waitFor(() => expect(success).toHaveBeenCalledTimes(1));
    expect(success).toHaveBeenCalledWith('Opened wscc9-ux-walk.xlsx', {
      // One notice at a time: the next case opened replaces it.
      id: 'case-opened',
      description: 'It is the loaded case now, named at the top of the Project tab.',
    });
  });

  it('does not say a case was opened when the load failed', async () => {
    const success = vi.spyOn(toast, 'success').mockReturnValue('id');
    const error = vi.spyOn(toast, 'error').mockReturnValue('id');
    mutateAsync.mockRejectedValue(new Error('no such file'));
    const { result } = renderHook(() => useOpenCase());
    result.current.openCase('gone.xlsx');
    await waitFor(() => expect(error).toHaveBeenCalled());
    expect(success).not.toHaveBeenCalled();
  });

  it('loads the case with the dynamic files it is given, and records them', async () => {
    const { result } = renderHook(() => useOpenCase());
    result.current.openCase('ieee14.raw', ['ieee14.dyr']);
    expect(mutateAsync.mock.calls[0]?.[0]).toEqual({
      sessionId: 's1',
      request: { primary_path: 'ieee14.raw', addfiles: ['ieee14.dyr'] },
    });
    await waitFor(() =>
      expect(useCaseStore.getState().selection).toMatchObject({
        primaryPath: 'ieee14.raw',
        addfiles: ['ieee14.dyr'],
      }),
    );
  });

  it('opens a case that is picked before the page has its session, once it has one', async () => {
    // The list is there seconds before the session is, and such a click did nothing.
    useSessionStore.setState({ sessionId: null });
    const { result } = renderHook(() => useOpenCase());
    result.current.openCase('ieee14.raw', ['ieee14.dyr']);
    expect(useCaseStore.getState().loadingPath).toBe('ieee14.raw');
    expect(mutateAsync).not.toHaveBeenCalled();
    act(() => useSessionStore.getState().setSessionId(parseSessionId('s2')));
    await waitFor(() => expect(mutateAsync).toHaveBeenCalledTimes(1));
    expect(mutateAsync.mock.calls[0]?.[0]).toEqual({
      sessionId: 's2',
      request: { primary_path: 'ieee14.raw', addfiles: ['ieee14.dyr'] },
    });
  });

  it('opens the last of two cases picked before the session', async () => {
    useSessionStore.setState({ sessionId: null });
    const { result } = renderHook(() => useOpenCase());
    result.current.openCase('ieee14.raw');
    result.current.openCase('kundur.xlsx');
    act(() => useSessionStore.getState().setSessionId(parseSessionId('s2')));
    await waitFor(() => expect(mutateAsync).toHaveBeenCalled());
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(mutateAsync).toHaveBeenCalledTimes(1);
    expect(mutateAsync.mock.calls[0]?.[0].request.primary_path).toBe('kundur.xlsx');
  });

  it('waits for a recovery to end, which loads the case of before into the new session', async () => {
    useSessionStore.setState({ sessionId: null, recoveryInProgress: true });
    const { result } = renderHook(() => useOpenCase());
    result.current.openCase('ieee14.raw');
    act(() => useSessionStore.getState().setSessionId(parseSessionId('s2')));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(mutateAsync).not.toHaveBeenCalled();
    act(() => useSessionStore.getState().clearRecoveryInProgress());
    await waitFor(() => expect(mutateAsync).toHaveBeenCalledTimes(1));
  });

  it('says why a case was not opened when the server gives no session', async () => {
    const error = vi.spyOn(toast, 'error').mockReturnValue('id');
    // Refused before: the pick asks for a session once more, and it is refused again.
    useSessionStore.setState({ sessionId: null, startFailed: 'No room.' });
    const { result } = renderHook(() => useOpenCase());
    result.current.openCase('cases/ieee14.raw');
    expect(useSessionStore.getState().startFailed).toBeNull();
    act(() => useSessionStore.getState().setStartFailed('No room.'));
    await waitFor(() =>
      expect(error).toHaveBeenCalledWith('Could not open ieee14.raw', { description: 'No room.' }),
    );
    expect(useCaseStore.getState().loadingPath).toBeNull();
    expect(mutateAsync).not.toHaveBeenCalled();
  });

  it('loads nothing for the case that is already open with the same dynamic files', () => {
    useCaseStore.setState({
      selection: {
        primaryPath: parseWorkspacePath('ieee14.raw'),
        addfiles: [parseWorkspacePath('ieee14.dyr')],
      },
    });
    const { result } = renderHook(() => useOpenCase());
    result.current.openCase('ieee14.raw', ['ieee14.dyr']);
    expect(mutateAsync).not.toHaveBeenCalled();
    // Other files, or none, make it a different case to open.
    result.current.openCase('ieee14.raw', ['other.dyr']);
    result.current.openCase('ieee14.raw');
    expect(mutateAsync).toHaveBeenCalledTimes(2);
  });

  it('loads nothing for a file that is being opened at this moment', () => {
    // A second click on its row, or a click while the page opens it again
    // after a reload: the session is busy with the first load and would
    // refuse a second.
    useCaseStore.setState({ loadingPath: parseWorkspacePath('ieee14.raw') });
    try {
      const { result } = renderHook(() => useOpenCase());
      result.current.openCase('ieee14.raw');
      expect(mutateAsync).not.toHaveBeenCalled();
    } finally {
      useCaseStore.setState({ loadingPath: null });
    }
  });

  it('opens a case picked while another is on its way, once that one is there', async () => {
    // The session was busy with the first, and refused the one the user wanted.
    const info = vi.spyOn(toast, 'info').mockReturnValue('id');
    useCaseStore.setState({ loadingPath: parseWorkspacePath('ieee14.raw') });
    const { result } = renderHook(() => useOpenCase());
    result.current.openCase('wscc9.xlsx');
    result.current.openCase('kundur.xlsx');
    expect(mutateAsync).not.toHaveBeenCalled();
    expect(info).toHaveBeenLastCalledWith('kundur.xlsx opens next', {
      id: 'case-opened',
      description: 'Another case is still being opened.',
    });
    act(() => useCaseStore.getState().setLoadingPath(null));
    await waitFor(() =>
      expect(useCaseStore.getState().selection).toMatchObject({ primaryPath: 'kundur.xlsx' }),
    );
    // Of two picks the last one counts.
    expect(mutateAsync).toHaveBeenCalledTimes(1);
  });

  it('waits for the edits a reload interrupted, which are for the case of before', async () => {
    useReloadedCaseStore.setState({ reopening: true });
    const { result } = renderHook(() => useOpenCase());
    result.current.openCase('kundur.xlsx');
    await new Promise((resolve) => setTimeout(resolve, 5));
    expect(mutateAsync).not.toHaveBeenCalled();
    act(() => useReloadedCaseStore.getState().setReopening(false));
    await waitFor(() => expect(mutateAsync).toHaveBeenCalledTimes(1));
  });

  it('goes back to the open case when it is picked while another is on its way', async () => {
    useCaseStore.setState({
      selection: { primaryPath: parseWorkspacePath('ieee14.raw'), addfiles: [] },
      loadingPath: parseWorkspacePath('kundur.xlsx'),
    });
    const { result } = renderHook(() => useOpenCase());
    result.current.openCase('ieee14.raw');
    act(() => {
      useCaseStore.getState().setCase({
        primaryPath: parseWorkspacePath('kundur.xlsx'),
        addfiles: [],
      });
      useCaseStore.getState().setLoadingPath(null);
    });
    await waitFor(() => expect(mutateAsync).toHaveBeenCalledTimes(1));
    expect(mutateAsync.mock.calls[0]?.[0].request.primary_path).toBe('ieee14.raw');
  });

  it('refuses a dynamic file path that leaves the workspace, with a toast', () => {
    const error = vi.spyOn(toast, 'error').mockReturnValue('id');
    const { result } = renderHook(() => useOpenCase());
    result.current.openCase('ieee14.raw', ['../outside.dyr']);
    expect(mutateAsync).not.toHaveBeenCalled();
    expect(error).toHaveBeenCalledWith(expect.stringContaining('Invalid workspace path'));
  });

  it('loads nothing for the case that is already open', () => {
    useCaseStore.setState({
      selection: { primaryPath: parseWorkspacePath('ieee14.raw'), addfiles: [] },
    });
    const { result } = renderHook(() => useOpenCase());
    result.current.openCase('ieee14.raw');
    expect(mutateAsync).not.toHaveBeenCalled();
  });

  it('reloads the open case when it was opened with addfiles, since this opens it without them', () => {
    useCaseStore.setState({
      selection: {
        primaryPath: parseWorkspacePath('ieee14.raw'),
        addfiles: [parseWorkspacePath('ieee14.dyr')],
      },
    });
    const { result } = renderHook(() => useOpenCase());
    result.current.openCase('ieee14.raw');
    expect(mutateAsync).toHaveBeenCalledTimes(1);
  });

  it('does nothing without a session', () => {
    useSessionStore.setState({ sessionId: null });
    const { result } = renderHook(() => useOpenCase());
    result.current.openCase('ieee14.raw');
    expect(mutateAsync).not.toHaveBeenCalled();
  });

  it('refuses a path that leaves the workspace, with a toast', () => {
    const error = vi.spyOn(toast, 'error').mockReturnValue('id');
    const { result } = renderHook(() => useOpenCase());
    result.current.openCase('../outside.raw');
    expect(mutateAsync).not.toHaveBeenCalled();
    expect(error).toHaveBeenCalledWith(expect.stringContaining('Invalid workspace path'));
  });

  it('says why a load failed, from the problem details when the server gave them', async () => {
    const error = vi.spyOn(toast, 'error').mockReturnValue('id');
    const { result } = renderHook(() => useOpenCase());
    mutateAsync.mockRejectedValueOnce(
      new ProblemDetailsError({
        type: 'about:blank',
        title: 'Unprocessable',
        status: 422,
        detail: 'bad.raw has no Bus section',
        instance: null,
      }),
    );
    result.current.openCase('bad.raw');
    await waitFor(() =>
      expect(error).toHaveBeenCalledWith('Load failed: bad.raw has no Bus section'),
    );
    mutateAsync.mockRejectedValueOnce(new Error('network down'));
    result.current.openCase('bad2.raw');
    await waitFor(() => expect(error).toHaveBeenLastCalledWith('Load failed: network down'));
    expect(useCaseStore.getState().selection).toBeNull();
  });

  it('reports a load in flight', () => {
    pending = true;
    const { result } = renderHook(() => useOpenCase());
    expect(result.current.isPending).toBe(true);
  });
});
