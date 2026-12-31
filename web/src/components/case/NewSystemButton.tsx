import { useState } from 'react';
import { useBlankSystem } from '@/api/queries';
import { useSessionStore } from '@/store/session';
import { useCaseStore } from '@/store/case';
import { blankSelection, type SystemBase } from '@/lib/blankSystem';
import { cn } from '@/lib/cn';
import { LazyMount } from '@/components/ui/Lazy';
import { describeError } from '@/lib/describeError';
import { lazyNamed } from '@/lib/lazyNamed';
import { ProblemDetailsError } from '@/api/client';

const NewSystemDialog = lazyNamed(
  () => import('@/components/case/NewSystemDialog'),
  'NewSystemDialog',
  'overlay',
);

/**
 * NewSystemButton: starts a system with nothing in it, to be built in the page. It opens
 * the dialog that asks for the frequency and the base of the new system and, with a system
 * open, says that the open one goes with its results (R18). The server is then told to put
 * the empty system in its place.
 */
export interface NewSystemButtonProps {
  className?: string;
}

export function NewSystemButton({ className }: NewSystemButtonProps) {
  const sessionId = useSessionStore((s) => s.sessionId);
  const selection = useCaseStore((s) => s.selection);
  const setCase = useCaseStore((s) => s.setCase);
  const blank = useBlankSystem();
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const start = (base: SystemBase) => {
    if (!sessionId) return;
    setError(null);
    blank.mutate(
      { sessionId, base, replace: selection !== null },
      {
        onSuccess: () => setCase(blankSelection(base)),
        onError: (err) => {
          setError(
            err instanceof ProblemDetailsError && err.status === 409
              ? 'A system is already loaded. Reload the page and try again.'
              : `${describeError(err)}.`,
          );
        },
      },
    );
  };

  return (
    <>
      <div className={className}>
        <button
          type="button"
          onClick={() => setAsking(true)}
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
      <LazyMount when={asking} onLoadFailed={() => setAsking(false)}>
        <NewSystemDialog
          open={asking}
          replaces={
            selection === null ? 'nothing' : selection.primaryPath === null ? 'built' : 'file'
          }
          onCancel={() => setAsking(false)}
          onStart={(base) => {
            setAsking(false);
            start(base);
          }}
        />
      </LazyMount>
    </>
  );
}
