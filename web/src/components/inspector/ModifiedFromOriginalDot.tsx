import { UNDO } from '@/lib/undoWording';

/**
 * The mark beside a parameter that was changed since the case was opened, by an edit
 * of the user's or by one the app made with it (the Vn that goes with a device to
 * another bus). The Inspector reads which ones off the edit journal (`editedParams`),
 * where a notice that said so is gone in seconds.
 */
export function ModifiedFromOriginalDot({ param }: { param: string }) {
  return (
    <span
      role="img"
      aria-label="changed since the case was opened"
      title={`${param} was changed since the case was opened. ${UNDO} takes the change back.`}
      data-testid={`inspector-edited-${param}`}
      className="bg-primary inline-block h-1.5 w-1.5 shrink-0 rounded-full"
    />
  );
}
