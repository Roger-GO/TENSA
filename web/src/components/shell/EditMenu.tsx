/**
 * EditMenu — TopBar dropdown housing in-session edit history actions.
 *
 * Its items come from the shared command registry (`web/src/lib/commands.ts`),
 * which the ⌘K palette reads too.
 *
 * Going back to the file is destructive where the case has been edited, so
 * `edit.reload` asks first then: it posts to the palette-dialog bridge, and the
 * dialog's open state lives in this component, so the menu and the palette open
 * the same dialog.
 *
 * Undo, which the Edit menu would hide only because nothing has been edited yet,
 * is kept in it greyed out, with what to do first under it, so a user looking for
 * it finds it.
 */
import { useEffect, useState } from 'react';
import { TopBarMenu, TopBarMenuItem } from './TopBarMenu';
import { useReloadCase } from '@/api/queries';
import { useSessionStore } from '@/store/session';
import { useMenuCommands, subscribePaletteDialog } from '@/lib/commands';
import { ProblemDetailsError } from '@/api/client';
import { LazyMount } from '@/components/ui/Lazy';
import { lazyNamed } from '@/lib/lazyNamed';
import { toast } from '@/lib/toast';

// Fetched the first time a command opens them: the menu is on the first screen,
// the dialogs are not.
const ReloadConfirmDialog = lazyNamed(
  () => import('@/components/shell/ReloadConfirmDialog'),
  'ReloadConfirmDialog',
  'overlay',
);
const TESTID_BY_ID: Record<string, string> = {
  'edit.undo': 'topbar-menu-edit-undo',
  'edit.redo': 'topbar-menu-edit-redo',
  'edit.reload': 'topbar-menu-edit-reload',
};

export function EditMenu() {
  const commands = useMenuCommands();
  const editCommands = commands.filter((c) => c.group === 'edit');

  const sessionId = useSessionStore((s) => s.sessionId);
  const reload = useReloadCase();
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    return subscribePaletteDialog((key) => {
      if (key !== 'reload-confirm') return;
      setError(null);
      setConfirmOpen(true);
    });
  }, []);

  // The registry's `edit.reload` action posts the bridge event; the
  // menu's onClick path hits the same registry action so both surfaces
  // converge on the same open path. The Undo command runs the
  // mutation directly (no confirm needed — Redo puts the change back).
  const handleClick = (id: string) => {
    const cmd = editCommands.find((c) => c.id === id);
    cmd?.action();
  };

  const handleReload = () => {
    if (!sessionId) return;
    setError(null);
    reload.mutate(sessionId, {
      onSuccess: () => {
        setConfirmOpen(false);
        toast.success('The case is as its file has it');
      },
      onError: (err) => {
        if (err instanceof ProblemDetailsError) {
          setError(err.detail ?? err.title ?? 'The file could not be read');
        } else if (err instanceof Error) {
          setError(err.message);
        }
      },
    });
  };

  return (
    <>
      <TopBarMenu label="Edit" testId="topbar-menu-edit">
        {editCommands.map((cmd) => (
          <TopBarMenuItem
            key={cmd.id}
            testId={TESTID_BY_ID[cmd.id] ?? `topbar-menu-edit-${cmd.id}`}
            title={cmd.description}
            unavailableReason={cmd.unavailable ?? undefined}
            onClick={() => handleClick(cmd.id)}
          >
            {cmd.label}
          </TopBarMenuItem>
        ))}
        {editCommands.length === 0 ? (
          <div className="text-muted-foreground px-2 py-1.5 text-xs">No edits available.</div>
        ) : null}
      </TopBarMenu>
      <LazyMount when={confirmOpen} onLoadFailed={() => setConfirmOpen(false)}>
        <ReloadConfirmDialog
          open={confirmOpen}
          error={error}
          isReloading={reload.isPending}
          onCancel={() => setConfirmOpen(false)}
          onConfirm={handleReload}
        />
      </LazyMount>
    </>
  );
}
