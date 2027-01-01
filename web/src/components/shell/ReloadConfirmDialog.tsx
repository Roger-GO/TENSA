import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogTitle,
} from '@/components/ui/dialog';

/** ReloadConfirmDialog: asked before going back to the file loses edits that are not in it. */
export interface ReloadConfirmDialogProps {
  open: boolean;
  /** Why the reload that was asked for failed, or null. */
  error: string | null;
  isReloading: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}

export function ReloadConfirmDialog({
  open,
  error,
  isReloading,
  onCancel,
  onConfirm,
}: ReloadConfirmDialogProps) {
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) onCancel();
      }}
    >
      <DialogContent>
        <DialogTitle>Go back to the file?</DialogTitle>
        <DialogDescription className="mt-2">
          What you added, changed or deleted since the case was opened and did not save to its file
          is lost, and Undo does not bring it back. Results and the list of disturbances stay.
        </DialogDescription>
        {error ? (
          <p role="alert" className="text-danger mt-2 text-xs" data-testid="edit-menu-reload-error">
            {error}
          </p>
        ) : null}
        <DialogFooter className="mt-4">
          <Button type="button" variant="ghost" size="sm" onClick={onCancel} disabled={isReloading}>
            Cancel
          </Button>
          <Button
            type="button"
            variant="danger"
            size="sm"
            onClick={onConfirm}
            disabled={isReloading}
            data-testid="reload-confirm"
          >
            {isReloading ? 'Reading the file…' : 'Discard changes'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
