/**
 * Tests for ``<CpfQLimitsSwitch />``: the "Enforce generator Q limits" box of
 * the two CPF forms. It is the power-flow options' own switch, so what is
 * checked here is that the box and that store are one thing.
 */
import { beforeEach, describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { CpfQLimitsSwitch } from '@/components/analyze/CpfQLimitsSwitch';
import { usePflowOptionsStore } from '@/store/pflowOptions';

beforeEach(() => {
  usePflowOptionsStore.getState().resetForNewCase();
});

describe('<CpfQLimitsSwitch />', () => {
  it('is the power-flow options switch: ticking it sets that option, and it shows that option', async () => {
    const user = userEvent.setup();
    render(<CpfQLimitsSwitch idPrefix="cpf-config" />);
    const box = screen.getByTestId('cpf-config-enforce-q-limits');
    expect(box).not.toBeChecked();
    expect(screen.getByLabelText(/Enforce generator Q limits/)).toBe(box);

    await user.click(box);
    expect(usePflowOptionsStore.getState().options.enforceQLimits).toBe(true);
    expect(box).toBeChecked();

    await user.click(box);
    // Sent as false from here on, not left to the case.
    expect(usePflowOptionsStore.getState().options.enforceQLimits).toBe(false);
  });

  it('follows the option when it is set elsewhere', () => {
    usePflowOptionsStore.getState().setOptions({ enforceQLimits: true });
    render(<CpfQLimitsSwitch idPrefix="cpf-qv" />);
    expect(screen.getByTestId('cpf-qv-enforce-q-limits')).toBeChecked();
  });

  it('shows a case that turns limits on itself as ticked, and says so', async () => {
    const user = userEvent.setup();
    usePflowOptionsStore.getState().noteCaseSettings({ enforceQLimits: true });
    render(<CpfQLimitsSwitch idPrefix="cpf-config" />);
    expect(screen.getByTestId('cpf-config-enforce-q-limits')).toBeChecked();
    expect(screen.getByTestId('cpf-config-enforce-q-limits-case-note')).toHaveTextContent(
      'The case itself turns this on. Untick it to run without.',
    );
    await user.click(screen.getByTestId('cpf-config-enforce-q-limits'));
    expect(screen.getByTestId('cpf-config-enforce-q-limits-case-note')).toHaveTextContent(
      'Runs go without it while this is unticked.',
    );
  });
});
