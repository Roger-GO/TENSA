/**
 * BoltedFaultWarning: shown under the 0.01 threshold, with the two things to change.
 */
import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';

import {
  BoltedFaultWarning,
  BOLTED_FAULT_THRESHOLD,
} from '@/components/disturbance/BoltedFaultWarning';

describe('<BoltedFaultWarning />', () => {
  it('renders the advisory when the reactance is below the threshold (0.001)', () => {
    render(<BoltedFaultWarning reactance={0.001} />);
    const warning = screen.getByTestId('bolted-fault-warning');
    expect(warning).toBeInTheDocument();
    expect(warning).toHaveAttribute('role', 'alert');
    // It names both things that can be changed, and nothing the app does not have.
    expect(warning.textContent).toMatch(/smaller step/);
    expect(warning.textContent).toMatch(/reactance to 0\.01 or more/);
    expect(warning.textContent).not.toMatch(/planned|Unit/);
  });

  it('renders the advisory at the boundary value 0 (x = 0 is still bolted)', () => {
    render(<BoltedFaultWarning reactance={0} />);
    expect(screen.queryByTestId('bolted-fault-warning')).toBeInTheDocument();
  });

  it('renders the advisory at the smallest divergence-prone value 0.0001', () => {
    render(<BoltedFaultWarning reactance={0.0001} />);
    expect(screen.queryByTestId('bolted-fault-warning')).toBeInTheDocument();
  });

  it('hides the advisory at the threshold boundary (the reactance == 0.01)', () => {
    render(<BoltedFaultWarning reactance={BOLTED_FAULT_THRESHOLD} />);
    expect(screen.queryByTestId('bolted-fault-warning')).toBeNull();
  });

  it('hides the advisory at the empirical default x = 0.05 (happy-path UX)', () => {
    render(<BoltedFaultWarning reactance={0.05} />);
    expect(screen.queryByTestId('bolted-fault-warning')).toBeNull();
  });

  it('hides the advisory at the inverter-safe x = 0.1', () => {
    render(<BoltedFaultWarning reactance={0.1} />);
    expect(screen.queryByTestId('bolted-fault-warning')).toBeNull();
  });

  it('hides the advisory when the reactance is NaN (the field-level error already covers it)', () => {
    render(<BoltedFaultWarning reactance={Number.NaN} />);
    expect(screen.queryByTestId('bolted-fault-warning')).toBeNull();
  });

  it('hides the advisory when the reactance is +Infinity (defensive — non-finite)', () => {
    render(<BoltedFaultWarning reactance={Number.POSITIVE_INFINITY} />);
    expect(screen.queryByTestId('bolted-fault-warning')).toBeNull();
  });

  it('exports the threshold constant for cross-component reuse', () => {
    expect(BOLTED_FAULT_THRESHOLD).toBe(0.01);
  });
});
