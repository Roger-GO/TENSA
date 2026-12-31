/**
 * ToggleSpecForm — model picker drives the dev_idx dropdown options.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest';
import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState } from 'react';
import type { ReactNode } from 'react';

import { ToggleSpecForm } from '@/components/disturbance/ToggleSpecForm';
import { blankToggleSpec } from '@/store/disturbance';
import type { ToggleSpec, TopologySummary } from '@/api/types';
import { useSessionStore } from '@/store/session';
import { TOPOLOGY_SCHEMA } from '../../helpers/topologySchema';

let MOCK_TOPOLOGY: TopologySummary | null = null;

vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return {
    ...actual,
    useCurrentTopology: () => MOCK_TOPOLOGY,
    useTopologySchema: () => ({ data: TOPOLOGY_SCHEMA }),
  };
});

function withQueryClient(ui: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{ui}</QueryClientProvider>;
}

beforeEach(() => {
  useSessionStore.setState({ engine: null });
  MOCK_TOPOLOGY = {
    state: 'pre-setup',
    buses: [],
    lines: [
      { idx: '7', name: 'LINE7', kind: 'Line', params: {} },
      { idx: '8', name: 'LINE8', kind: 'Line', params: {} },
    ],
    transformers: [],
    generators: [
      { idx: 'G1', name: 'GEN1', kind: 'GENROU', params: {} },
      { idx: 'G2', name: 'GEN2', kind: 'PV', params: {} },
    ],
    loads: [],
    shunts: [],
  };
});

describe('<ToggleSpecForm />', () => {
  it('lists the chosen model devices in the dev_idx dropdown', () => {
    let current: ToggleSpec = { ...blankToggleSpec(), model: 'Line' };
    render(
      withQueryClient(<ToggleSpecForm spec={current} onChange={(next) => (current = next)} />),
    );
    const dev = screen.getByTestId('toggle-dev-idx') as HTMLSelectElement;
    const options = Array.from(dev.querySelectorAll('option'))
      .map((o) => o.value)
      .filter((v) => v.length > 0);
    expect(options).toEqual(['7', '8']);
  });

  it('changing the model resets dev_idx and refilters the dropdown', async () => {
    const user = userEvent.setup();
    let current: ToggleSpec = { ...blankToggleSpec(), model: 'Line', dev_idx: '7' };
    const onChange = vi.fn((next: ToggleSpec) => {
      current = next;
    });
    const { rerender } = render(
      withQueryClient(<ToggleSpecForm spec={current} onChange={onChange} />),
    );
    await user.selectOptions(screen.getByTestId('toggle-model'), 'GENROU');
    // The form fires onChange with model=GENROU and dev_idx reset.
    expect(onChange).toHaveBeenCalledWith(
      expect.objectContaining({ model: 'GENROU', dev_idx: '' }),
    );
    // Re-render with the new spec; dropdown should now list GENROU devices.
    rerender(withQueryClient(<ToggleSpecForm spec={current} onChange={onChange} />));
    const dev = screen.getByTestId('toggle-dev-idx') as HTMLSelectElement;
    const options = Array.from(dev.querySelectorAll('option'))
      .map((o) => o.value)
      .filter((v) => v.length > 0);
    expect(options).toEqual(['G1']);
  });

  it('flags an empty dev_idx as required', () => {
    let validity: Record<string, string> = {};
    render(
      withQueryClient(
        <ToggleSpecForm
          spec={{ ...blankToggleSpec(), model: 'Line', dev_idx: '' }}
          onChange={() => {}}
          onValidityChange={(errs) => {
            validity = errs;
          }}
        />,
      ),
    );
    expect(validity.dev_idx).toBe('Required');
  });

  it('disables the dev dropdown when the model has no devices in the topology', () => {
    render(
      withQueryClient(
        <ToggleSpecForm spec={{ ...blankToggleSpec(), model: 'Shunt' }} onChange={() => {}} />,
      ),
    );
    const dev = screen.getByTestId('toggle-dev-idx') as HTMLSelectElement;
    expect(dev).toBeDisabled();
    expect(dev.querySelector('option')?.textContent).toMatch(/No Shunts/i);
  });

  it('offers a battery to trip, listing the ESD1 devices of the controllers bucket', () => {
    MOCK_TOPOLOGY = {
      ...(MOCK_TOPOLOGY as TopologySummary),
      controllers: [
        { idx: 'ESD1_1', name: 'BESS', kind: 'ESD1', params: {} },
        { idx: 'GOV_1', name: 'TGOV1_1', kind: 'TGOV1', params: {} },
      ],
    };
    render(
      withQueryClient(
        <ToggleSpecForm spec={{ ...blankToggleSpec(), model: 'ESD1' }} onChange={() => {}} />,
      ),
    );
    const models = Array.from(
      (screen.getByTestId('toggle-model') as HTMLSelectElement).querySelectorAll('option'),
    ).map((o) => o.value);
    expect(models).toContain('ESD1');
    const dev = screen.getByTestId('toggle-dev-idx') as HTMLSelectElement;
    expect(dev).not.toBeDisabled();
    const options = Array.from(dev.querySelectorAll('option'))
      .map((o) => o.value)
      .filter((v) => v.length > 0);
    expect(options).toEqual(['ESD1_1']);
  });
});

describe('<ToggleSpecForm /> with restricted targets', () => {
  it('a lines-only target list offers only Line, and its devices', () => {
    render(
      withQueryClient(
        <ToggleSpecForm
          spec={{ ...blankToggleSpec(), model: 'Line' }}
          onChange={() => {}}
          allowedTargets={new Set(['branch'])}
        />,
      ),
    );
    const models = Array.from(
      (screen.getByTestId('toggle-model') as HTMLSelectElement).querySelectorAll('option'),
    ).map((o) => o.value);
    expect(models).toEqual(['Line']);
    const dev = screen.getByTestId('toggle-dev-idx') as HTMLSelectElement;
    const options = Array.from(dev.querySelectorAll('option'))
      .map((o) => o.value)
      .filter((v) => v.length > 0);
    expect(options).toEqual(['7', '8']);
  });

  /** A case whose machine is one the page has no name for, with what acts on it. */
  const withGensal = () => {
    MOCK_TOPOLOGY = {
      ...(MOCK_TOPOLOGY as TopologySummary),
      generators: [
        { idx: '2', name: 'North', kind: 'PV', group: 'StaticGen', params: {} },
        { idx: 'GENSAL_1', name: 'Hydro', kind: 'GENSAL', group: 'SynGen', params: { gen: '2' } },
      ],
      controllers: [
        {
          idx: 'ESAC6A_1',
          name: 'AVR',
          kind: 'ESAC6A',
          group: 'Exciter',
          params: { syn: 'GENSAL_1' },
        },
      ],
    };
  };

  it('a generators-only target list offers the machines of the case and no load or exciter', () => {
    withGensal();
    render(
      withQueryClient(
        <ToggleSpecForm
          spec={{ ...blankToggleSpec(), model: 'GENROU' }}
          onChange={() => {}}
          allowedTargets={new Set(['generator'])}
        />,
      ),
    );
    const models = Array.from(
      (screen.getByTestId('toggle-model') as HTMLSelectElement).querySelectorAll('option'),
    ).map((o) => o.value);
    // GENROU is the one the disturbance names already; the case has none.
    expect(models).toEqual(['PV', 'Slack', 'GENROU', 'GENSAL']);
    expect(models).not.toContain('PQ');
    expect(models).not.toContain('Line');
  });

  it('says what each model of the case is, whatever it is called', () => {
    withGensal();
    render(
      withQueryClient(
        <ToggleSpecForm
          spec={{ ...blankToggleSpec(), model: 'GENSAL', dev_idx: 'GENSAL_1' }}
          onChange={() => {}}
        />,
      ),
    );
    const labels = within(screen.getByTestId('toggle-model'))
      .getAllByRole('option')
      .map((o) => o.textContent);
    expect(labels).toEqual([
      'Line',
      'Generator',
      'Grid or reference generator',
      'Load',
      'ZIP load',
      'Shunt',
      'ESAC6A (exciter)',
      'GENSAL (synchronous machine)',
    ]);
    expect(screen.getByTestId('toggle-model')).toHaveValue('GENSAL');
    expect(screen.getByTestId('toggle-dev-idx')).toHaveValue('GENSAL_1');
  });

  it('offers no bus, which a run cannot trip', () => {
    MOCK_TOPOLOGY = {
      ...(MOCK_TOPOLOGY as TopologySummary),
      buses: [{ idx: 1, name: 'B1', kind: 'Bus', group: 'ACNode', params: {} }],
    };
    render(withQueryClient(<ToggleSpecForm spec={blankToggleSpec()} onChange={() => {}} />));
    expect(screen.queryByRole('option', { name: /^Bus/ })).not.toBeInTheDocument();
  });

  it('takes no model the engine of the session lacks, and says which and why', () => {
    withGensal();
    const offered = () =>
      within(screen.getByTestId('toggle-model'))
        .getAllByRole<HTMLOptionElement>('option')
        .filter((o) => !o.disabled)
        .map((o) => o.value);
    const form = () =>
      withQueryClient(<ToggleSpecForm spec={blankToggleSpec()} onChange={() => {}} />);
    useSessionStore.setState({ engine: 'andes' });
    const { rerender } = render(form());
    expect(offered()).toEqual(['Line', 'PV', 'Slack', 'PQ', 'ZIP', 'Shunt']);
    expect(screen.getByTestId('toggle-model-lacked')).toHaveTextContent(
      'ANDES has no model named ESAC6A or GENSAL, so its runs cannot act on them.',
    );
    // Sienna has both, so a Sienna session takes them.
    act(() => useSessionStore.setState({ engine: 'sienna' }));
    rerender(form());
    expect(offered()).toContain('GENSAL');
    expect(screen.queryByTestId('toggle-model-lacked')).not.toBeInTheDocument();
  });

  it('both targets offer lines and the generator models, and nothing else', () => {
    withGensal();
    render(
      withQueryClient(
        <ToggleSpecForm
          spec={{ ...blankToggleSpec(), model: 'Line' }}
          onChange={() => {}}
          allowedTargets={new Set(['branch', 'generator'])}
        />,
      ),
    );
    const models = Array.from(
      (screen.getByTestId('toggle-model') as HTMLSelectElement).querySelectorAll('option'),
    ).map((o) => o.value);
    expect(models).toEqual(['Line', 'PV', 'Slack', 'GENSAL']);
  });
});

describe('<ToggleSpecForm /> typing', () => {
  it('lets the time be cleared and typed again, instead of filling the field with NaN', async () => {
    const user = userEvent.setup();
    // The form as its dialog holds it: the spec lives in state and follows every edit.
    function Harness() {
      const [spec, setSpec] = useState<ToggleSpec>({ ...blankToggleSpec(), model: 'Line' });
      return <ToggleSpecForm spec={spec} onChange={setSpec} />;
    }
    render(withQueryClient(<Harness />));
    const t = screen.getByTestId('field-toggle-t');

    await user.clear(t);
    expect(t).toHaveValue('');
    await user.type(t, '2.5');

    expect(t).toHaveValue('2.5');
  });
});
