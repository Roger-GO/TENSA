/**
 * <RunLegendChip /> tests.
 *
 * Drives the real runs store; asserts on the rendered DOM + the
 * overlay-set toggle behaviour. Unit 20 extends this with rename +
 * swatch-picker scenarios.
 */
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, cleanup, within, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { RunLegendChip } from '@/components/plots/RunLegendChip';
import { useRunsStore } from '@/store/runs';

function seedRun(runId: string, scenario?: string) {
  useRunsStore.getState().startRun({
    runId,
    tf: 5,
    columnNames: [],
    ...(scenario === undefined ? {} : { scenario }),
  });
}

describe('RunLegendChip', () => {
  beforeEach(() => {
    useRunsStore.setState({
      runs: {},
      activeRunId: null,
      overlayRunIds: new Set(),
      runCount: 0,
    });
  });

  afterEach(() => {
    cleanup();
  });

  it('names the run by its number and what it did, with tf, and not by its id', () => {
    seedRun('abcdef1234', 'fault bus 7');
    render(<RunLegendChip runId="abcdef1234" />);
    const chip = screen.getByTestId('run-legend-chip-abcdef1234');
    expect(chip).toHaveTextContent('TDS #1 - fault bus 7 · tf=5s');
    expect(chip).not.toHaveTextContent('abcdef12');
  });

  it('numbers each run it is shown for, and has no scenario for a run that scheduled nothing', () => {
    seedRun('first', 'fault bus 7');
    seedRun('second');
    render(
      <>
        <RunLegendChip runId="first" />
        <RunLegendChip runId="second" />
      </>,
    );
    expect(screen.getByTestId('run-legend-chip-first')).toHaveTextContent(
      'TDS #1 - fault bus 7 · tf=5s',
    );
    expect(screen.getByTestId('run-legend-chip-second')).toHaveTextContent('TDS #2 · tf=5s');
  });

  it('falls back to the id prefix for a run the store does not hold', () => {
    render(<RunLegendChip runId="abcdef1234" />);
    expect(screen.getByTestId('run-legend-chip-abcdef1234')).toHaveTextContent('abcdef12');
  });

  it('respects an explicit label override', () => {
    seedRun('r1');
    render(<RunLegendChip runId="r1" label="Custom" />);
    expect(screen.getByTestId('run-legend-chip-r1')).toHaveTextContent('Custom');
  });

  it('reflects the pinned state via aria-pressed and data attribute', () => {
    seedRun('r1');
    useRunsStore.getState().addOverlayRun('r1');
    render(<RunLegendChip runId="r1" />);
    const chip = screen.getByTestId('run-legend-chip-r1');
    expect(chip.getAttribute('data-pinned')).toBe('true');
    // The toggle target is the inner name button — that's where
    // aria-pressed lives now (the chip wrapper is a non-interactive
    // span hosting the swatch + name + popover side-by-side).
    expect(screen.getByTestId('run-legend-name-r1').getAttribute('aria-pressed')).toBe('true');
  });

  it('clicking the name button adds an unpinned run to the overlay set', async () => {
    const user = userEvent.setup();
    seedRun('r1');
    render(<RunLegendChip runId="r1" />);
    expect(useRunsStore.getState().overlayRunIds.has('r1')).toBe(false);
    await user.click(screen.getByTestId('run-legend-name-r1'));
    expect(useRunsStore.getState().overlayRunIds.has('r1')).toBe(true);
  });

  it('clicking the name button removes a pinned run from the overlay set', async () => {
    const user = userEvent.setup();
    seedRun('r1');
    useRunsStore.getState().addOverlayRun('r1');
    render(<RunLegendChip runId="r1" />);
    await user.click(screen.getByTestId('run-legend-name-r1'));
    expect(useRunsStore.getState().overlayRunIds.has('r1')).toBe(false);
  });

  it('marks the chip of the active run, and of no other', () => {
    seedRun('earlier');
    seedRun('latest');
    render(
      <>
        <RunLegendChip runId="earlier" />
        <RunLegendChip runId="latest" />
      </>,
    );
    expect(screen.getByTestId('run-legend-active-latest')).toHaveTextContent('active');
    expect(screen.queryByTestId('run-legend-active-earlier')).toBeNull();
  });

  it('drops the mark once the run is taken off the plot, as by Clear run from view', () => {
    seedRun('r1');
    render(<RunLegendChip runId="r1" />);
    expect(screen.getByTestId('run-legend-active-r1')).toBeInTheDocument();
    act(() => useRunsStore.getState().clearActiveRun());
    expect(screen.queryByTestId('run-legend-active-r1')).toBeNull();
  });

  it('says what a pin does for the active run, which is plotted without one', async () => {
    const user = userEvent.setup();
    seedRun('r1');
    render(<RunLegendChip runId="r1" />);
    const name = screen.getByTestId('run-legend-name-r1');
    expect(name).toHaveAttribute('title', expect.stringContaining('Click to pin this run'));
    expect(name).toHaveAttribute('title', expect.stringContaining('beside the next run'));

    await user.click(name);

    expect(useRunsStore.getState().overlayRunIds.has('r1')).toBe(true);
    expect(name).toHaveAttribute(
      'title',
      expect.stringContaining('It stays on the plot while it is the active run'),
    );
  });

  it('says what a click does for an earlier run: on or off the overlay', () => {
    seedRun('r1');
    seedRun('r2');
    useRunsStore.getState().addOverlayRun('r1');
    render(<RunLegendChip runId="r1" />);
    expect(screen.getByTestId('run-legend-name-r1')).toHaveAttribute(
      'title',
      expect.stringContaining('take this run out of the overlay'),
    );
    act(() => useRunsStore.getState().removeOverlayRun('r1'));
    expect(screen.getByTestId('run-legend-name-r1')).toHaveAttribute(
      'title',
      expect.stringContaining('add this run to the overlay'),
    );
  });

  it('forwards click to onToggle override + does NOT touch the store', async () => {
    const user = userEvent.setup();
    seedRun('r1');
    const onToggle = vi.fn();
    render(<RunLegendChip runId="r1" onToggle={onToggle} />);
    await user.click(screen.getByTestId('run-legend-name-r1'));
    expect(onToggle).toHaveBeenCalledWith('r1', true);
    // Store untouched: caller-controlled mode.
    expect(useRunsStore.getState().overlayRunIds.has('r1')).toBe(false);
  });

  it('renders a colour swatch styled from the runId hash', () => {
    seedRun('r1');
    render(<RunLegendChip runId="r1" />);
    const swatch = screen.getByTestId('run-legend-swatch-r1');
    // The hash → HSL mapping isn't stable across implementations; just
    // assert the inline-style background is set to *some* hsl()
    // (or a dash-pattern repeating-linear-gradient).
    const style = swatch.getAttribute('style') ?? '';
    expect(style).toMatch(/(hsl\(|repeating-linear-gradient)/);
  });

  it('pinned prop overrides store state', () => {
    seedRun('r1');
    // Store says NOT pinned.
    render(<RunLegendChip runId="r1" pinned />);
    // But explicit prop says pinned.
    expect(screen.getByTestId('run-legend-name-r1').getAttribute('aria-pressed')).toBe('true');
  });
});

/**
 * Unit 20: per-run rename via inline input.
 */
describe('RunLegendChip — inline rename (Unit 20)', () => {
  beforeEach(() => {
    useRunsStore.setState({
      runs: {},
      activeRunId: null,
      overlayRunIds: new Set(),
      runCount: 0,
    });
  });

  afterEach(() => {
    cleanup();
  });

  it('double-click swaps the name to an editable input + autofocuses', async () => {
    const user = userEvent.setup();
    seedRun('r1');
    render(<RunLegendChip runId="r1" />);
    await user.dblClick(screen.getByTestId('run-legend-name-r1'));
    const input = screen.getByTestId('run-legend-name-input-r1');
    expect(input).toBeInTheDocument();
    // Autofocus check: the input is the active element.
    expect(document.activeElement).toBe(input);
  });

  it('has a Rename button next to the name, so renaming does not depend on a double-click', async () => {
    const user = userEvent.setup();
    seedRun('r1', 'fault bus 7');
    render(<RunLegendChip runId="r1" pinned />);
    const pencil = screen.getByRole('button', { name: /^Rename TDS #1 - fault bus 7/ });
    expect(pencil).toBe(screen.getByTestId('run-legend-rename-r1'));
    await user.click(pencil);
    const input = screen.getByTestId('run-legend-name-input-r1');
    expect(document.activeElement).toBe(input);
    // An empty field says what it goes back to.
    expect(input).toHaveAttribute('placeholder', 'TDS #1 - fault bus 7');
    await user.type(input, 'Baseline{Enter}');
    expect(useRunsStore.getState().runs.r1!.displayName).toBe('Baseline');
  });

  it('the Rename button does not toggle the run in the overlay', async () => {
    const user = userEvent.setup();
    seedRun('r1');
    render(<RunLegendChip runId="r1" />);
    await user.click(screen.getByTestId('run-legend-rename-r1'));
    expect(useRunsStore.getState().overlayRunIds.has('r1')).toBe(false);
  });

  it('tells, on hover, that a double-click renames the run', () => {
    seedRun('r1');
    render(<RunLegendChip runId="r1" />);
    expect(screen.getByTestId('run-legend-name-r1')).toHaveAttribute(
      'title',
      expect.stringContaining('Double-click to rename'),
    );
  });

  it('Enter commits the new name to the runs store', async () => {
    const user = userEvent.setup();
    seedRun('r1');
    render(<RunLegendChip runId="r1" />);
    await user.dblClick(screen.getByTestId('run-legend-name-r1'));
    const input = screen.getByTestId('run-legend-name-input-r1');
    await user.clear(input);
    await user.type(input, 'Fault @ tc=0.1{Enter}');
    expect(useRunsStore.getState().runs.r1!.displayName).toBe('Fault @ tc=0.1');
    // Input is gone; chip displays the new name.
    expect(screen.queryByTestId('run-legend-name-input-r1')).toBeNull();
    expect(screen.getByTestId('run-legend-chip-r1')).toHaveTextContent('Fault @ tc=0.1');
  });

  it('Escape cancels the rename and discards the typed value', async () => {
    const user = userEvent.setup();
    seedRun('r1');
    render(<RunLegendChip runId="r1" />);
    await user.dblClick(screen.getByTestId('run-legend-name-r1'));
    const input = screen.getByTestId('run-legend-name-input-r1');
    await user.type(input, 'discarded{Escape}');
    expect(useRunsStore.getState().runs.r1!.displayName).toBeUndefined();
    expect(screen.queryByTestId('run-legend-name-input-r1')).toBeNull();
  });

  it('blurring the input commits the typed value', async () => {
    const user = userEvent.setup();
    seedRun('r1');
    render(
      <>
        <RunLegendChip runId="r1" />
        <button type="button" data-testid="bystander">
          elsewhere
        </button>
      </>,
    );
    await user.dblClick(screen.getByTestId('run-legend-name-r1'));
    const input = screen.getByTestId('run-legend-name-input-r1');
    await user.clear(input);
    await user.type(input, 'committed-on-blur');
    // Click outside the input → blur fires → commit.
    await user.click(screen.getByTestId('bystander'));
    expect(useRunsStore.getState().runs.r1!.displayName).toBe('committed-on-blur');
  });

  it('empty value clears the displayName back to the default label', async () => {
    const user = userEvent.setup();
    seedRun('r1');
    // Seed a previous custom name so there's something to clear.
    useRunsStore.getState().setRunDisplayName('r1', 'Old name');
    render(<RunLegendChip runId="r1" />);
    expect(screen.getByTestId('run-legend-chip-r1')).toHaveTextContent('Old name');
    await user.dblClick(screen.getByTestId('run-legend-name-r1'));
    const input = screen.getByTestId('run-legend-name-input-r1');
    await user.clear(input);
    await user.type(input, '{Enter}');
    expect(useRunsStore.getState().runs.r1!.displayName).toBeUndefined();
    // Chip falls back to the auto-generated default.
    expect(screen.getByTestId('run-legend-chip-r1')).toHaveTextContent('TDS #1 · tf=5s');
  });
});

/**
 * Unit 20: swatch picker popover.
 */
describe('RunLegendChip — swatch picker (Unit 20)', () => {
  beforeEach(() => {
    useRunsStore.setState({
      runs: {},
      activeRunId: null,
      overlayRunIds: new Set(),
      runCount: 0,
    });
  });

  afterEach(() => {
    cleanup();
  });

  it('clicking the swatch opens the picker popover', async () => {
    const user = userEvent.setup();
    seedRun('r1');
    render(<RunLegendChip runId="r1" />);
    expect(screen.queryByTestId('run-legend-swatch-picker-r1')).toBeNull();
    await user.click(screen.getByTestId('run-legend-swatch-r1'));
    expect(await screen.findByTestId('run-legend-swatch-picker-r1')).toBeInTheDocument();
  });

  it('selecting a preset swatch writes colorOverride + closes the popover', async () => {
    const user = userEvent.setup();
    seedRun('r1');
    render(<RunLegendChip runId="r1" />);
    await user.click(screen.getByTestId('run-legend-swatch-r1'));
    const picker = await screen.findByTestId('run-legend-swatch-picker-r1');
    // Pick the first preset (the picker exposes one button per palette
    // slot; we just click the first one and assert the override is set).
    const options = within(picker).getAllByRole('button', {
      name: /Set run colour to/,
    });
    expect(options.length).toBeGreaterThan(0);
    await user.click(options[0]!);
    expect(useRunsStore.getState().runs.r1!.colorOverride).toBeDefined();
    expect(screen.queryByTestId('run-legend-swatch-picker-r1')).toBeNull();
  });

  it('"Reset to default" clears the override + closes the popover', async () => {
    const user = userEvent.setup();
    seedRun('r1');
    useRunsStore.getState().setRunColorOverride('r1', '#ff0000');
    render(<RunLegendChip runId="r1" />);
    await user.click(screen.getByTestId('run-legend-swatch-r1'));
    await screen.findByTestId('run-legend-swatch-picker-r1');
    await user.click(screen.getByTestId('run-legend-swatch-reset-r1'));
    expect(useRunsStore.getState().runs.r1!.colorOverride).toBeUndefined();
    expect(screen.queryByTestId('run-legend-swatch-picker-r1')).toBeNull();
  });

  it('valid hex via the custom input commits the colour', async () => {
    const user = userEvent.setup();
    seedRun('r1');
    render(<RunLegendChip runId="r1" />);
    await user.click(screen.getByTestId('run-legend-swatch-r1'));
    await screen.findByTestId('run-legend-swatch-picker-r1');
    const input = screen.getByTestId('run-legend-swatch-custom-input-r1');
    await user.type(input, '#3366ff');
    await user.click(screen.getByTestId('run-legend-swatch-custom-apply-r1'));
    expect(useRunsStore.getState().runs.r1!.colorOverride).toBe('#3366ff');
  });

  it('invalid hex shows an inline role="alert" error (NOT a toast)', async () => {
    const user = userEvent.setup();
    seedRun('r1');
    render(<RunLegendChip runId="r1" />);
    await user.click(screen.getByTestId('run-legend-swatch-r1'));
    await screen.findByTestId('run-legend-swatch-picker-r1');
    const input = screen.getByTestId('run-legend-swatch-custom-input-r1');
    await user.type(input, 'notahex');
    await user.click(screen.getByTestId('run-legend-swatch-custom-apply-r1'));
    const error = screen.getByTestId('run-legend-swatch-custom-error-r1');
    expect(error).toBeInTheDocument();
    expect(error.getAttribute('role')).toBe('alert');
    // Override was NOT written.
    expect(useRunsStore.getState().runs.r1!.colorOverride).toBeUndefined();
    // Picker stays open so the user can correct the value.
    expect(screen.getByTestId('run-legend-swatch-picker-r1')).toBeInTheDocument();
  });

  it('Enter in the custom input applies the colour', async () => {
    const user = userEvent.setup();
    seedRun('r1');
    render(<RunLegendChip runId="r1" />);
    await user.click(screen.getByTestId('run-legend-swatch-r1'));
    await screen.findByTestId('run-legend-swatch-picker-r1');
    const input = screen.getByTestId('run-legend-swatch-custom-input-r1');
    await user.type(input, '#abc{Enter}');
    expect(useRunsStore.getState().runs.r1!.colorOverride).toBe('#abc');
  });

  it('the chip swatch picks up the override colour', () => {
    seedRun('r1');
    useRunsStore.getState().setRunColorOverride('r1', '#ff00aa');
    render(<RunLegendChip runId="r1" />);
    const swatch = screen.getByTestId('run-legend-swatch-r1');
    const style = swatch.getAttribute('style') ?? '';
    // Either flat fill or repeating-linear-gradient with the colour, which the
    // style writes by its channels, as a browser does.
    expect(style).toContain('rgb(255, 0, 170)');
  });
});
