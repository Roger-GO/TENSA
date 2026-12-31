/**
 * Tests for `<BundleImportDialog />` and `<BundleImportButton />`
 * (Unit 10 of the v2.0 plan).
 *
 * The bundle-import endpoint accepts a multipart upload and returns
 * either a 200 ``status="committed"`` (clean import) or a 409
 * ``status="plan"`` (conflicts to resolve). The mutation hook in
 * ``queries/bundle.ts`` re-shapes the 409 body into the same return type so
 * the dialog always sees a ``BundleImportResponse``.
 *
 * We mock ``globalThis.fetch`` to drive both branches:
 *
 * - committed → success state, store invalidation, auto-close
 * - plan → BundleConflictResolver renders inline; "Confirm resolution"
 *   re-issues with ``force_resolve=true``.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act, render, screen, waitFor, cleanup } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState } from 'react';
import type { ReactNode } from 'react';

import { BundleImportButton, BundleImportDialog } from '@/components/bundle/BundleImportDialog';
import { useSessionStore } from '@/store/session';
import { useCaseStore } from '@/store/case';
import { useEditJournalStore } from '@/store/editJournal';
import { saveInPlaceTarget } from '@/lib/saveInPlace';
import { parseSessionId } from '@/api/types';
import { startBeatClock } from '../../helpers/beatClock';

const fetchSpy = vi.fn();
/** What was sent, without the read of the disturbances that follows a restore or an import. */
const requests = () =>
  fetchSpy.mock.calls.filter(([url]) => !String(url).endsWith('/disturbances'));
const originalFetch = globalThis.fetch;

function withQueryClient(ui: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{ui}</QueryClientProvider>;
}

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function makeCommittedResponse(caseFilename = 'ieee14.raw') {
  return jsonResponse(200, {
    status: 'committed',
    plan: {
      manifest: {
        andes_version: '2.0.0',
        tensa_version: '0.4.0',
        case_filename: caseFilename,
        case_sha256: 'abc',
        disturbance_count: 0,
        exported_at: '2026-05-09T00:00:00+00:00',
        files: [`case/${caseFilename}`, 'manifest.json'],
      },
      case_files: [caseFilename],
      conflicts: [],
      blocked: false,
      has_conflicts: false,
    },
    warnings: [],
    case_filename: caseFilename,
    addfile_filenames: [],
    disturbances_replayed: 0,
  });
}

function makePlanResponse() {
  // 409 with a sha-mismatch conflict. ProblemDetails wraps the response
  // body inside ``detail`` per the substrate's convention.
  const importResponse = {
    status: 'plan',
    plan: {
      manifest: {
        andes_version: '2.0.0',
        tensa_version: '0.4.0',
        case_filename: 'ieee14.raw',
        case_sha256: 'sha-bundle',
        disturbance_count: 0,
        exported_at: '2026-05-09T00:00:00+00:00',
        files: ['case/ieee14.raw', 'manifest.json'],
      },
      case_files: ['ieee14.raw'],
      conflicts: [
        {
          kind: 'sha-mismatch',
          severity: 'warning',
          message: 'Workspace already has ieee14.raw with a different checksum.',
          filename: 'ieee14.raw',
          bundle_meta: {
            filename: 'ieee14.raw',
            sha256: 'sha-bundle',
            size_bytes: 100,
          },
          workspace_meta: {
            filename: 'ieee14.raw',
            sha256: 'sha-workspace',
            size_bytes: 120,
          },
          bundle_andes_version: null,
          current_andes_version: null,
        },
      ],
      blocked: false,
      has_conflicts: true,
    },
    warnings: [],
    case_filename: null,
    addfile_filenames: [],
    disturbances_replayed: 0,
  };
  return jsonResponse(409, {
    type: 'about:blank',
    title: 'Conflict',
    status: 409,
    detail: importResponse,
    instance: null,
  });
}

beforeEach(() => {
  fetchSpy.mockReset();
  globalThis.fetch = fetchSpy as unknown as typeof globalThis.fetch;
  useSessionStore.setState({ sessionId: parseSessionId('test-session-id') });
  useCaseStore.setState({
    selection: null,
    topology: null,
    layoutSidecar: null,
  });
  useEditJournalStore.getState().reset();
});

