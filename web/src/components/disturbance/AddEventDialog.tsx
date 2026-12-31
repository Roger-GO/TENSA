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
import { blankFault } from '@/lib/disturbances';
import { useDepsChanged } from '@/lib/useDepsChanged';
import { DisturbanceForm } from './DisturbanceForm';

/**
 * The dialog a disturbance is added or edited in (`DisturbanceForm`). `initialSpec` edits one
 * and keeps its kind; without it the form starts on a fault, or on `seedSpec` where the dialog
 * was opened from an element. Save is held while a field is not filled in right, and Cancel
 * and Esc change nothing.
 */

export interface AddEventDialogProps {
  open: boolean;
  onOpenChange: (next: boolean) => void;
  /**
   * If provided, the dialog opens in edit mode pre-filled with this spec.
   * If null, opens in add mode with an empty fault.
   */
  initialSpec?: DisturbanceSpec | null;
  /**
   * What an added one starts on. Unlike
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
    () => initialSpec ?? seedSpec ?? blankFault(),
  );
  const [errors, setErrors] = useState<Record<string, string>>({});
  // Reset while rendering, so the first frame of an opening holds its own draft.
  if (useDepsChanged([open, initialSpec, seedSpec]) && open) {
    setDraft(initialSpec ?? seedSpec ?? blankFault());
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
          Something that happens to the system at a set time. It acts in the time-domain runs of
          every engine.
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
