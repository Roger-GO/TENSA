/** A parameter of an element that changes. What can be changed is the server's answer. */
import { useMemo, useState } from 'react';
import type { ParameterSpec } from '@/api/types';
import { useAlterableParams, useCurrentTopology, useTopologySchema } from '@/api/queries';
import type { ChangeMethod } from '@/lib/disturbances';
import type { DisturbanceFieldsProps } from './FaultForm';
import { headingOf, parameterElements } from './disturbedElements';
import { ElementField, NumberField, SelectField } from './fields';
import { METHOD_CHOICES, notANumber, problems, timeProblem, useReportErrors } from './formChecks';

/** The status of an element, which the form of a trip changes. */
const STATUS = 'u';

export function ParameterForm({
  spec,
  onChange,
  onValidityChange,
}: DisturbanceFieldsProps<ParameterSpec>) {
  const topology = useCurrentTopology();
  const headings = useMemo(() => parameterElements(topology), [topology]);
  const [picked, setPicked] = useState<string | null>(null);
  const heading =
    headings.find((one) => one.value === picked) ?? headingOf(headings, spec.target) ?? headings[0];
  // Two models can be under one heading (the generators), so the element says which it is.
  const model =
    (heading?.elements.find((one) => one.key === spec.target) ?? heading?.elements[0])?.entry
      .kind ?? null;
  const known = useTopologySchema().data?.models[model ?? ''];
  const alterable = useAlterableParams(model);
  const params = (alterable.data?.params ?? []).filter((name) => name !== STATUS);
  const about = known?.find((meta) => meta.name === spec.param);
  const method = spec.method ?? '=';
  const errors = useMemo(
    () =>
      problems({
        target: spec.target === '' ? 'Pick one' : undefined,
        param: spec.param === '' ? 'Pick a parameter' : undefined,
        value:
          notANumber(spec.value) ??
          (method === '/' && spec.value === 0 ? 'Must not be 0' : undefined),
        t: timeProblem(spec.t),
      }),
    [spec, method],
  );
  useReportErrors(errors, onValidityChange);
  const choices = params.map((name) => ({ value: name, label: name }));
  if (spec.param !== '' && !params.includes(spec.param)) {
    choices.push({ value: spec.param, label: spec.param });
  }
  const unit = about?.unit != null && method !== '*' && method !== '/' ? ` (${about.unit})` : '';

  return (
    <div data-testid="parameter-form" className="flex flex-col gap-3">
      <SelectField
        id="parameter-heading"
        label="What"
        value={heading?.value ?? ''}
        choices={headings}
        placeholder={headings.length === 0 ? 'The case is empty' : undefined}
        disabled={headings.length === 0}
        onChange={(next) => {
          setPicked(next);
          onChange({ ...spec, target: '', param: '' });
        }}
        hint="What a load draws is set with a load change, in MW and MVAr."
      />
      <ElementField
        id="parameter-element"
        label={heading?.label ?? 'Element'}
        elements={heading?.elements ?? []}
        value={spec.target}
        none="The case has none"
        onChange={(target) => onChange({ ...spec, target })}
        error={errors.target}
      />
      <SelectField
        id="parameter-name"
        label="Parameter"
        value={spec.param}
        choices={choices}
        placeholder={
          alterable.isLoading
            ? 'Reading the parameters'
            : choices.length === 0
              ? 'It has none that a run can change'
              : 'Pick a parameter'
        }
        disabled={choices.length === 0}
        onChange={(param) => onChange({ ...spec, param })}
        error={errors.param}
        hint={about?.info ?? undefined}
      />
      <SelectField
        id="parameter-method"
        label="Change"
        value={method}
        choices={METHOD_CHOICES}
        onChange={(next) => onChange({ ...spec, method: next as ChangeMethod })}
      />
      <NumberField
        id="parameter-value"
        label={`Value${unit}`}
        value={spec.value}
        onChange={(value) => onChange({ ...spec, value })}
        error={errors.value}
      />
      <NumberField
        id="parameter-t"
        label="At (s)"
        value={spec.t}
        onChange={(t) => onChange({ ...spec, t })}
        error={errors.t}
      />
    </div>
  );
}
