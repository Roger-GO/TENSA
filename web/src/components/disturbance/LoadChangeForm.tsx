/** What a load draws from a time on, in MW and MVAr. */
import { useMemo } from 'react';
import type { LoadStepSpec, TopologyEntry } from '@/api/types';
import { useCurrentTopology } from '@/api/queries';
import type { DisturbanceFieldsProps } from './FaultForm';
import { loadsOf } from './disturbedElements';
import { ElementField, NumberField } from './fields';
import { notANumber, problems, timeProblem, useReportErrors } from './formChecks';

/** What the case has the load draw; `NaN` where it does not say. */
function drawn(entry: TopologyEntry | undefined, field: 'p_mw' | 'q_mvar'): number {
  const value = entry?.fields?.[field];
  return typeof value === 'number' ? value : Number.NaN;
}

export function LoadChangeForm({
  spec,
  onChange,
  onValidityChange,
}: DisturbanceFieldsProps<LoadStepSpec>) {
  const topology = useCurrentTopology();
  const loads = useMemo(() => loadsOf(topology), [topology]);
  const errors = useMemo(
    () =>
      problems({
        target: spec.target === '' ? 'Pick a load' : undefined,
        p_mw: notANumber(spec.p_mw),
        q_mvar: notANumber(spec.q_mvar),
        t: timeProblem(spec.t),
      }),
    [spec],
  );
  useReportErrors(errors, onValidityChange);
  const entry = loads.find((load) => load.key === spec.target)?.entry;
  const [p, q] = [drawn(entry, 'p_mw'), drawn(entry, 'q_mvar')];

  return (
    <div data-testid="load-form" className="flex flex-col gap-3">
      <ElementField
        id="load-element"
        label="Load"
        elements={loads}
        value={spec.target}
        none="The case has no load"
        onChange={(target) => {
          const next = loads.find((load) => load.key === target)?.entry;
          onChange({ ...spec, target, p_mw: drawn(next, 'p_mw'), q_mvar: drawn(next, 'q_mvar') });
        }}
        error={errors.target}
        hint={
          Number.isNaN(p) || Number.isNaN(q)
            ? undefined
            : `The case has it at ${p} MW and ${q} MVAr. With 0 and 0 it is disconnected.`
        }
      />
      <NumberField
        id="load-p"
        label="New active power (MW)"
        value={spec.p_mw}
        onChange={(p_mw) => onChange({ ...spec, p_mw })}
        error={errors.p_mw}
      />
      <NumberField
        id="load-q"
        label="New reactive power (MVAr)"
        value={spec.q_mvar}
        onChange={(q_mvar) => onChange({ ...spec, q_mvar })}
        error={errors.q_mvar}
      />
      <NumberField
        id="load-t"
        label="At (s)"
        value={spec.t}
        onChange={(t) => onChange({ ...spec, t })}
        error={errors.t}
      />
    </div>
  );
}
