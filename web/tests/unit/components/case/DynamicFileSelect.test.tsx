/** The choice of the `.dyr` an open `.raw` goes with. */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { DynamicFileSelect } from '@/components/case/DynamicFileSelect';
import { useCaseStore } from '@/store/case';
import type { CaseSelection } from '@/store/case';
import type { TopologySummary } from '@/api/types';

const openCase = vi.fn();
let files: { name: string; format: string }[] = [];
vi.mock('@/lib/openCase', () => ({ useOpenCase: () => ({ openCase, isPending: false }) }));
vi.mock('@/api/queries', () => ({ useListWorkspaceFiles: () => ({ data: { files } }) }));

const selection = (primaryPath: string, addfiles: string[] = []) =>
  ({ primaryPath, addfiles }) as unknown as CaseSelection;

beforeEach(() => {
  openCase.mockReset();
  files = [
    { name: 'k.raw', format: 'raw' },
    { name: 'k.dyr', format: 'dyr' },
    { name: 'k_genrou.dyr', format: 'dyr' },
  ];
  useCaseStore.setState({ selection: null, topology: null });
});

describe('<DynamicFileSelect />', () => {
  it('opens the case again with another file, or with none', async () => {
    const user = userEvent.setup();
    render(<DynamicFileSelect selection={selection('k.raw', ['k.dyr'])} disabled={false} />);
    const select = screen.getByLabelText('Dynamic data');
    expect(select).toHaveValue('k.dyr');
    await user.selectOptions(select, 'k_genrou.dyr');
    expect(openCase).toHaveBeenLastCalledWith('k.raw', ['k_genrou.dyr']);
    await user.selectOptions(select, 'None: the network only');
    expect(openCase).toHaveBeenLastCalledWith('k.raw', []);
  });

  it('waits while the system has edits a reload would lose, and says so', () => {
    useCaseStore.setState({
      selection: selection('k.raw'),
      topology: { undo: { op: 'edit' } } as unknown as TopologySummary,
    });
    render(<DynamicFileSelect selection={selection('k.raw')} disabled={false} />);
    expect(screen.getByLabelText('Dynamic data')).toBeDisabled();
    expect(screen.getByText(/without your edits/)).toBeInTheDocument();
  });

  it('is not there for a case that takes none, nor where there is none to take', () => {
    const { rerender, container } = render(
      <DynamicFileSelect selection={selection('k.xlsx')} disabled={false} />,
    );
    expect(container).toBeEmptyDOMElement();
    files = [{ name: 'k.raw', format: 'raw' }];
    rerender(<DynamicFileSelect selection={selection('k.raw')} disabled={false} />);
    expect(container).toBeEmptyDOMElement();
  });
});
