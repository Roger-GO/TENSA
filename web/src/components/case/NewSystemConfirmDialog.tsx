import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogTitle,
} from '@/components/ui/dialog';

/**
 * NewSystemConfirmDialog: asked before an empty system takes the place of the open one
 * (R18: a modal is for what destroys something). It has a module of its own so that the
 * first screen, which has the button, does not load it.
 */
export interface NewSystemConfirmDialogProps {
  open: boolean;
  /** Whether the open system was read from a file, which then keeps what it holds. */
  fromFile: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}

export function NewSystemConfirmDialog({
  open,
  fromFile,
  onCancel,
  onConfirm,
}: NewSystemConfirmDialogProps) {
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) onCancel();
      }}
    >
      <DialogContent>
        <DialogTitle>Discard current system?</DialogTitle>
        <DialogDescription className="mt-2">
          The open system, its results and the edits you have not saved go.
          {fromFile ? ' Its file stays as it is.' : ''}
        </DialogDescription>
        <DialogFooter className="mt-4">
          <Button type="button" variant="ghost" size="sm" onClick={onCancel}>
            Keep current
          </Button>
          <Button
            type="button"
            variant="danger"
            size="sm"
            onClick={onConfirm}
            data-testid="new-system-confirm"
          >
            Discard &amp; start blank
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