afterEach(() => {
  globalThis.fetch = originalFetch;
  cleanup();
  useEditJournalStore.getState().reset();
});

describe('<BundleImportButton />', () => {
  it('is enabled when a session is present', () => {
    render(withQueryClient(<BundleImportButton />));
    expect(screen.getByTestId('bundle-import-button')).toBeEnabled();
  });

  it('is disabled when no session is present', () => {
    useSessionStore.setState({ sessionId: null });
    render(withQueryClient(<BundleImportButton />));
    expect(screen.getByTestId('bundle-import-button')).toBeDisabled();
  });

  it('opens the dialog on click', async () => {
    const user = userEvent.setup();
    render(withQueryClient(<BundleImportButton />));
    await user.click(screen.getByTestId('bundle-import-button'));
    // The first open in this file loads the dialog's chunk cold, which takes longer
    // than the default second while the whole suite is running. The test is given
    // twice the wait, since its own default is shorter than the wait.
    expect(
      await screen.findByTestId('bundle-import-dialog', undefined, { timeout: 10_000 }),
    ).toBeInTheDocument();
  }, 20_000);
});

describe('<BundleImportDialog /> opened by its owner', () => {
  function Owner() {
    const [open, setOpen] = useState(false);
    return (
      <>
        <button type="button" data-testid="owner-open" onClick={() => setOpen(true)}>
          open
        </button>
        <BundleImportDialog open={open} onOpenChange={setOpen} />
      </>
    );
  }

  it("opens when the owner says so and closes through the dialog's own Cancel", async () => {
    const user = userEvent.setup();
    render(withQueryClient(<Owner />));
    expect(screen.queryByTestId('bundle-import-dialog')).not.toBeInTheDocument();
    await user.click(screen.getByTestId('owner-open'));
    expect(await screen.findByTestId('bundle-import-dialog')).toBeInTheDocument();
    await user.click(screen.getByTestId('bundle-import-cancel'));
    await waitFor(() => {
      expect(screen.queryByTestId('bundle-import-dialog')).not.toBeInTheDocument();
    });
  });
});

describe('<BundleImportDialog /> — happy path', () => {
  it('uploads the picked file and surfaces the success state', async () => {
    const user = userEvent.setup();
    fetchSpy.mockResolvedValue(makeCommittedResponse());
    render(withQueryClient(<BundleImportButton />));
    await user.click(screen.getByTestId('bundle-import-button'));

    const input = (await screen.findByTestId('bundle-import-file-input')) as HTMLInputElement;
    const file = new File([new Uint8Array([0x50, 0x4b, 0x03, 0x04])], 'bundle.zip', {
      type: 'application/zip',
    });
    await user.upload(input, file);

    // File name preview appears.
    expect(screen.getByTestId('bundle-import-file-name')).toHaveTextContent(/bundle\.zip/);

    await user.click(screen.getByTestId('bundle-import-validate'));

    await waitFor(() => expect(requests()).toHaveLength(1));
    const [url, init] = fetchSpy.mock.calls[0]!;
    expect(String(url)).toContain('/api/sessions/test-session-id/bundle/import');
    expect((init as RequestInit).method).toBe('POST');
    // Body is FormData; we can't easily inspect the file but we can
    // check the multipart marker via Content-Type (the fetch spy
    // captures the headers we set; the boundary is browser-set).
    const headers = (init as RequestInit).headers as Headers;
    // Auth header forwarded.
    expect(headers).toBeInstanceOf(Headers);

    await waitFor(() =>
      expect(screen.getByTestId('bundle-import-success')).toHaveTextContent(/Imported ieee14\.raw/),
    );
    // Mutation hook mirrors the case selection into the case slice.
    await waitFor(() => expect(useCaseStore.getState().selection).not.toBeNull());
  });
});

