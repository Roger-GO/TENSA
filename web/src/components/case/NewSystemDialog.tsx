import { useId, useState } from 'react';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/Input';
import { MAX_BASE_MVA, MAX_FREQ_HZ, USUAL_BASE, type SystemBase } from '@/lib/blankSystem';

/** The frequencies of the grids there are, the usual one first. */
const FREQUENCIES = [60, 50] as const;

/** `text` as a number above zero and at most `most`, or `null`. */
function amount(text: string, most: number): number | null {
  const value = text.trim() === '' ? NaN : Number(text);
  return value > 0 && value <= most ? value : null;
}

/**
 * NewSystemDialog: what a new system is started with, its frequency and its base power.
 * With a system open it also says that the open one goes, so starting a system asks once
 * and not twice. It has a module of its own so that the first screen, which has the
 * button, does not load it.
 */
export interface NewSystemDialogProps {
  open: boolean;
  /**
   * What the new system takes the place of: nothing, a system that was read from a file,
   * which then keeps what it holds, or one that was built here.
   */
  replaces: 'nothing' | 'file' | 'built';
  onCancel: () => void;
  onStart: (base: SystemBase) => void;
}

export function NewSystemDialog({ open, replaces, onCancel, onStart }: NewSystemDialogProps) {
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) onCancel();
      }}
    >
      <DialogContent widthClassName="max-w-md">
        <DialogTitle>New system</DialogTitle>
        <DialogDescription className="mt-2">
          An empty system to build here. Values in per unit are on its base.
        </DialogDescription>
        <NewSystemForm replaces={replaces} onCancel={onCancel} onStart={onStart} />
      </DialogContent>
    </Dialog>
  );
}

/** The fields; they go with the dialog when it closes, so each one opens on the usual values. */
function NewSystemForm({ replaces, onCancel, onStart }: Omit<NewSystemDialogProps, 'open'>) {
  const [frequency, setFrequency] = useState<number | 'other'>(USUAL_BASE.freqHz);
  const [otherText, setOtherText] = useState('');
  const [baseText, setBaseText] = useState(String(USUAL_BASE.baseMva));
  // A field is not called wrong before it was filled in or Start was pressed.
  const [pressed, setPressed] = useState(false);
  const id = useId();

  const freqHz = frequency === 'other' ? amount(otherText, MAX_FREQ_HZ) : frequency;
  const baseMva = amount(baseText, MAX_BASE_MVA);
  const freqProblem = freqHz === null && (pressed || otherText !== '');
  const baseProblem = baseMva === null && (pressed || baseText !== '');

  return (
    <form
      noValidate
      className="mt-4 flex flex-col gap-4 text-sm"
      onSubmit={(event) => {
        event.preventDefault();
        setPressed(true);
        if (freqHz !== null && baseMva !== null) onStart({ freqHz, baseMva });
      }}
    >
      <fieldset className="flex flex-col gap-1.5">
        <legend className="text-muted-foreground mb-1.5 text-xs font-medium">Frequency</legend>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          {FREQUENCIES.map((hz) => (
            <label key={hz} className="flex h-8 items-center gap-1.5">
              <input
                type="radio"
                name={`${id}-frequency`}
                checked={frequency === hz}
                onChange={() => setFrequency(hz)}
              />
              {hz} Hz
            </label>
          ))}
          <label className="flex h-8 items-center gap-1.5">
            <input
              type="radio"
              name={`${id}-frequency`}
              checked={frequency === 'other'}
              onChange={() => setFrequency('other')}
            />
            Another value
          </label>
          {frequency === 'other' ? (
            <span className="flex items-center gap-1.5">
              <Input
                autoFocus
                aria-label="Frequency (Hz)"
                inputMode="decimal"
                value={otherText}
                onChange={setOtherText}
                aria-invalid={freqProblem || undefined}
                aria-describedby={freqProblem ? `${id}-freq-problem` : undefined}
                className="h-8 w-20"
              />
              Hz
            </span>
          ) : null}
        </div>
        {freqProblem ? (
          <p id={`${id}-freq-problem`} role="alert" className="text-danger text-xs">
            Enter a frequency above 0 and up to {MAX_FREQ_HZ} Hz.
          </p>
        ) : null}
      </fieldset>
      <div className="flex flex-col gap-1.5">
        <label htmlFor={`${id}-base`} className="text-muted-foreground text-xs font-medium">
          System base (MVA)
        </label>
        <Input
          id={`${id}-base`}
          inputMode="decimal"
          value={baseText}
          onChange={setBaseText}
          aria-invalid={baseProblem || undefined}
          aria-describedby={baseProblem ? `${id}-base-problem` : undefined}
          className="h-8 w-28"
        />
        {baseProblem ? (
          <p id={`${id}-base-problem`} role="alert" className="text-danger text-xs">
            Enter a base above 0 and up to 1,000,000 MVA.
          </p>
        ) : null}
      </div>
      {replaces !== 'nothing' ? (
        <p
          data-testid="new-system-replaces"
          className="border-warning/50 bg-warning/10 rounded-[var(--radius-sm)] border p-2 text-xs"
        >
          The open system, its results and the edits you have not saved go.
          {replaces === 'file' ? ' Its file stays as it is.' : ''}
        </p>
      ) : null}
      <DialogFooter className="mt-0">
        <Button type="button" variant="ghost" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button
          type="submit"
          variant={replaces === 'nothing' ? 'primary' : 'danger'}
          size="sm"
          data-testid="new-system-start"
        >
          Start
        </Button>
      </DialogFooter>
    </form>
  );
}
