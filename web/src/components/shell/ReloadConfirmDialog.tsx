import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogTitle,
} from '@/components/ui/dialog';

/** ReloadConfirmDialog: asked before a reload of the case takes its unsaved edits. */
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
        <DialogTitle>Reload from file?</DialogTitle>
        <DialogDescription className="mt-2">
          Reloading will re-parse the case from disk and discard every change made since loading:
          the elements you&apos;ve added, edited or deleted. Any PF results will be cleared. This
          cannot be undone.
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
            {isReloading ? 'Reloading…' : 'Discard edits & reload'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
