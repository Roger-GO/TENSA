import { cn } from '@/lib/cn';
import { usePflowOptionsStore } from '@/store/pflowOptions';
import { shownSwitch } from '@/lib/pflowOptions';

/**
 * CpfQLimitsSwitch: the "Enforce generator Q limits" box of the two CPF forms
 * (nose curve and QV curve).
 *
 * It is the power-flow options' own switch, not a second one. A continuation
 * starts from a solved power flow, so a curve that holds generators to their
 * limits starts from one that did: the request of the run carries the setting for
 * both, and the server solves the start with it, whatever ran before.
 *
 * Test hooks: ``{idPrefix}-enforce-q-limits`` (the checkbox) and
 * ``{idPrefix}-enforce-q-limits-case-note``.
 */
export interface CpfQLimitsSwitchProps {
  /** Prefix of the element ids, so the two CPF forms do not share one. */
  idPrefix: string;
  className?: string;
}

export function CpfQLimitsSwitch({ idPrefix, className }: CpfQLimitsSwitchProps) {
  const choice = usePflowOptionsStore((s) => s.options.enforceQLimits);
  const caseOwn = usePflowOptionsStore((s) => s.caseSettings.enforceQLimits);
  const setOptions = usePflowOptionsStore((s) => s.setOptions);

  const id = `${idPrefix}-enforce-q-limits`;
  const checked = shownSwitch(choice, caseOwn);

  return (
    <div className={cn('flex flex-col gap-1.5', className)}>
      <label
        htmlFor={id}
        className={cn(
          'flex items-start gap-2',
          'cursor-pointer rounded px-1 py-1',
          'hover:bg-muted/40 transition-colors',
        )}
      >
        <input
          id={id}
          data-testid={id}
          type="checkbox"
          checked={checked}
          onChange={(e) => setOptions({ enforceQLimits: e.target.checked })}
          className={cn(
            'border-border mt-0.5 h-3.5 w-3.5 rounded border',
            'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
          )}
        />
        <span className="flex flex-col">
          <span className="text-foreground text-xs">Enforce generator Q limits</span>
          <span className="text-muted-foreground text-[10px] leading-snug">
            Hold each generator at its Qmin or Qmax from the point where it gets there, and let its
            voltage go. Without it generators supply whatever the curve asks for and the nose comes
            later than the limits allow. This is the same switch as in the power flow options: the
            curve starts from the power flow, so both use it.
          </span>
          {caseOwn === true ? (
            <span
              data-testid={`${id}-case-note`}
              className="text-muted-foreground text-[10px] leading-snug"
            >
              {choice === false
                ? 'The case itself turns this on. Runs go without it while this is unticked.'
                : 'The case itself turns this on. Untick it to run without.'}
            </span>
          ) : null}
        </span>
      </label>
    </div>
  );
}
