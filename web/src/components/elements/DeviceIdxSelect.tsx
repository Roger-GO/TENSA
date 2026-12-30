import { useCurrentTopology } from '@/api/queries';
import { cn } from '@/lib/cn';
import { devicesReferredTo } from '@/lib/topology';
import { targetNoun } from './elementValues';

/**
 * DeviceIdxSelect: the devices of the case that a param can name, for the ones
 * that name neither a bus, a static generator nor a machine: the exciter of a
 * stabilizer (`avr`), the converter of an electrical control (`reg`), the two
 * nodes of a DC line. `target` is the ANDES group or model the schema says the
 * param refers to.
 *
 * A case that has none gets a disabled list and a line that says what to add
 * first, or, for a param that can be left out, that there is none.
 */
export interface DeviceIdxSelectProps {
  target: string;
  /** The idx of the chosen device, or an empty string. */
  value: string;
  onChange: (value: string) => void;
  required?: boolean;
  id?: string;
  'aria-describedby'?: string;
  /** The form refused the value: set once a submit found the field empty or unusable. */
  'aria-invalid'?: boolean;
  className?: string;
}

/** "an exciter", "a DC node". */
function withArticle(noun: string): string {
  return `${/^[aeiou]/i.test(noun) ? 'an' : 'a'} ${noun}`;
}

export function DeviceIdxSelect({
  target,
  value,
  onChange,
  required,
  id,
  className,
  'aria-describedby': ariaDescribedBy,
  'aria-invalid': ariaInvalid,
}: DeviceIdxSelectProps) {
  const devices = devicesReferredTo(useCurrentTopology(), target);
  const noun = targetNoun(target);
  if (devices.length === 0) {
    return (
      <div className="flex flex-col gap-1">
        <select
          id={id}
          aria-describedby={ariaDescribedBy}
          disabled
          data-testid="device-idx-select"
          className={cn(
            'bg-background border-border h-7 rounded border px-2 font-mono text-xs',
            'text-muted-foreground',
            className,
          )}
        >
          <option>—</option>
        </select>
        <p className="text-muted-foreground text-[10px]">
          {required ? `Add ${withArticle(noun)} first.` : `The case has no ${noun}.`}
        </p>
      </div>
    );
  }
  return (
    <select
      id={id}
      aria-describedby={ariaDescribedBy}
      aria-invalid={ariaInvalid ? true : undefined}
      value={value}
      required={required}
      onChange={(e) => onChange(e.target.value)}
      data-testid="device-idx-select"
      className={cn(
        'bg-background h-7 max-w-full rounded border px-2 font-mono text-xs',
        ariaInvalid ? 'border-danger' : 'border-border',
        className,
      )}
    >
      <option value="" disabled={required}>
        {required ? 'Pick one…' : 'None'}
      </option>
      {devices.map((device) => {
        const idx = String(device.idx);
        return (
          <option key={`${device.kind}-${idx}`} value={idx}>
            {device.kind}-{idx}: {device.name}
          </option>
        );
      })}
    </select>
  );
}
