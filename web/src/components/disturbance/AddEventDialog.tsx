import { useState } from 'react';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogTitle,
} from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import type { DisturbanceSpec } from '@/api/types';
import { blankFaultSpec } from '@/store/disturbance';
import { useDepsChanged } from '@/lib/useDepsChanged';
import { DisturbanceForm } from './DisturbanceForm';

/**
 * AddEventDialog — Radix Dialog wrapping ``DisturbanceForm`` for the
 * primary "Add disturbance" entry point AND the "edit existing" entry
 * (clicking a marker).
 *
 * Modes:
 * - ``add``: opens with a fresh blank Fault spec; Save → onSave(spec)
 *   creates a new disturbance.
 * - ``edit``: opens pre-filled from ``initialSpec``; Save → onSave(spec)
 *   replaces the existing disturbance's spec.
 *
 * Save is gated on validity — if any sub-form reports errors, the Save
 * button is disabled. Cancel and Esc close without applying the draft.
 */

export interface AddEventDialogProps {
  open: boolean;
  onOpenChange: (next: boolean) => void;
  /**
   * If provided, the dialog opens in edit mode pre-filled with this spec.
   * If null, opens in add mode with a blank Fault spec.
   */
  initialSpec?: DisturbanceSpec | null;
  /**
   * Add-mode prefill (e.g., the currently-selected element's idx). Unlike
   * ``initialSpec`` this does NOT switch the dialog to edit mode — the
   * kind picker stays visible and the title remains "Add disturbance".
   * Callers must keep the reference stable (memoize) while the dialog is
   * open, or the draft resets on every parent render.
   */
  seedSpec?: DisturbanceSpec | null;
  /** Save handler — receives the validated, possibly-edited spec. */
  onSave: (spec: DisturbanceSpec) => void;
}

export function AddEventDialog({
  open,
  onOpenChange,
  initialSpec,
  seedSpec,
  onSave,
}: AddEventDialogProps) {
  const isEdit = initialSpec !== null && initialSpec !== undefined;
  // Local draft owned by the dialog; reset each time the dialog opens so
  // closing+reopening doesn't carry the previous draft over.
  const [draft, setDraft] = useState<DisturbanceSpec>(
    () => initialSpec ?? seedSpec ?? blankFaultSpec(),
  );
  const [errors, setErrors] = useState<Record<string, string>>({});
  // Reset while rendering, so the first frame of an opening holds its own draft.
  if (useDepsChanged([open, initialSpec, seedSpec]) && open) {
    setDraft(initialSpec ?? seedSpec ?? blankFaultSpec());
    setErrors({});
  }

  const valid = Object.keys(errors).length === 0;

  const handleSave = () => {
    if (!valid) return;
    onSave(draft);
    onOpenChange(false);
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent data-testid="add-event-dialog">
        <DialogTitle>{isEdit ? 'Edit disturbance' : 'Add disturbance'}</DialogTitle>
        <DialogDescription className="mt-1">
          A fault, a trip or reconnection, or a change of a parameter at a set time. It acts in the
          runs of every engine.
        </DialogDescription>
        {/* A form, so that Enter in a field adds what is filled in. */}
        <form
          className="mt-3"
          onSubmit={(event) => {
            event.preventDefault();
            handleSave();
          }}
        >
          <DisturbanceForm
            spec={draft}
            onChange={setDraft}
            onValidityChange={setErrors}
            hideKindPicker={isEdit}
          />
          <DialogFooter className="mt-4">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => onOpenChange(false)}
              data-testid="add-event-cancel"
            >
              Cancel
            </Button>
            <Button
              type="submit"
              variant="primary"
              size="sm"
              disabled={!valid}
              data-testid="add-event-save"
            >
              {isEdit ? 'Save' : 'Add'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
