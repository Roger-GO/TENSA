/**
 * AlterSpecForm — model + dev + src (from useAlterableParams) + t +
 * method + amount. ANDES's Alter model has no ``value``; the new value is
 * ``v_current <method> amount``.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState } from 'react';
import type { ReactNode } from 'react';

import { AlterSpecForm } from '@/components/disturbance/AlterSpecForm';
import { blankAlterSpec } from '@/store/disturbance';
import type { AlterSpec, TopologySummary } from '@/api/types';
import { useSessionStore } from '@/store/session';
import { TOPOLOGY_SCHEMA } from '../../helpers/topologySchema';

let MOCK_TOPOLOGY: TopologySummary | null = null;
let MOCK_ALTER_PARAMS = {
  data: { model: '', params: ['p0', 'q0'] as string[] },
  isLoading: false,
};
const useAlterableParamsMock = vi.fn((_model: string | null) => MOCK_ALTER_PARAMS);

vi.mock('@/api/queries', async () => {
  const actual = await vi.importActual<typeof import('@/api/queries')>('@/api/queries');
  return {
    ...actual,
    useCurrentTopology: () => MOCK_TOPOLOGY,
    useTopologySchema: () => ({ data: TOPOLOGY_SCHEMA }),
    useAlterableParams: (model: string | null) => useAlterableParamsMock(model),
  };
});

function withQueryClient(ui: ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={client}>{ui}</QueryClientProvider>;
}

beforeEach(() => {
  useAlterableParamsMock.mockClear();
  useSessionStore.setState({ engine: null });
  MOCK_ALTER_PARAMS = {
    data: { model: 'PQ', params: ['p0', 'q0'] },
    isLoading: false,
  };
  MOCK_TOPOLOGY = {
    state: 'pre-setup',
    buses: [],
    lines: [],
    transformers: [],
    generators: [],
    loads: [
      { idx: 'L1', name: 'LOAD1', kind: 'PQ', params: {} },
      { idx: 'L2', name: 'LOAD2', kind: 'PQ', params: {} },
    ],
    shunts: [],
  };
});

describe('<AlterSpecForm />', () => {
  it('renders model + dev + src dropdowns + t + method + amount inputs', () => {
    render(
      withQueryClient(
        <AlterSpecForm
          spec={{ ...blankAlterSpec(), model: 'PQ', dev_idx: 'L1' }}
          onChange={() => {}}
        />,
      ),
    );
    expect(screen.getByTestId('alter-spec-form')).toBeInTheDocument();
    expect(screen.getByTestId('alter-model')).toBeInTheDocument();
    expect(screen.getByTestId('alter-dev-idx')).toBeInTheDocument();
    expect(screen.getByTestId('alter-src')).toBeInTheDocument();
    expect(screen.getByTestId('field-alter-t')).toBeInTheDocument();
    expect(screen.getByTestId('alter-method-select')).toBeInTheDocument();
    // Amount input keeps the old value-input testid for continuity.
    expect(screen.getByTestId('field-alter-value')).toBeInTheDocument();
  });

  it('renders the five method options and binds the select to spec.method', () => {
    render(
      withQueryClient(
        <AlterSpecForm
          spec={{ ...blankAlterSpec(), model: 'PQ', dev_idx: 'L1', method: '*' }}
          onChange={() => {}}
        />,
      ),
    );
    const method = screen.getByTestId('alter-method-select') as HTMLSelectElement;
    const values = Array.from(method.querySelectorAll('option')).map((o) => o.value);
    expect(values).toEqual(['=', '+', '-', '*', '/']);
    expect(method.value).toBe('*');
  });

  it('changing the method writes spec.method', async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      withQueryClient(
        <AlterSpecForm
          spec={{ ...blankAlterSpec(), model: 'PQ', dev_idx: 'L1', method: '=' }}
          onChange={onChange}
        />,
      ),
    );
    await user.selectOptions(screen.getByTestId('alter-method-select'), '+');
    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ method: '+' }));
  });

  it('typing in the amount input writes a finite spec.amount', async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(
      withQueryClient(
        <AlterSpecForm
          spec={{ ...blankAlterSpec(), model: 'PQ', dev_idx: 'L1' }}
          onChange={onChange}
        />,
      ),
    );
    const amount = screen.getByTestId('field-alter-value');
    await user.clear(amount);
    await user.type(amount, '0.2');
    // Last onChange call carries the fully-typed value.
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ amount: 0.2 }));
  });

  it('lets a negative amount be typed, which starts with a minus sign that is not a number yet', async () => {
    const user = userEvent.setup();
    // The form as its dialog holds it: the spec lives in state and follows every edit.
    function Harness() {
      const [spec, setSpec] = useState<AlterSpec>({
        ...blankAlterSpec(),
        model: 'PQ',
        dev_idx: 'L1',
      });
      return <AlterSpecForm spec={spec} onChange={setSpec} />;
    }
    render(withQueryClient(<Harness />));
    const amount = screen.getByTestId('field-alter-value');

    await user.clear(amount);
    expect(amount).toHaveValue('');
    await user.type(amount, '-0.2');

    expect(amount).toHaveValue('-0.2');
  });

  it('flags a non-finite amount as required', async () => {
    let validity: Record<string, string> = {};
    render(
      withQueryClient(
        <AlterSpecForm
          spec={{ ...blankAlterSpec(), model: 'PQ', dev_idx: 'L1', amount: Number.NaN }}
          onChange={() => {}}
          onValidityChange={(errs) => {
            validity = errs;
          }}
        />,
      ),
    );
    await waitFor(() => {
      expect(validity.amount).toMatch(/finite/i);
    });
  });

  it('shows the Ppf/Qpf hint for PQ loads only', () => {
    const { rerender } = render(
      withQueryClient(
        <AlterSpecForm spec={{ ...blankAlterSpec(), model: 'PQ' }} onChange={() => {}} />,
      ),
    );
    expect(screen.getByTestId('alter-pq-hint')).toBeInTheDocument();
    rerender(
      withQueryClient(
        <AlterSpecForm spec={{ ...blankAlterSpec(), model: 'GENROU' }} onChange={() => {}} />,
      ),
    );
    expect(screen.queryByTestId('alter-pq-hint')).not.toBeInTheDocument();
  });

  it('passes the chosen model to useAlterableParams + populates src dropdown', () => {
    render(
      withQueryClient(
        <AlterSpecForm spec={{ ...blankAlterSpec(), model: 'PQ' }} onChange={() => {}} />,
      ),
    );
    expect(useAlterableParamsMock).toHaveBeenCalledWith('PQ');
    const src = screen.getByTestId('alter-src') as HTMLSelectElement;
    const options = Array.from(src.querySelectorAll('option'))
      .map((o) => o.value)
      .filter((v) => v.length > 0);
    expect(options).toEqual(['p0', 'q0']);
  });

  it('changing the model resets dev_idx + src and re-fires useAlterableParams', async () => {
    const user = userEvent.setup();
    let current: AlterSpec = { ...blankAlterSpec(), model: 'PQ', dev_idx: 'L1', src: 'p0' };
    const onChange = vi.fn((next: AlterSpec) => {
      current = next;
    });
    render(withQueryClient(<AlterSpecForm spec={current} onChange={onChange} />));
    await user.selectOptions(screen.getByTestId('alter-model'), 'Shunt');
    expect(onChange).toHaveBeenCalledWith(
      expect.objectContaining({ model: 'Shunt', dev_idx: '', src: '' }),
    );
  });

  it('disables src dropdown while alterable_params is loading', () => {
    MOCK_ALTER_PARAMS = { data: { model: '', params: [] }, isLoading: true };
    render(
      withQueryClient(
        <AlterSpecForm spec={{ ...blankAlterSpec(), model: 'PQ' }} onChange={() => {}} />,
      ),
    );
    const src = screen.getByTestId('alter-src') as HTMLSelectElement;
    expect(src).toBeDisabled();
    expect(src.querySelector('option')?.textContent).toMatch(/Loading/);
  });

  it('offers the dynamic models the case has, each with what it is, and no other', () => {
    MOCK_TOPOLOGY = {
      ...(MOCK_TOPOLOGY as TopologySummary),
      loads: [
        ...(MOCK_TOPOLOGY as TopologySummary).loads,
        { idx: 'CIM5BL_1', name: 'Pump', kind: 'CIM5BL', group: 'Motor', params: { bus: 1 } },
      ],
      controllers: [
        { idx: 'S1', name: 'S1', kind: 'PSS2A', group: 'PSS', params: { avr: 'E1' } },
        { idx: 'E1', name: 'E1', kind: 'ESAC6A', group: 'Exciter', params: { syn: 'G1' } },
      ],
      others: [{ idx: 'A1', name: 'North', kind: 'Area', group: 'Collection', params: {} }],
    };
    render(
      withQueryClient(
        <AlterSpecForm spec={{ ...blankAlterSpec(), model: 'PQ' }} onChange={() => {}} />,
      ),
    );
    const labels = within(screen.getByTestId('alter-model'))
      .getAllByRole('option')
      .map((o) => o.textContent);
    // An area is counted over other devices: a timed change of one does nothing.
    expect(labels.slice(-3)).toEqual(['CIM5BL (motor)', 'ESAC6A (exciter)', 'PSS2A (PSS)']);
    expect(labels).not.toContain('SEXS (exciter)');
  });

  it('keeps the model of a change whose device has gone, and says the case has none', () => {
    render(
      withQueryClient(
        <AlterSpecForm
          spec={{ ...blankAlterSpec(), model: 'IEEEX1', dev_idx: 'E9' }}
          onChange={() => {}}
        />,
      ),
    );
    expect(screen.getByTestId('alter-model')).toHaveValue('IEEEX1');
    const dev = screen.getByTestId('alter-dev-idx') as HTMLSelectElement;
    expect(dev).toBeDisabled();
    expect(dev.querySelector('option')?.textContent).toMatch(/No IEEEX1s in topology/);
  });

  it('Unit 8.1: populates device picker from topology.controllers for dynamic models', () => {
    // Seed the controllers bucket with two IEEEG1 entries + an unrelated
    // TGOV1; the IEEEG1 selection must pull only its kind.
    MOCK_TOPOLOGY = {
      ...(MOCK_TOPOLOGY as TopologySummary),
      controllers: [
        { idx: 'GOV_1', name: 'IEEEG1_1', kind: 'IEEEG1', params: {} },
        { idx: 'GOV_2', name: 'IEEEG1_2', kind: 'IEEEG1', params: {} },
        { idx: 'GOV_T', name: 'TGOV1_1', kind: 'TGOV1', params: {} },
      ],
    };
    render(
      withQueryClient(
        <AlterSpecForm spec={{ ...blankAlterSpec(), model: 'IEEEG1' }} onChange={() => {}} />,
      ),
    );
    const dev = screen.getByTestId('alter-dev-idx') as HTMLSelectElement;
    expect(dev).not.toBeDisabled();
    const options = Array.from(dev.querySelectorAll('option'))
      .map((o) => o.value)
      .filter((v) => v.length > 0);
    expect(options).toEqual(['GOV_1', 'GOV_2']);
  });

  it('Unit 8.1: REGCA1 device picker pulls REGCA1 entries from the controllers bucket', () => {
    MOCK_TOPOLOGY = {
      ...(MOCK_TOPOLOGY as TopologySummary),
      controllers: [
        { idx: 'REGCA_1', name: 'REGCA1_1', kind: 'REGCA1', group: 'RenGen', params: {} },
      ],
    };
    render(
      withQueryClient(
        <AlterSpecForm spec={{ ...blankAlterSpec(), model: 'REGCA1' }} onChange={() => {}} />,
      ),
    );
    const dev = screen.getByTestId('alter-dev-idx') as HTMLSelectElement;
    expect(dev).not.toBeDisabled();
    const options = Array.from(dev.querySelectorAll('option'))
      .map((o) => o.value)
      .filter((v) => v.length > 0);
    expect(options).toEqual(['REGCA_1']);
  });

  it('offers a battery to alter, listing the ESD1 devices of the controllers bucket', () => {
    MOCK_TOPOLOGY = {
      ...(MOCK_TOPOLOGY as TopologySummary),
      controllers: [
        { idx: 'ESD1_1', name: 'BESS', kind: 'ESD1', params: {} },
        { idx: 'REGCA_1', name: 'REGCA1_1', kind: 'REGCA1', group: 'RenGen', params: {} },
      ],
    };
    render(
      withQueryClient(
        <AlterSpecForm spec={{ ...blankAlterSpec(), model: 'ESD1' }} onChange={() => {}} />,
      ),
    );
    const models = Array.from(
      (screen.getByTestId('alter-model') as HTMLSelectElement).querySelectorAll('option'),
    ).map((o) => o.value);
    expect(models).toContain('ESD1');
    // What can be altered on it is the server's list for the model, which
    // holds the power set-points pref0 and Pext0.
    expect(useAlterableParamsMock).toHaveBeenCalledWith('ESD1');
    const dev = screen.getByTestId('alter-dev-idx') as HTMLSelectElement;
    expect(dev).not.toBeDisabled();
    const options = Array.from(dev.querySelectorAll('option'))
      .map((o) => o.value)
      .filter((v) => v.length > 0);
    expect(options).toEqual(['ESD1_1']);
  });

  it('asks for no params of a model the engine lacks, and says that it lacks it', () => {
    MOCK_TOPOLOGY = {
      ...(MOCK_TOPOLOGY as TopologySummary),
      controllers: [{ idx: 'PSS2A_1', name: 'PSS', kind: 'PSS2A', group: 'PSS', params: {} }],
    };
    useSessionStore.setState({ engine: 'andes' });
    render(
      withQueryClient(
        <AlterSpecForm spec={{ ...blankAlterSpec(), model: 'PSS2A' }} onChange={() => {}} />,
      ),
    );
    expect(useAlterableParamsMock).toHaveBeenCalledWith(null);
    expect(useAlterableParamsMock).not.toHaveBeenCalledWith('PSS2A');
    expect(screen.getByRole('option', { name: 'PSS2A (PSS)' })).toBeDisabled();
    expect(screen.getByTestId('alter-model-lacked')).toHaveTextContent(
      'ANDES has no model named PSS2A, so its runs cannot act on it.',
    );
  });

  it('flags missing src as required', async () => {
    let validity: Record<string, string> = {};
    render(
      withQueryClient(
        <AlterSpecForm
          spec={{ ...blankAlterSpec(), model: 'PQ', dev_idx: 'L1', src: '' }}
          onChange={() => {}}
          onValidityChange={(errs) => {
            validity = errs;
          }}
        />,
      ),
    );
    await waitFor(() => {
      expect(validity.src).toBe('Required');
    });
  });
});
