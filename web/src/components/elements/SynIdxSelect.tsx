import { useCurrentTopology } from '@/api/queries';
import { cn } from '@/lib/cn';
import { isMachine } from '@/lib/modelGroups';

/**
 * SynIdxSelect: dropdown of the synchronous machines of the case, of any model
 * (`isMachine`), used by ElementForm for any param marked `kind: 'syn_idx'`. Such params
 * are the exciter/governor `syn` link, which attaches a controller to the
 * dynamic machine it regulates. Each option is `"<kind>-<idx>: <name>"`.
 *
 * Empty state: when the system has no synchronous machines yet, renders a
 * disabled select + an "Add a synchronous machine first" hint (an
 * exciter/governor cannot exist without a machine to attach to). Mirrors
 * GenIdxSelect / BusIdxSelect.
 */
export interface SynIdxSelectProps {
  /** ANDES idx of the currently-chosen synchronous machine, or empty string. */
  value: string;
  onChange: (value: string) => void;
  required?: boolean;
  id?: string;
  'aria-describedby'?: string;
  /** The form refused the value: set once a submit found the field empty or unusable. */
  'aria-invalid'?: boolean;
  className?: string;
}

export function SynIdxSelect({
  value,
  onChange,
  required,
  id,
  className,
  'aria-describedby': ariaDescribedBy,
  'aria-invalid': ariaInvalid,
}: SynIdxSelectProps) {
  const topology = useCurrentTopology();
  const machines = (topology?.generators ?? []).filter(isMachine);
  if (machines.length === 0) {
    return (
      <div className="flex flex-col gap-1">
        <select
          id={id}
          aria-describedby={ariaDescribedBy}
          disabled
          data-testid="syn-idx-select"
          className={cn(
            'bg-background border-border h-7 rounded border px-2 font-mono text-xs',
            'text-muted-foreground',
            className,
          )}
        >
          <option>—</option>
        </select>
        <p className="text-muted-foreground text-[10px]">Add a synchronous machine first.</p>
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
      data-testid="syn-idx-select"
      className={cn(
        'bg-background h-7 rounded border px-2 font-mono text-xs',
        ariaInvalid ? 'border-danger' : 'border-border',
        className,
      )}
    >
      {/* A param that can be left out can be emptied again. */}
      <option value="" disabled={required !== false}>
        {required === false ? 'None' : 'Pick a machine…'}
      </option>
      {machines.map((g) => {
        const idx = String(g.idx);
        return (
          <option key={`${g.kind}-${idx}`} value={idx}>
            {g.kind}-{idx}: {g.name}
          </option>
        );
      })}
    </select>
  );
}
