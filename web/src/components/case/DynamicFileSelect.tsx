import { useListWorkspaceFiles } from '@/api/queries';
import { useOpenCase } from '@/lib/openCase';
import { baseName, extensionOf } from '@/lib/paths';
import { useReloadDiscardsEdits } from '@/lib/useResetRunAction';
import type { CaseSelection } from '@/store/case';

/**
 * Which `.dyr` the open `.raw` goes with. The lists open the one of the same name by
 * themselves; this is for a file of another name, and for the network alone. A change reads
 * the case again, so it waits while the system has edits that no file holds.
 */
export function DynamicFileSelect({
  selection,
  disabled,
}: {
  selection: CaseSelection;
  disabled: boolean;
}) {
  const filesQuery = useListWorkspaceFiles();
  const { openCase, isPending } = useOpenCase();
  const edited = useReloadDiscardsEdits();
  const primary = selection.primaryPath;
  if (primary === null || extensionOf(primary).toLowerCase() !== '.raw') return null;
  const held: readonly string[] = selection.addfiles;
  const choices = (filesQuery.data?.files ?? [])
    .filter((file) => file.format === 'dyr')
    .map((file) => file.name);
  // A file the workspace no longer lists is still what the case was opened with.
  const all = [...new Set([...held, ...choices])];
  if (all.length === 0) return null;
  return (
    <div className="flex flex-col gap-0.5">
      <label htmlFor="case-dynamic-file" className="text-muted-foreground text-xs">
        Dynamic data
      </label>
      <select
        id="case-dynamic-file"
        data-testid="case-dynamic-file"
        value={held[0] ?? ''}
        disabled={disabled || isPending || edited}
        aria-describedby={edited ? 'case-dynamic-file-held' : undefined}
        onChange={(event) => openCase(primary, event.target.value ? [event.target.value] : [])}
        className="border-border bg-background text-foreground h-7 w-full min-w-0 rounded border px-1.5 font-mono text-xs focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none disabled:opacity-60"
      >
        <option value="">None: the network only</option>
        {all.map((name) => (
          <option key={name} value={name}>
            {baseName(name)}
          </option>
        ))}
      </select>
      {edited ? (
        <p id="case-dynamic-file-held" className="text-muted-foreground text-[10px] leading-snug">
          Another file reads the case again without your edits, so undo or save them first.
        </p>
      ) : null}
    </div>
  );
}
