import { useState } from 'react';
import { useBlankSystem } from '@/api/queries';
import { useSessionStore } from '@/store/session';
import { useCaseStore } from '@/store/case';
import { cn } from '@/lib/cn';
import { LazyMount } from '@/components/ui/Lazy';
import { describeError } from '@/lib/describeError';
import { lazyNamed } from '@/lib/lazyNamed';
import { ProblemDetailsError } from '@/api/client';

const NewSystemConfirmDialog = lazyNamed(
  () => import('@/components/case/NewSystemConfirmDialog'),
  'NewSystemConfirmDialog',
  'overlay',
);

/**
 * NewSystemButton: starts a system with nothing in it, to be built in the page, and
 * switches the canvas to the empty-state prompt.
 *
 * Behavior:
 *
 * - With no current case: clicking fires `useBlankSystem()` directly.
 * - With a case open: asks first (per R18, since the open system and its results
 *   go), and tells the substrate to put the empty system in its place.
 */
export interface NewSystemButtonProps {
  className?: string;
}

export function NewSystemButton({ className }: NewSystemButtonProps) {
  const sessionId = useSessionStore((s) => s.sessionId);
  const selection = useCaseStore((s) => s.selection);
  const setCase = useCaseStore((s) => s.setCase);
  const blank = useBlankSystem();
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const hasLoadedCase = selection !== null;

  const fireBlank = () => {
    if (!sessionId) return;
    setError(null);
    blank.mutate(hasLoadedCase ? { sessionId, replace: true } : sessionId, {
      onSuccess: () => {
        setCase({ primaryPath: null, addfiles: [], blank: true });
      },
      onError: (err) => {
        setError(
          err instanceof ProblemDetailsError && err.status === 409
            ? 'A system is already loaded. Reload the page and try again.'
            : `${describeError(err)}.`,
        );
      },
    });
  };

  const handleClick = () => {
    if (hasLoadedCase) {
      setConfirmOpen(true);
      return;
    }
    fireBlank();
  };

  return (
    <>
      <div className={className}>
        <button
          type="button"
          onClick={handleClick}
          disabled={!sessionId || blank.isPending}
          data-testid="new-system-button"
          title="Start with an empty system and build it here."
          className={cn(
            'border-border text-primary rounded-[var(--radius-sm)] border px-2 py-0.5',
            'text-[11px] font-medium',
            'hover:bg-muted transition-colors duration-[var(--duration-fast)]',
            'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
            'disabled:cursor-not-allowed disabled:opacity-60',
          )}
        >
          {blank.isPending ? 'Creating…' : 'New system'}
        </button>
        {error ? (
          <p
            role="alert"
            data-testid="new-system-error"
            className="text-danger mt-1 text-[10px] break-words"
          >
            {error}
          </p>
        ) : null}
      </div>
      <LazyMount when={confirmOpen} onLoadFailed={() => setConfirmOpen(false)}>
        <NewSystemConfirmDialog
          open={confirmOpen}
          fromFile={selection?.primaryPath != null}
          onCancel={() => setConfirmOpen(false)}
          onConfirm={() => {
            setConfirmOpen(false);
            fireBlank();
          }}
        />
      </LazyMount>
    </>
  );
}
