import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState } from 'react';
import type { ReactNode } from 'react';

import { useExportCase, useExportFormats } from '@/api/queries';
import type { ExportCaseRequest, ExportCaseResponse, ExportFormat } from '@/api/analysisTypes';
import { ProblemDetailsError } from '@/api/client';
import type { TopologySummary } from '@/api/types';
import { parseSessionId, parseWorkspacePath } from '@/api/types';
import { ExportCaseDialog } from '@/components/case/ExportCaseDialog';
import { SaveSystemDialog } from '@/components/case/SaveSystemDialog';
import { WorkspaceMenu } from '@/components/shell/WorkspaceMenu';
import { toast } from '@/lib/toast';
import { useCaseStore } from '@/store/case';
import { useSessionStore } from '@/store/session';

let MOCK_TOPOLOGY: TopologySummary | null = {
  state: 'pre-setup',
  buses: [],
  lines: [],
  transformers: [],
  generators: [],
  loads: [],
  shunts: [],
};

vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return {
    ...actual,
    useCurrentTopology: () => MOCK_TOPOLOGY,
    useExportFormats: vi.fn(),
    useExportCase: vi.fn(),
  };
});

vi.mock('@/lib/toast', () => ({
  toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn(), dismiss: vi.fn() },
}));

const WORKBOOK: ExportFormat = {
  format: 'tensa',
  label: 'TENSA workbook',
  extensions: ['.xlsx'],
  read_by: [],
  available: true,
  reason: null,
  keeps: ['Network, loads, shunts and generators', 'Diagram layout'],
  leaves_out: [],
};

const FORMATS: ExportFormat[] = [
  {
    format: 'psse',
    label: 'PSS/E',
    extensions: ['.raw', '.dyr'],
    read_by: ['andes', 'sienna', 'veragrid'],
    available: true,
    reason: null,
    keeps: ['Buses, branches and generators', 'Dynamic models'],
    leaves_out: ['The diagram layout'],
  },
  {
    format: 'matpower',
    label: 'MATPOWER',
    extensions: ['.m'],
    read_by: ['andes', 'sienna', 'pandapower', 'veragrid'],
    available: true,
    reason: null,
    keeps: ['The power-flow network'],
    leaves_out: ['Dynamic models'],
  },
  {
    format: 'veragrid',
    label: 'VeraGrid',
    extensions: ['.veragrid'],
    read_by: ['veragrid'],
    available: false,
    reason: 'Install VeraGridEngine to write this format.',
    keeps: ['The network'],
    leaves_out: ['Events'],
  },
  {
    format: 'tensa-case',
    label: 'TENSA case',
    extensions: ['.tensa.json'],
    read_by: [],
    available: true,
    reason: null,
    keeps: ['The whole case document'],
    leaves_out: [],
  },
];

interface MutationCallbacks {
  onSuccess?: (response: ExportCaseResponse) => void;
  onError?: (error: Error) => void;
}

const exportMutate = vi.fn();

function withProviders(ui: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{ui}</QueryClientProvider>;
}

function ControlledDialog() {
  const [open, setOpen] = useState(true);
  return <ExportCaseDialog open={open} onOpenChange={setOpen} />;
}

function renderDialog() {
  return render(withProviders(<ControlledDialog />));
}

beforeEach(() => {
  MOCK_TOPOLOGY = {
    state: 'pre-setup',
    buses: [],
    lines: [],
    transformers: [],
    generators: [],
    loads: [],
    shunts: [],
  };
  exportMutate.mockReset();
  vi.mocked(toast.success).mockReset();
  vi.mocked(useExportFormats).mockReturnValue({
    data: { formats: FORMATS },
    isLoading: false,
    isError: false,
    error: null,
  } as unknown as ReturnType<typeof useExportFormats>);
  vi.mocked(useExportCase).mockReturnValue({
    mutate: exportMutate,
    isPending: false,
  } as unknown as ReturnType<typeof useExportCase>);
  useSessionStore.setState({ sessionId: parseSessionId('test-session-id') });
  useCaseStore.setState({
    selection: { primaryPath: parseWorkspacePath('cases/ieee14.raw'), addfiles: [] },
  });
});

