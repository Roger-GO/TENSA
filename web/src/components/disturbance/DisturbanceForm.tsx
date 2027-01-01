/**
 * One disturbance as a form: what happens, then the fields of that. The kinds are TENSA's,
 * and each is understood by every engine that simulates in time, so the form asks for no
 * engine and changes with none.
 */
import type { DisturbanceSpec } from '@/api/types';
import { blankFault, blankTrip, isSwitching } from '@/lib/disturbances';
import { cn } from '@/lib/cn';
import { FaultForm } from './FaultForm';
import { SelectField } from './fields';
import { type FormErrors } from './formChecks';
import { LoadChangeForm } from './LoadChangeForm';
import { ParameterForm } from './ParameterForm';
import { ReferenceForm } from './ReferenceForm';
import { TripForm, type TripSpec } from './TripForm';

const BLANKS = {
  fault: () => blankFault(),
  trip: () => blankTrip(),
  load: (): DisturbanceSpec => ({
    kind: 'load_step',
    target: '',
    t: 1,
    p_mw: Number.NaN,
    q_mvar: Number.NaN,
  }),
  reference: (): DisturbanceSpec => ({
    kind: 'setpoint',
    target: '',
    t: 1,
    signal: 'p_ref',
    method: '+',
    value: Number.NaN,
  }),
  parameter: (): DisturbanceSpec => ({
    kind: 'set',
    target: '',
    t: 1,
    param: '',
    method: '=',
    value: Number.NaN,
  }),
};

type FormKind = keyof typeof BLANKS;

const KINDS: readonly { value: FormKind; label: string }[] = [
  { value: 'fault', label: 'Fault at a bus' },
  { value: 'trip', label: 'Trip or reconnection' },
  { value: 'load', label: 'Load change' },
  { value: 'reference', label: 'Reference change of a generator' },
  { value: 'parameter', label: 'Parameter change' },
];

function formOf(spec: DisturbanceSpec): FormKind {
  switch (spec.kind) {
    case 'bus_fault':
      return 'fault';
    case 'load_step':
      return 'load';
    case 'setpoint':
      return 'reference';
    case 'set':
      return isSwitching(spec) ? 'trip' : 'parameter';
    default:
      return 'trip';
  }
}

export interface DisturbanceFormProps {
  /** The draft, which the dialog holds. */
  spec: DisturbanceSpec;
  onChange: (next: DisturbanceSpec) => void;
  /** What is wrong with it, by field; empty for one that can be added. */
  onValidityChange?: (errors: FormErrors) => void;
  /** A disturbance that is edited keeps its kind. */
  hideKindPicker?: boolean;
  className?: string;
}

export function DisturbanceForm({
  spec,
  onChange,
  onValidityChange,
  hideKindPicker = false,
  className,
}: DisturbanceFormProps) {
  const kind = formOf(spec);
  const fields = { onChange, onValidityChange };
  return (
    <div data-testid="disturbance-form" className={cn('flex flex-col gap-3', className)}>
      {hideKindPicker ? null : (
        <SelectField
          id="disturbance-kind"
          label="What happens"
          value={kind}
          choices={KINDS}
          onChange={(next) => onChange(BLANKS[next as FormKind]())}
        />
      )}
      {spec.kind === 'bus_fault' ? <FaultForm spec={spec} {...fields} /> : null}
      {kind === 'trip' ? <TripForm spec={spec as TripSpec} {...fields} /> : null}
      {spec.kind === 'load_step' ? <LoadChangeForm spec={spec} {...fields} /> : null}
      {spec.kind === 'setpoint' ? <ReferenceForm spec={spec} {...fields} /> : null}
      {spec.kind === 'set' && kind === 'parameter' ? (
        <ParameterForm spec={spec} {...fields} />
      ) : null}
    </div>
  );
}
