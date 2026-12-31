/** A reference of a generating unit that changes: of its governor or of its exciter. */
import { useMemo } from 'react';
import type { SetpointSpec } from '@/api/types';
import { useCurrentTopology } from '@/api/queries';
import { SIGNAL_LABELS, signalUnit, type ChangeMethod } from '@/lib/disturbances';
import type { DisturbanceFieldsProps } from './FaultForm';
import { unitsOf } from './disturbedElements';
import { ElementField, NumberField, SelectField } from './fields';
import { METHOD_CHOICES, notANumber, problems, timeProblem, useReportErrors } from './formChecks';

const SIGNALS = Object.entries(SIGNAL_LABELS).map(([value, label]) => ({ value, label }));

export function ReferenceForm({
  spec,
  onChange,
  onValidityChange,
}: DisturbanceFieldsProps<SetpointSpec>) {
  const topology = useCurrentTopology();
  const units = useMemo(() => unitsOf(topology), [topology]);
  const method = spec.method ?? '=';
  const baseMva = topology?.base_mva ?? null;
  const { unit, perUnit } = signalUnit(spec.signal, method, baseMva);
  const errors = useMemo(
    () =>
      problems({
        target: spec.target === '' ? 'Pick a generator' : undefined,
        value:
          notANumber(spec.value) ??
          (method === '/' && spec.value === 0 ? 'Must not be 0' : undefined),
        t: timeProblem(spec.t),
      }),
    [spec, method],
  );
  useReportErrors(errors, onValidityChange);
  // The number typed stays as it is where its unit changes with the reference or the method.
  const shown = Number((spec.value * perUnit).toPrecision(12));
  const change = (more: Partial<Pick<SetpointSpec, 'signal' | 'method'>>) => {
    const next = { ...spec, method, ...more };
    onChange({ ...next, value: shown / signalUnit(next.signal, next.method, baseMva).perUnit });
  };

  return (
    <div data-testid="reference-form" className="flex flex-col gap-3">
      <ElementField
        id="reference-element"
        label="Generator"
        elements={units}
        value={spec.target}
        none="The case has no generator"
        onChange={(target) => onChange({ ...spec, target })}
        error={errors.target}
      />
      <SelectField
        id="reference-signal"
        label="Reference"
        value={spec.signal}
        choices={SIGNALS}
        onChange={(signal) => change({ signal: signal as SetpointSpec['signal'] })}
      />
      <SelectField
        id="reference-method"
        label="Change"
        value={method}
        choices={METHOD_CHOICES}
        onChange={(next) => change({ method: next as ChangeMethod })}
        hint={
          method === '='
            ? 'Engines keep a reference with different offsets. To compare two of them, increase or decrease it.'
            : undefined
        }
      />
      <NumberField
        id="reference-value"
        label={unit === '' ? 'Factor' : `Amount (${unit})`}
        value={shown}
        onChange={(value) => onChange({ ...spec, value: value / perUnit })}
        error={errors.value}
      />
      <NumberField
        id="reference-t"
        label="At (s)"
        value={spec.t}
        onChange={(t) => onChange({ ...spec, t })}
        error={errors.t}
      />
    </div>
  );
}
