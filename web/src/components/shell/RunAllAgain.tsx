import { Button } from '@/components/ui/button';
import { useOldResults } from '@/lib/useOldResults';
import { useRerunStore } from '@/store/rerun';

/**
 * Beside the line over an old result: runs everything that is old again, one after the
 * other, when that is more than the result the line is over. While it does, it says how far
 * it is and can be told to start no more.
 */
export function RunAllAgain() {
  const old = useOldResults();
  const { items, at, start, stop } = useRerunStore();
  if (items.length > 0) {
    return (
      <span className="flex items-center gap-x-2">
        <span data-testid="run-all-again-progress">
          Running {at + 1} of {items.length} again
        </span>
        {at + 1 < items.length ? (
          <Button
            type="button"
            variant="outline"
            size="sm"
            title="The one that is running goes on; the rest are not started."
            onClick={stop}
            data-testid="run-all-again-stop"
            className="h-6 px-2 text-[11px]"
          >
            Stop after this one
          </Button>
        ) : null}
      </span>
    );
  }
  if (old.length < 2) return null;
  return (
    <Button
      type="button"
      variant="outline"
      size="sm"
      title={`Runs the ${old.length} results of a case before on the case as it is now, one after the other.`}
      onClick={() => start(old)}
      data-testid="run-all-again"
      className="h-6 px-2 text-[11px]"
    >
      Run all again
    </Button>
  );
}
