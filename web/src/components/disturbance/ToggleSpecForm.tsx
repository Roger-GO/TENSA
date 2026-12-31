import { useEffect, useMemo } from 'react';
import type { ToggleSpec } from '@/api/types';
import { useCurrentTopology } from '@/api/queries';
import { cn } from '@/lib/cn';
import { lackedText } from '@/lib/kindEngines';
import { isMachine, isStaticGenerator } from '@/lib/modelGroups';
import { devicesOfModel } from '@/lib/topology';
import { useEngineLacks } from '@/lib/useEngineLacks';
import { useSessionStore } from '@/store/session';
import { withModelsOfCase, type ModelOption } from './caseModels';
import { useNumberText } from './useNumberText';

/**
 * ToggleSpecForm — fields for the substrate's ``ToggleSpec`` shape (see
 * ``server/src/tensa/core/disturbance.py``):
 *
 * - ``model``: the name of the model. The picker lists the parts of the network
 *   and every other model the open case has a device of.
 * - ``dev_idx``: ANDES idx of the device. Filtered from the active
 *   topology by the chosen ``model``.
 * - ``t``: time the toggle fires (seconds, must be ≥ 0).
 *
 * NOTE: the plan's prose uses ``dev`` for the field name; the substrate
 * uses ``dev_idx``. This form follows the substrate.
 */

/** The parts of the network, which are offered whatever the case holds. */
const NETWORK_MODELS: ReadonlyArray<{ value: string; label: string }> = [
  { value: 'Line', label: 'Line' },
  { value: 'PV', label: 'Generator' },
  { value: 'Slack', label: 'Grid or reference generator' },
  { value: 'PQ', label: 'Load' },
  { value: 'ZIP', label: 'ZIP load' },
  { value: 'Shunt', label: 'Shunt' },
];

export interface ToggleSpecFormProps {
  spec: ToggleSpec;
  onChange: (next: ToggleSpec) => void;
  onValidityChange?: (errors: Record<string, string>) => void;
  /**
   * The device kinds the session's engine takes a toggle on: branches (a line
   * trip) and generators (a generator trip). Unset offers every model, as an
   * ANDES session does.
   */
  allowedTargets?: ReadonlySet<'branch' | 'generator'>;
  className?: string;
}

/**
 * Look up the topology bucket(s) that hold devices of ``model``. Returns
 * an array of ``TopologyEntry`` arrays so the dropdown can list them all
 * — generators live in the ``generators`` bucket regardless of subtype.
 */
function devicesForModel(
  topology: ReturnType<typeof useCurrentTopology>,
  model: string,
): Array<{ idx: string; name: string }> {
  return devicesOfModel(topology, model).map((e) => ({ idx: String(e.idx), name: e.name }));
}

/** The models a toggle can name: all of them, or the ones the engine's targets keep. */
function modelsForTargets(
  targets: ReadonlySet<'branch' | 'generator'> | undefined,
  topology: ReturnType<typeof useCurrentTopology>,
  current: string,
): ReadonlyArray<ModelOption> {
  if (targets === undefined) return withModelsOfCase(NETWORK_MODELS, topology, { current });
  const branches = targets.has('branch');
  const generators = targets.has('generator');
  return withModelsOfCase(
    NETWORK_MODELS.filter((m) => {
      if (m.value === 'Line') return branches;
      return isStaticGenerator({ kind: m.value }) && generators;
    }),
    topology,
    { keep: (entry) => generators && (isMachine(entry) || isStaticGenerator(entry)), current },
  );
}

