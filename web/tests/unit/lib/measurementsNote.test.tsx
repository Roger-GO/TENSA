/**
 * A change of the case drops the measurements of the state estimation, and the
 * places the case is changed from say so while there is a set to lose.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderWithQuery as render } from '../helpers/gridQuery';
import { parseSessionId, parseWorkspacePath } from '@/api/types';
import type { TopologySummary } from '@/api/types';
import { useAnalyzeStore } from '@/store/analyze';
import { useCaseStore } from '@/store/case';
import { useSessionStore } from '@/store/session';

const TOPOLOGY: TopologySummary = {
  state: 'pre-setup',
  buses: [{ idx: 1, name: 'North', kind: 'Bus', params: { Vn: 110, vmin: 0.9, vmax: 1.1 } }],
  lines: [],
  transformers: [],
  generators: [],
  loads: [],
  shunts: [],
};

vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return { ...actual, useCurrentTopology: () => TOPOLOGY };
});

import { BusesGrid } from '@/components/data-grid/BusesGrid';
import { AddElementPanel } from '@/components/elements/AddElementPanel';
import { DeleteElementButton } from '@/components/elements/DeleteElementButton';
import { ElementFormFields } from '@/components/inspector/ElementFormFields';

const NOTE = 'A change of the case drops the 41 measurements of the state estimation';

beforeEach(() => {
  useSessionStore.setState({ sessionId: parseSessionId('s-1') });
  useCaseStore.setState({
    selection: { primaryPath: parseWorkspacePath('small.xlsx'), addfiles: [] },
    selectedElement: { kind: 'bus', idx: '1' },
    addPanelOpen: true,
  });
  useAnalyzeStore.getState().setSeMeasurementsCount(41);
});

afterEach(() => {
  cleanup();
  useSessionStore.setState({ sessionId: null });
  useCaseStore.setState({ selection: null, selectedElement: null, addPanelOpen: false });
  useAnalyzeStore.getState().clearSeResult();
});

describe('the measurements a change would drop', () => {
  it('are named over a table', () => {
    render(<BusesGrid />);
    expect(screen.getByTestId('buses-grid-hint')).toHaveTextContent('Double-click a value');
    expect(screen.getByTestId('buses-grid-hint')).toHaveTextContent(NOTE);
    act(() => useAnalyzeStore.getState().dropSeMeasurements('change'));
    expect(screen.getByTestId('buses-grid-hint')).not.toHaveTextContent('measurements');
  });

  it('are named in the Inspector', () => {
    render(<ElementFormFields />);
    expect(screen.getByTestId('inspector-measurements-note')).toHaveTextContent(NOTE);
  });

  it('are named where an element is added', () => {
    render(<AddElementPanel />);
    expect(screen.getByTestId('add-element-measurements-note')).toHaveTextContent(NOTE);
  });

  it('are named in the question before a delete', async () => {
    render(<DeleteElementButton model="Bus" idx="1" kind="bus" />);
    await userEvent.setup().click(screen.getByTestId('delete-element-button'));
    expect(await screen.findByTestId('delete-measurements-note')).toHaveTextContent(NOTE);
  });
});
