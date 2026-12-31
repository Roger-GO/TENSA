/** A three-phase fault at a bus: when it starts, when it is cleared, and through what. */
import { useMemo } from 'react';
import type { BusFaultSpec } from '@/api/types';
import { useCurrentTopology } from '@/api/queries';
import { BusIdxSelect } from '@/components/elements/BusIdxSelect';
import { BoltedFaultWarning } from './BoltedFaultWarning';
import { FieldRow, NumberField } from './fields';
import { notANumber, problems, timeProblem, useReportErrors, type FormErrors } from './formChecks';

export interface DisturbanceFieldsProps<Spec> {
  spec: Spec;
  onChange: (next: Spec) => void;
  onValidityChange?: (errors: FormErrors) => void;
}

const impedanceProblem = (value: number) =>
  notANumber(value) ?? (value < 0 ? 'Must be 0 or more' : undefined);

export function FaultForm({
  spec,
  onChange,
  onValidityChange,
}: DisturbanceFieldsProps<BusFaultSpec>) {
  const buses = useCurrentTopology()?.buses;
  const errors = useMemo(
    () =>
      problems({
        bus: spec.bus === '' ? 'Pick a bus' : undefined,
        t_on: timeProblem(spec.t_on),
        t_clear:
          notANumber(spec.t_clear) ??
          (spec.t_clear <= spec.t_on
            ? 'Must be later than the time the fault is applied'
            : undefined),
        x_pu: impedanceProblem(spec.x_pu),
        r_pu: impedanceProblem(spec.r_pu),
      }),
    [spec],
  );
  useReportErrors(errors, onValidityChange);
  const picked = buses?.find((bus) => bus.key === spec.bus);

  return (
    <div data-testid="fault-form" className="flex flex-col gap-3">
      <FieldRow id="fault-bus" label="Bus" error={errors.bus}>
        <BusIdxSelect
          id="fault-bus"
          value={picked === undefined ? '' : String(picked.idx)}
          required
          onChange={(idx) =>
            onChange({ ...spec, bus: buses?.find((bus) => String(bus.idx) === idx)?.key ?? '' })
          }
        />
      </FieldRow>
      <NumberField
        id="fault-on"
        label="Fault applied at (s)"
        value={spec.t_on}
        onChange={(t_on) => onChange({ ...spec, t_on })}
        error={errors.t_on}
      />
      <NumberField
        id="fault-clear"
        label="Fault cleared at (s)"
        value={spec.t_clear}
        onChange={(t_clear) => onChange({ ...spec, t_clear })}
        error={errors.t_clear}
      />
      <NumberField
        id="fault-x"
        label="Fault reactance (pu)"
        value={spec.x_pu}
        onChange={(x_pu) => onChange({ ...spec, x_pu })}
        error={errors.x_pu}
      />
      <BoltedFaultWarning reactance={spec.x_pu} />
      <NumberField
        id="fault-r"
        label="Fault resistance (pu)"
        value={spec.r_pu}
        onChange={(r_pu) => onChange({ ...spec, r_pu })}
        error={errors.r_pu}
      />
    </div>
  );
}