afterEach(() => {
  cleanup();
});

describe('<ExportCaseDialog />', () => {
  it('lists the formats, their readers and the reason one is unavailable', () => {
    renderDialog();
    const dialog = screen.getByRole('dialog');
    expect(within(dialog).getByRole('radio', { name: /PSS\/E/ })).toBeChecked();
    expect(within(dialog).getByText('Opens in ANDES, Sienna, VeraGrid')).toBeInTheDocument();
    expect(within(dialog).getByText('.raw, .dyr')).toBeInTheDocument();
    expect(within(dialog).getByText('What it keeps')).toBeInTheDocument();
    expect(within(dialog).getByText('Dynamic models')).toBeInTheDocument();
    expect(within(dialog).getByText('The diagram layout')).toBeInTheDocument();
    expect(within(dialog).getByRole('radio', { name: /VeraGrid/ })).toBeDisabled();
    expect(
      within(dialog).getByText('Install VeraGridEngine to write this format.'),
    ).toBeInTheDocument();
    expect(within(dialog).getByText('Opens in TENSA, for every engine')).toBeInTheDocument();
    expect(within(dialog).getByTestId('export-filename')).toHaveValue('ieee14-copy');
    expect(within(dialog).getByTestId('export-files')).toHaveTextContent(
      'Will write ieee14-copy.raw, and ieee14-copy.dyr when the case has dynamics.',
    );
  });

  it('shows the TENSA workbook first, picked, with nothing left out', async () => {
    vi.mocked(useExportFormats).mockReturnValue({
      data: { formats: [WORKBOOK, ...FORMATS] },
      isLoading: false,
      isError: false,
      error: null,
    } as unknown as ReturnType<typeof useExportFormats>);
    const user = userEvent.setup();
    renderDialog();
    const first = screen.getAllByRole('radio')[0];
    expect(first).toHaveAccessibleName('TENSA workbook');
    expect(first).toBeChecked();
    const details = screen.getByTestId('export-format-details');
    expect(details).toHaveTextContent('It holds everything of the case.');
    expect(details).not.toHaveTextContent('What it leaves out');
    expect(screen.getByTestId('export-files')).toHaveTextContent('Will write ieee14-copy.xlsx.');
    await user.click(screen.getByTestId('export-confirm'));
    expect(exportMutate).toHaveBeenCalledWith(
      { format: 'tensa', filename: 'ieee14-copy', overwrite: false },
      expect.anything(),
    );
  });

  it('sends the chosen format and the name without an extension', async () => {
    const user = userEvent.setup();
    renderDialog();
    const input = screen.getByTestId('export-filename');
    await user.clear(input);
    await user.type(input, 'kundur-export');
    await user.click(screen.getByRole('radio', { name: /MATPOWER/ }));
    await user.click(screen.getByTestId('export-confirm'));
    expect(exportMutate).toHaveBeenCalledWith(
      { format: 'matpower', filename: 'kundur-export', overwrite: false },
      expect.objectContaining({ onSuccess: expect.any(Function), onError: expect.any(Function) }),
    );
  });

  it('names the written files in a notice and keeps the notes in the open dialog', async () => {
    exportMutate.mockImplementation((_body: ExportCaseRequest, callbacks?: MutationCallbacks) => {
      callbacks?.onSuccess?.({
        files: ['ieee14-copy.raw', 'ieee14-copy.dyr'],
        notes: ['The diagram layout is not written.', 'One controller has no PSS/E record.'],
      });
    });
    const user = userEvent.setup();
    renderDialog();
    await user.click(screen.getByTestId('export-confirm'));
    expect(toast.success).toHaveBeenCalledWith('Exported ieee14-copy.raw, ieee14-copy.dyr');
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByText('Where the file differs from the case')).toBeInTheDocument();
    expect(screen.getByText('The diagram layout is not written.')).toBeInTheDocument();
    expect(screen.getByText('One controller has no PSS/E record.')).toBeInTheDocument();
  });

  it.each([[[]], [['The diagram layout is not written.']]])(
    'has one button, Close, once the file is written (notes: %j)',
    async (notes: string[]) => {
      exportMutate.mockImplementation((_body: ExportCaseRequest, callbacks?: MutationCallbacks) => {
        callbacks?.onSuccess?.({ files: ['ieee14-copy.raw'], notes });
      });
      const user = userEvent.setup();
      renderDialog();
      await user.click(screen.getByTestId('export-confirm'));
      expect(screen.getByRole('status')).toHaveTextContent('Wrote ieee14-copy.raw.');
      expect(screen.queryByText('Where the file differs from the case') !== null).toBe(
        notes.length > 0,
      );
      expect(screen.getAllByRole('button')).toHaveLength(1);
      expect(screen.getByRole('button', { name: 'Close' })).toHaveFocus();
      // Another name is another file, which has still to be written.
      await user.type(screen.getByTestId('export-filename'), '2');
      expect(screen.getByRole('button', { name: 'Export' })).toBeEnabled();
      await user.click(screen.getByRole('button', { name: 'Export' }));
      await user.click(screen.getByRole('button', { name: 'Close' }));
      expect(screen.queryByRole('dialog')).toBeNull();
      expect(exportMutate).toHaveBeenCalledTimes(2);
    },
  );

  it('asks before replacing an existing name and sends overwrite on Replace', async () => {
    exportMutate
      .mockImplementationOnce((_body: ExportCaseRequest, callbacks?: MutationCallbacks) => {
        callbacks?.onError?.(
          new ProblemDetailsError({
            type: 'about:blank',
            title: 'Conflict',
            status: 409,
            detail:
              'ieee14-copy.raw and ieee14-copy.dyr already there; pass overwrite=true to replace',
          }),
        );
      })
      .mockImplementationOnce((_body: ExportCaseRequest, callbacks?: MutationCallbacks) => {
        callbacks?.onSuccess?.({ files: ['ieee14-copy.raw'], notes: [] });
      });
    const user = userEvent.setup();
    renderDialog();
    await user.click(screen.getByTestId('export-confirm'));
    expect(screen.getByTestId('export-conflict')).toHaveTextContent(
      'Replace ieee14-copy.raw and ieee14-copy.dyr?',
    );
    await user.click(screen.getByRole('button', { name: 'Replace' }));
    expect(exportMutate).toHaveBeenLastCalledWith(
      { format: 'psse', filename: 'ieee14-copy', overwrite: true },
      expect.anything(),
    );
  });

  it.each([
    [422, 'Choose a name inside the workspace.'],
    [409, 'VeraGrid is not installed.'],
  ])('shows the server message of another refusal (%i)', async (status, detail) => {
    exportMutate.mockImplementation((_body: ExportCaseRequest, callbacks?: MutationCallbacks) => {
      callbacks?.onError?.(
        new ProblemDetailsError({
          type: 'about:blank',
          title: 'Unprocessable',
          status,
          detail,
        }),
      );
    });
    const user = userEvent.setup();
    renderDialog();
    await user.click(screen.getByTestId('export-confirm'));
    expect(screen.getByRole('alert')).toHaveTextContent(detail);
    expect(screen.queryByTestId('export-replace')).toBeNull();
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('opens from the Workspace menu under Save system as', async () => {
    const user = userEvent.setup();
    render(withProviders(<WorkspaceMenu />));
    await user.click(screen.getByTestId('topbar-menu-workspace-trigger'));
    const saveAs = await screen.findByTestId('topbar-menu-workspace-save-system');
    const exportItem = screen.getByTestId('topbar-menu-workspace-export-case');
    // The menu, the Save dialog and the dialog itself call it by one name.
    expect(exportItem).toHaveTextContent('Export the case…');
    expect(
      saveAs.compareDocumentPosition(exportItem) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    await user.click(exportItem);
    const dialog = await screen.findByRole('dialog', { name: 'Export the case' });
    expect(dialog).toHaveTextContent("as TENSA's own workbook or in a format other programs read");
  });

  it('is offered under the same name by the Save system dialog', async () => {
    const onExport = vi.fn();
    render(withProviders(<SaveSystemDialog open onOpenChange={() => {}} onExport={onExport} />));
    await userEvent.setup().click(screen.getByRole('button', { name: 'Export the case…' }));
    expect(onExport).toHaveBeenCalled();
  });
});
