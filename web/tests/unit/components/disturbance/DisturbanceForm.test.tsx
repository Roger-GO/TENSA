/**
 * <DisturbanceForm />: what each kind asks for, and the disturbance it makes. The form is held
 * by its state here, as the dialog holds it, so what a field shows after an edit is tested too.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';

import { DisturbanceForm } from '@/components/disturbance/DisturbanceForm';
import { blankFault, blankTrip } from '@/lib/disturbances';
import type { DisturbanceSpec, TopologySummary } from '@/api/types';
import { DISTURBED_SYSTEM } from '../../helpers/disturbedSystem';

let topology: TopologySummary | null;
let alterable: { data?: { model: string; params: string[] }; isLoading: boolean };
const askedFor = vi.fn((_model: string | null) => alterable);

vi.mock('@/api/queries', async () => ({
  ...(await vi.importActual<typeof import('@/api/queries')>('@/api/queries')),
  useCurrentTopology: () => topology,
  useTopologySchema: () => ({
    data: {
      models: { ESAC6A: [{ name: 'KA', info: 'Regulator gain', unit: 'p.u.', kind: 'number' }] },
    },
  }),
  useAlterableParams: (model: string | null) => askedFor(model),
}));

beforeEach(() => {
  topology = DISTURBED_SYSTEM;
  alterable = { data: { model: 'ESAC6A', params: ['KA', 'TA', 'u'] }, isLoading: false };
  askedFor.mockClear();
});

let spec: DisturbanceSpec;
let errors: Record<string, string>;

function open(initial: DisturbanceSpec) {
  spec = initial;
  errors = {};
  function Held() {
    const [held, setHeld] = useState(initial);
    return (
      <DisturbanceForm
        spec={held}
        onChange={(next) => {
          spec = next;
          setHeld(next);
        }}
        onValidityChange={(next) => {
          errors = next;
        }}
      />
    );
  }
  render(<Held />);
  return userEvent.setup();
}

const options = (label: string) =>
  within(screen.getByLabelText(label))
    .getAllByRole('option')
    .filter((option) => !(option as HTMLOptionElement).disabled)
    .map((option) => option.textContent);

async function retype(user: ReturnType<typeof userEvent.setup>, label: string, text: string) {
  await user.clear(screen.getByLabelText(label));
  await user.type(screen.getByLabelText(label), text);
}

describe('what happens', () => {
  it('is offered in the words of the system, and no engine is named', () => {
    open(blankFault());
    expect(options('What happens')).toEqual([
      'Fault at a bus',
      'Trip or reconnection',
      'Load change',
      'Reference change of a generator',
      'Parameter change',
    ]);
    expect(screen.getByTestId('disturbance-form')).not.toHaveTextContent(
      /ANDES|Sienna|VeraGrid|toggle|alter/i,
    );
  });

  it('starts afresh when another is chosen', async () => {
    const user = open(blankFault('bus:7'));
    await user.selectOptions(screen.getByLabelText('What happens'), 'Load change');
    expect(spec).toMatchObject({ kind: 'load_step', target: '' });
    expect(screen.getByTestId('load-form')).toBeInTheDocument();
    expect(screen.queryByTestId('fault-form')).toBeNull();
  });
});

describe('a fault', () => {
  it('is on a bus, by its key', async () => {
    const user = open(blankFault());
    expect(errors.bus).toBe('Pick a bus');
    await user.selectOptions(screen.getByLabelText('Bus'), '7');
    expect(spec).toEqual({
      kind: 'bus_fault',
      bus: 'bus:7',
      t_on: 1,
      t_clear: 1.1,
      r_pu: 0,
      x_pu: 0.05,
    });
    expect(errors).toEqual({});
  });

  it('is cleared after it is applied', async () => {
    const user = open(blankFault('bus:7'));
    await retype(user, 'Fault cleared at (s)', '0.5');
    expect(screen.getByTestId('error-fault-clear')).toHaveTextContent(
      'Must be later than the time the fault is applied',
    );
    await retype(user, 'Fault cleared at (s)', '1.3');
    expect(spec).toMatchObject({ t_clear: 1.3 });
    expect(errors).toEqual({});
  });

  it('lets a number be cleared and typed again, and takes no negative impedance', async () => {
    const user = open(blankFault('bus:7'));
    await user.clear(screen.getByLabelText('Fault reactance (pu)'));
    expect(screen.getByLabelText('Fault reactance (pu)')).toHaveValue('');
    expect(errors.x_pu).toBe('Enter a number');
    await user.type(screen.getByLabelText('Fault reactance (pu)'), '-1');
    expect(errors.x_pu).toBe('Must be 0 or more');
  });
});

describe('what is out of service', () => {
  it('comes after the rest and is marked, for a bus and for any other element', async () => {
    const [first, ...others] = DISTURBED_SYSTEM.lines;
    topology = {
      ...DISTURBED_SYSTEM,
      buses: DISTURBED_SYSTEM.buses.map((bus) => ({ ...bus, in_service: bus.idx !== 1 })),
      lines: [{ ...first!, in_service: false }, ...others],
    };
    const user = open(blankFault());
    expect(options('Bus')).toEqual(['7: 3', '1: 1 (out of service)']);
    await user.selectOptions(screen.getByLabelText('What happens'), 'Trip or reconnection');
    expect(options('Line')).toEqual(['L5', 'North (idx L4), out of service']);
  });
});

describe('a trip', () => {
  it('is of a line, a transformer, a unit or any device of the case', async () => {
    const user = open(blankTrip());
    expect(options('What')).toEqual([
      'Line',
      'Transformer',
      'Generator',
      'Shunt',
      'CIM5BL (motor)',
      'ESAC6A (exciter)',
    ]);
    expect(options('Line')).toEqual(['North (idx L4)', 'L5']);
    await user.selectOptions(screen.getByLabelText('Line'), 'L5');
    expect(spec).toEqual({ kind: 'branch_trip', target: 'branch:1-7-2', t: 1 });
    await user.selectOptions(screen.getByLabelText('Action'), 'back');
    expect(spec).toEqual({ kind: 'branch_close', target: 'branch:1-7-2', t: 1 });
  });

  it('takes a whole unit out, and offers no way back in', async () => {
    const user = open(blankTrip());
    await user.selectOptions(screen.getByLabelText('What'), 'Generator');
    // The machine of unit 1-1 is that unit; the unit with no static generator goes by its own.
    expect(options('Generator')).toEqual(['Hydro (idx 11)', 'M2']);
    await user.selectOptions(screen.getByLabelText('Generator'), 'Hydro (idx 11)');
    expect(spec).toEqual({ kind: 'gen_trip', target: 'gen:1-1', t: 1 });
    expect(screen.queryByLabelText('Action')).toBeNull();
  });

  it('switches any other device by what it is to be', async () => {
    const user = open(blankTrip());
    await user.selectOptions(screen.getByLabelText('What'), 'CIM5BL (motor)');
    await user.selectOptions(screen.getByLabelText('CIM5BL (motor)'), 'Pump (idx MO)');
    expect(spec).toEqual({ kind: 'set', target: 'cim5bl:1', param: 'u', value: 0, t: 1 });
    await user.selectOptions(screen.getByLabelText('Action'), 'back');
    expect(spec).toMatchObject({ value: 1 });
    expect(screen.getByTestId('trip-form')).toBeInTheDocument();
  });

  it('opens on the kind of element it has', () => {
    open({ kind: 'set', target: 'shunt:7-1', param: 'u', value: 0, t: 1 });
    expect(screen.getByLabelText('What')).toHaveValue('shunts');
    expect(screen.getByLabelText('Shunt')).toHaveValue('shunt:7-1');
  });
});

describe('a load change', () => {
  const blank: DisturbanceSpec = {
    kind: 'load_step',
    target: '',
    t: 1,
    p_mw: Number.NaN,
    q_mvar: Number.NaN,
  };

  it('starts from what the load draws, in MW and MVAr', async () => {
    const user = open(blank);
    expect(options('Load')).toEqual(['Town (idx PQ_1)']);
    await user.selectOptions(screen.getByLabelText('Load'), 'Town (idx PQ_1)');
    expect(screen.getByLabelText('New active power (MW)')).toHaveValue('80');
    expect(screen.getByLabelText('New reactive power (MVAr)')).toHaveValue('20');
    expect(screen.getByTestId('hint-load-element')).toHaveTextContent(
      'The case has it at 80 MW and 20 MVAr. With 0 and 0 it is disconnected.',
    );
    await retype(user, 'New active power (MW)', '95');
    expect(spec).toEqual({ kind: 'load_step', target: 'load:7-1', t: 1, p_mw: 95, q_mvar: 20 });
    expect(errors).toEqual({});
  });

  it('is said to have no load where the case has none', () => {
    topology = { ...DISTURBED_SYSTEM, loads: [] };
    open(blank);
    expect(screen.getByLabelText('Load')).toBeDisabled();
    expect(screen.getByLabelText('Load')).toHaveTextContent('The case has no load');
  });
});

describe('a reference change', () => {
  const blank: DisturbanceSpec = {
    kind: 'setpoint',
    target: 'gen:1-1',
    t: 1,
    signal: 'p_ref',
    method: '+',
    value: Number.NaN,
  };

  it('is typed in MW and held per unit', async () => {
    const user = open(blank);
    await user.type(screen.getByLabelText('Amount (MW)'), '12.5');
    expect(screen.getByLabelText('Amount (MW)')).toHaveValue('12.5');
    expect(spec).toMatchObject({ value: 0.125 });
  });

  it('keeps the number typed where its unit changes', async () => {
    const user = open({ ...blank, value: 0.02 });
    await user.selectOptions(screen.getByLabelText('Reference'), 'Voltage reference');
    expect(screen.getByLabelText('Amount (pu)')).toHaveValue('2');
    expect(spec).toMatchObject({ signal: 'v_ref', value: 2 });
    await user.selectOptions(screen.getByLabelText('Change'), 'Divide by');
    expect(screen.getByLabelText('Factor')).toHaveValue('2');
    await retype(user, 'Factor', '0');
    expect(errors.value).toBe('Must not be 0');
  });

  it('says what a reference set to a value does in two engines', async () => {
    const user = open(blank);
    expect(screen.queryByTestId('hint-reference-method')).toBeNull();
    await user.selectOptions(screen.getByLabelText('Change'), 'Set to');
    expect(screen.getByTestId('hint-reference-method')).toHaveTextContent(/different offsets/);
  });
});

describe('a parameter change', () => {
  const blank: DisturbanceSpec = {
    kind: 'set',
    target: '',
    t: 1,
    param: '',
    method: '=',
    value: Number.NaN,
  };

  it('is of a parameter the element has, told by what it is', async () => {
    const user = open(blank);
    expect(options('What')).toEqual([
      'Line',
      'Transformer',
      'Generator',
      'Shunt',
      'Bus',
      'CIM5BL (motor)',
      'ESAC6A (exciter)',
      'GENCLS (synchronous machine)',
      'GENSAL (synchronous machine)',
    ]);
    await user.selectOptions(screen.getByLabelText('What'), 'ESAC6A (exciter)');
    expect(askedFor).toHaveBeenLastCalledWith('ESAC6A');
    await user.selectOptions(screen.getByLabelText('ESAC6A (exciter)'), 'E1');
    // The status is a trip, which has a form of its own.
    expect(options('Parameter')).toEqual(['KA', 'TA']);
    await user.selectOptions(screen.getByLabelText('Parameter'), 'KA');
    expect(screen.getByTestId('hint-parameter-name')).toHaveTextContent('Regulator gain');
    await user.type(screen.getByLabelText('Value (p.u.)'), '-0.2');
    expect(spec).toEqual({
      kind: 'set',
      target: 'gen:1-1/exciter',
      t: 1,
      param: 'KA',
      method: '=',
      value: -0.2,
    });
    expect(errors).toEqual({});
  });

  it('waits for the parameters, and says where there are none', () => {
    alterable = { isLoading: true };
    open(blank);
    expect(screen.getByLabelText('Parameter')).toBeDisabled();
    expect(screen.getByLabelText('Parameter')).toHaveTextContent('Reading the parameters');
  });
});
