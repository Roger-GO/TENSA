import { cn } from '@/lib/cn';

/**
 * What is said under ``xf`` of a fault that is close to a bolted one (``xf < 0.01``). Every
 * engine takes such a fault, zero included, and most runs with one go through. A fixed step
 * can still fail to converge on one, mostly beside a generator or an inverter, so the form
 * says what to change if that happens. It never blocks the fault: a published case is often
 * a bolted one.
 */

export interface BoltedFaultWarningProps {
  /** Current xf value from the FaultSpec form. May be NaN if the user has
   * cleared the field; we treat NaN as "no warning" (the field is invalid
   * and the form's own field-level error already covers it). */
  xf: number;
  className?: string;
}

/** Warning threshold. Values strictly below this get the advisory. */
export const BOLTED_FAULT_XF_THRESHOLD = 0.01;

export function BoltedFaultWarning({ xf, className }: BoltedFaultWarningProps) {
  // NaN guard: if xf is not a finite number the FaultSpecForm itself shows a
  // field-level "Enter a finite number" error; no need to also show this
  // banner. (NaN < 0.01 is false in JS so this is mostly defensive.)
  if (!Number.isFinite(xf)) return null;
  if (xf >= BOLTED_FAULT_XF_THRESHOLD) return null;

  return (
    <div
      role="alert"
      data-testid="bolted-fault-warning"
      className={cn(
        'border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300',
        'flex flex-col gap-1 rounded border px-2 py-1.5 text-[11px] leading-snug',
        className,
      )}
    >
      <span className="font-medium">Close to a bolted fault</span>
      <span>
        The run takes it, but a fixed step may fail to converge on it. If the run stops early, use a
        smaller step or set xf to 0.01 or more.
      </span>
    </div>
  );
}