export function ToggleSpecForm({
  spec,
  onChange,
  onValidityChange,
  allowedTargets,
  className,
}: ToggleSpecFormProps) {
  const topology = useCurrentTopology();
  const engine = useSessionStore((s) => s.engine);
  const engineLacks = useEngineLacks();
  const devices = useMemo(() => devicesForModel(topology, spec.model), [topology, spec.model]);
  const [tText, setTText] = useNumberText(spec.t);
  const models = useMemo(
    () => modelsForTargets(allowedTargets, topology, spec.model),
    [allowedTargets, topology, spec.model],
  );
  // Said of the models the case has a device of: of the others there is nothing to pick.
  const lacked = lackedText(
    engine,
    models
      .map((m) => m.value)
      .filter((model) => engineLacks(model) && devicesForModel(topology, model).length > 0),
  );

  const errors = useMemo(() => {
    const out: Record<string, string> = {};
    if (!spec.model) out.model = 'Required';
    if (!spec.dev_idx || String(spec.dev_idx).length === 0) {
      out.dev_idx = 'Required';
    }
    if (!Number.isFinite(spec.t)) out.t = 'Enter a finite number';
    else if (spec.t < 0) out.t = 'Must be ≥ 0';
    return out;
  }, [spec]);

  useEffect(() => {
    onValidityChange?.(errors);
  }, [errors, onValidityChange]);

  const setT = (text: string) => {
    setTText(text);
    const trimmed = text.trim();
    if (trimmed.length === 0) {
      onChange({ ...spec, t: Number.NaN });
      return;
    }
    onChange({ ...spec, t: Number(trimmed) });
  };

  return (
    <div data-testid="toggle-spec-form" className={cn('flex flex-col gap-3', className)}>
      <div className="flex flex-col gap-1">
        <label htmlFor="toggle-model" className="text-muted-foreground text-xs font-medium">
          Model
        </label>
        <select
          id="toggle-model"
          data-testid="toggle-model"
          value={spec.model}
          onChange={(e) => onChange({ ...spec, model: e.target.value, dev_idx: '' })}
          className="bg-background border-border h-7 rounded border px-2 text-xs"
        >
          {models.map((m) => (
            <option key={m.value} value={m.value} disabled={engineLacks(m.value)}>
              {m.label}
            </option>
          ))}
        </select>
        {lacked !== null ? (
          <p data-testid="toggle-model-lacked" className="text-muted-foreground text-[10px]">
            {lacked}
          </p>
        ) : null}
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor="toggle-dev-idx" className="text-muted-foreground text-xs font-medium">
          Device
        </label>
        <select
          id="toggle-dev-idx"
          data-testid="toggle-dev-idx"
          value={String(spec.dev_idx ?? '')}
          onChange={(e) => {
            const v = e.target.value;
            // Coerce numeric idxes back to int — ANDES exact-type-matches
            // dev_idx against the model's idx values, which are integers
            // for Bus, Line, generators, etc.
            onChange({ ...spec, dev_idx: /^-?\d+$/.test(v) ? Number(v) : v });
          }}
          className={cn(
            'bg-background border-border h-7 rounded border px-2 font-mono text-xs',
            errors.dev_idx ? 'border-danger' : '',
          )}
          disabled={devices.length === 0}
        >
          <option value="" disabled>
            {devices.length === 0 ? `No ${spec.model}s in topology` : 'Pick a device…'}
          </option>
          {devices.map((d) => (
            <option key={d.idx} value={d.idx}>
              {d.idx}: {d.name}
            </option>
          ))}
        </select>
        {errors.dev_idx ? (
          <span role="alert" data-testid="error-toggle-dev-idx" className="text-danger text-[10px]">
            {errors.dev_idx}
          </span>
        ) : null}
      </div>

      <div className="flex flex-col gap-1">
        <label htmlFor="toggle-t" className="text-muted-foreground text-xs font-medium">
          Toggle at (t, s)
        </label>
        <input
          id="toggle-t"
          data-testid="field-toggle-t"
          type="text"
          inputMode="decimal"
          value={tText}
          onChange={(e) => setT(e.target.value)}
          className={cn(
            'bg-background border-border h-7 rounded border px-2 font-mono text-xs',
            errors.t ? 'border-danger' : '',
          )}
        />
        {errors.t ? (
          <span role="alert" data-testid="error-toggle-t" className="text-danger text-[10px]">
            {errors.t}
          </span>
        ) : null}
      </div>
    </div>
  );
}