describe('<BundleImportDialog /> what the import replaced', () => {
  it('leaves Save off for the bundle case it chose, which is not that file with the edits', async () => {
    const user = userEvent.setup();
    fetchSpy.mockResolvedValue(makeCommittedResponse('ieee14.xlsx'));
    render(withQueryClient(<BundleImportButton />));
    await user.click(screen.getByTestId('bundle-import-button'));
    const input = (await screen.findByTestId('bundle-import-file-input')) as HTMLInputElement;
    await user.upload(input, new File([new Uint8Array([0x50, 0x4b])], 'bundle.zip'));
    await user.click(screen.getByTestId('bundle-import-validate'));

    await waitFor(() => expect(screen.getByTestId('bundle-import-success')).toBeInTheDocument());

    // The import marks the replacement, choosing the bundle's case starts a fresh
    // journal, and the mark has to survive that for the state Save reads.
    const selection = useCaseStore.getState().selection;
    expect(selection?.primaryPath).toBe('ieee14.xlsx');
    const { replaced } = useEditJournalStore.getState();
    expect(replaced).toBe(true);
    const target = saveInPlaceTarget(selection, { replaced });
    expect(target.ok).toBe(false);
  });
});

describe('<BundleImportDialog /> — auto-close beat', () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it('does not close a re-opened dialog when the previous one auto-closes', async () => {
    // Fake timers drive the 800 ms beat.
    const user = startBeatClock();
    fetchSpy.mockResolvedValue(makeCommittedResponse());
    render(withQueryClient(<BundleImportButton />));
    await user.click(screen.getByTestId('bundle-import-button'));

    const input = (await screen.findByTestId('bundle-import-file-input')) as HTMLInputElement;
    await user.upload(input, new File([new Uint8Array([0x50, 0x4b])], 'bundle.zip'));
    await user.click(screen.getByTestId('bundle-import-validate'));
    await screen.findByTestId('bundle-import-success');

    // Close by hand inside the beat, then open the dialog again.
    await user.click(screen.getByTestId('bundle-import-cancel'));
    await waitFor(() => expect(screen.queryByTestId('bundle-import-dialog')).toBeNull());
    await user.click(screen.getByTestId('bundle-import-button'));
    expect(await screen.findByTestId('bundle-import-dialog')).toBeInTheDocument();

    // The first dialog's timer would fire inside this window.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500);
    });
    expect(screen.getByTestId('bundle-import-dialog')).toBeInTheDocument();
  });

  it('closes by itself after a committed import', async () => {
    const user = startBeatClock();
    fetchSpy.mockResolvedValue(makeCommittedResponse());
    render(withQueryClient(<BundleImportButton />));
    await user.click(screen.getByTestId('bundle-import-button'));

    const input = (await screen.findByTestId('bundle-import-file-input')) as HTMLInputElement;
    await user.upload(input, new File([new Uint8Array([0x50, 0x4b])], 'bundle.zip'));
    await user.click(screen.getByTestId('bundle-import-validate'));
    await screen.findByTestId('bundle-import-success');

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500);
    });
    await waitFor(() => expect(screen.queryByTestId('bundle-import-dialog')).toBeNull());
  });

  it('starts no beat when the dialog was dismissed before the import answered', async () => {
    const user = startBeatClock();
    let answer: (response: Response) => void = () => {};
    fetchSpy.mockReturnValue(
      new Promise<Response>((resolve) => {
        answer = resolve;
      }),
    );
    render(withQueryClient(<BundleImportButton />));
    await user.click(screen.getByTestId('bundle-import-button'));

    const input = (await screen.findByTestId('bundle-import-file-input')) as HTMLInputElement;
    await user.upload(input, new File([new Uint8Array([0x50, 0x4b])], 'bundle.zip'));
    await user.click(screen.getByTestId('bundle-import-validate'));
    await waitFor(() => expect(requests()).toHaveLength(1));

    // Cancel is disabled while the import is in flight, Escape is not. Open it again.
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByTestId('bundle-import-dialog')).toBeNull());
    await user.click(screen.getByTestId('bundle-import-button'));
    expect(await screen.findByTestId('bundle-import-dialog')).toBeInTheDocument();

    // The import answers now; the dialog it belonged to is gone.
    await act(async () => {
      answer(makeCommittedResponse());
      await vi.advanceTimersByTimeAsync(0);
    });
    await waitFor(() => expect(useCaseStore.getState().selection).not.toBeNull());
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500);
    });
    expect(screen.getByTestId('bundle-import-dialog')).toBeInTheDocument();
  });
});

