import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ReactNode } from 'react';
import { PlotPanelContent } from '@/components/plots/PlotPanelContent';

vi.mock('@/components/plots/TimeSeriesPlot', () => ({
  TimeSeriesPlot: ({ toolbar, actions }: { toolbar?: ReactNode; actions?: ReactNode }) => (
    <div data-testid="ts-plot-stub">
      {toolbar}
      {actions}
    </div>
  ),
}));
vi.mock('@/components/plots/ScrubControl', () => ({
  ScrubControl: () => <div data-testid="scrub-stub" />,
}));
vi.mock('@/components/plots/VariableTreePicker', () => ({
  VariableTreePicker: () => <div data-testid="var-picker-stub" />,
}));
vi.mock('@/components/plots/ResponseMetricsPanel', () => ({
  ResponseMetricsPanel: () => <div data-testid="metrics-stub" />,
}));

afterEach(() => cleanup());

describe('Plot panel content', () => {
  it('keeps variable selection mounted and loads response metrics on demand', async () => {
    const user = userEvent.setup();
    render(<PlotPanelContent />);
    expect(screen.getByTestId('var-picker-stub').parentElement).toHaveClass('hidden');
    expect(screen.queryByTestId('metrics-stub')).toBeNull();
    await user.click(screen.getByTestId('plot-variables-toggle'));
    expect(screen.getByTestId('var-picker-stub').parentElement).not.toHaveClass('hidden');
    await user.click(screen.getByTestId('plot-metrics-toggle'));
    expect(await screen.findByTestId('metrics-stub')).toBeInTheDocument();
  });
});
