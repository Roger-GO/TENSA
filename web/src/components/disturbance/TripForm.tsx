/**
 * An element that goes out of service, or comes back. It says what the element is to be, so
 * one that is out already is left out. A load is disconnected with a load change.
 */
import { useMemo, useState } from 'react';
import type { DisturbanceSpec } from '@/api/types';
import { useCurrentTopology } from '@/api/queries';
import type { DisturbanceFieldsProps } from './FaultForm';
import { headingOf, switchedElements } from './disturbedElements';
import { ElementField, NumberField, SelectField } from './fields';
import { problems, timeProblem, useReportErrors } from './formChecks';

export type TripSpec = Extract<
  DisturbanceSpec,
  { kind: 'branch_trip' | 'branch_close' | 'gen_trip' | 'set' }
>;

const closes = (spec: TripSpec) =>
  spec.kind === 'branch_close' || (spec.kind === 'set' && spec.value !== 0);

/** The disturbance that takes `target` out or puts it back, by what it is. */
function switching(heading: string, target: string, back: boolean, t: number): TripSpec {
  if (heading === 'generators') return { kind: 'gen_trip', target, t };
  if (heading === 'lines' || heading === 'transformers') {
    return { kind: back ? 'branch_close' : 'branch_trip', target, t };
  }
  return { kind: 'set', target, param: 'u', value: back ? 1 : 0, t };
}

export function TripForm({ spec, onChange, onValidityChange }: DisturbanceFieldsProps<TripSpec>) {
  const topology = useCurrentTopology();
  const headings = useMemo(() => switchedElements(topology), [topology]);
  const [picked, setPicked] = useState<string | null>(null);
  const heading =
    headings.find((one) => one.value === picked) ?? headingOf(headings, spec.target) ?? headings[0];
  const errors = useMemo(
    () =>
      problems({
        target: spec.target === '' ? 'Pick one' : undefined,
        t: timeProblem(spec.t),
      }),
    [spec],
  );
  useReportErrors(errors, onValidityChange);
  const back = closes(spec);

  return (
    <div data-testid="trip-form" className="flex flex-col gap-3">
      <SelectField
        id="trip-heading"
        label="What"
        value={heading?.value ?? ''}
        choices={headings}
        placeholder={headings.length === 0 ? 'The case has nothing to switch' : undefined}
        disabled={headings.length === 0}
        onChange={(next) => {
          setPicked(next);
          onChange(switching(next, '', back, spec.t));
        }}
        hint="To disconnect a load, set it to 0 MW and 0 MVAr with a load change."
      />
      <ElementField
        id="trip-element"
        label={heading?.label ?? 'Element'}
        elements={heading?.elements ?? []}
        value={spec.target}
        none="The case has none"
        onChange={(target) => onChange(switching(heading?.value ?? '', target, back, spec.t))}
        error={errors.target}
      />
      {heading?.value === 'generators' ? null : (
        <SelectField
          id="trip-action"
          label="Action"
          value={back ? 'back' : 'out'}
          choices={[
            { value: 'out', label: 'Take out of service' },
            { value: 'back', label: 'Put back in service' },
          ]}
          onChange={(next) =>
            onChange(switching(heading?.value ?? '', spec.target, next === 'back', spec.t))
          }
        />
      )}
      <NumberField
        id="trip-t"
        label="At (s)"
        value={spec.t}
        onChange={(t) => onChange({ ...spec, t })}
        error={errors.t}
      />
    </div>
  );
}