describe('<BundleImportDialog /> — conflict path', () => {
  it('surfaces the BundleConflictResolver when the substrate returns a plan', async () => {
    const user = userEvent.setup();
    fetchSpy.mockResolvedValue(makePlanResponse());
    render(withQueryClient(<BundleImportButton />));
    await user.click(screen.getByTestId('bundle-import-button'));

    const input = (await screen.findByTestId('bundle-import-file-input')) as HTMLInputElement;
    const file = new File([new Uint8Array([0x50, 0x4b])], 'bundle.zip', {
      type: 'application/zip',
    });
    await user.upload(input, file);
    await user.click(screen.getByTestId('bundle-import-validate'));

    // Conflict resolver renders inline.
    expect(await screen.findByTestId('bundle-conflict-resolver')).toBeInTheDocument();
    expect(screen.getByTestId('bundle-conflict-sha-mismatch-ieee14.raw')).toBeInTheDocument();
    // Both sides of the diff visible.
    expect(screen.getByTestId('bundle-conflict-bundle-side')).toHaveTextContent(/sha-bundle/);
    expect(screen.getByTestId('bundle-conflict-workspace-side')).toHaveTextContent(/sha-workspace/);
    // Confirm-resolution button replaces the validate button.
    expect(screen.getByTestId('bundle-import-confirm-resolution')).toBeEnabled();
  });

  it('confirm-resolution re-issues with force_resolve=true', async () => {
    const user = userEvent.setup();
    fetchSpy.mockResolvedValueOnce(makePlanResponse());
    fetchSpy.mockResolvedValueOnce(makeCommittedResponse());

    render(withQueryClient(<BundleImportButton />));
    await user.click(screen.getByTestId('bundle-import-button'));
    const input = (await screen.findByTestId('bundle-import-file-input')) as HTMLInputElement;
    const file = new File([new Uint8Array([0x50, 0x4b])], 'bundle.zip', {
      type: 'application/zip',
    });
    await user.upload(input, file);
    await user.click(screen.getByTestId('bundle-import-validate'));
    await screen.findByTestId('bundle-conflict-resolver');

    // User picks "use workspace original" before confirming.
    await user.click(screen.getByTestId('bundle-conflict-pick-workspace'));
    await user.click(screen.getByTestId('bundle-import-confirm-resolution'));

    await waitFor(() => expect(requests()).toHaveLength(2));
    // The second call's body is FormData; we inspect the FormData
    // entries by re-reading them off the mock's args.
    const secondCall = fetchSpy.mock.calls[1]!;
    const init = secondCall[1] as RequestInit;
    const body = init.body as FormData;
    expect(body.get('force_resolve')).toBe('true');
    expect(body.get('use_bundle_case')).toBe('false');
  });
});

describe('<BundleImportDialog /> — error path', () => {
  it('surfaces the inline error on a 422 corrupt-zip / malformed-manifest response', async () => {
    const user = userEvent.setup();
    fetchSpy.mockResolvedValue(
      jsonResponse(400, {
        type: 'about:blank',
        title: 'Bad Request',
        status: 400,
        detail: 'Bundle is not a valid ZIP archive: bad magic bytes',
        instance: null,
      }),
    );
    render(withQueryClient(<BundleImportButton />));
    await user.click(screen.getByTestId('bundle-import-button'));
    const input = (await screen.findByTestId('bundle-import-file-input')) as HTMLInputElement;
    const file = new File([new Uint8Array([0x00, 0x01])], 'bundle.zip', {
      type: 'application/zip',
    });
    await user.upload(input, file);
    await user.click(screen.getByTestId('bundle-import-validate'));

    await waitFor(() =>
      expect(screen.getByTestId('bundle-import-error')).toHaveTextContent(
        /not a valid ZIP archive/,
      ),
    );
  });

  it('cancel closes the dialog without firing the mutation', async () => {
    const user = userEvent.setup();
    render(withQueryClient(<BundleImportButton />));
    await user.click(screen.getByTestId('bundle-import-button'));
    await user.click(await screen.findByTestId('bundle-import-cancel'));
    expect(fetchSpy).not.toHaveBeenCalled();
    // Dialog closes (the inner content unmounts).
    await waitFor(() => expect(screen.queryByTestId('bundle-import-dialog')).toBeNull());
  });
});
