/** The search among every kind of element: what is found is listed under the box, to be taken. */
import { useId, useState, type KeyboardEvent } from 'react';
import { Input } from '@/components/ui/Input';
import { cn } from '@/lib/cn';
import { searchElementKinds, type ElementKind } from './elementKinds';

/** The most matches listed at once; the line over them says how many there are. */
const LISTED = 40;

export function KindSearch({
  kinds,
  onPick,
}: {
  kinds: readonly ElementKind[];
  onPick: (kind: ElementKind) => void;
}) {
  const id = useId();
  const [query, setQuery] = useState('');
  const [at, setAt] = useState(0);
  const searching = query.trim() !== '';
  const found = searching ? searchElementKinds(query, kinds) : [];
  const listed = found.slice(0, LISTED);

  const take = (kind: ElementKind | undefined) => {
    if (kind === undefined) return;
    setQuery('');
    setAt(0);
    onPick(kind);
  };
  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      take(listed[at]);
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      const to = at + (event.key === 'ArrowDown' ? 1 : -1);
      if (to < 0 || to >= listed.length) return;
      setAt(to);
      document.getElementById(`${id}-${to}`)?.scrollIntoView?.({ block: 'nearest' });
    } else if (event.key === 'Escape' && searching) {
      event.stopPropagation();
      setQuery('');
    }
  };

  return (
    <div className="flex flex-col gap-1">
      <Input
        type="text"
        role="combobox"
        value={query}
        onChange={(text) => {
          setQuery(text);
          setAt(0);
        }}
        onKeyDown={onKeyDown}
        placeholder={`Search all ${kinds.length} kinds`}
        aria-label="Search all kinds"
        aria-expanded={searching}
        aria-controls={`${id}-list`}
        aria-autocomplete="list"
        aria-activedescendant={listed.length > 0 ? `${id}-${at}` : undefined}
        data-testid="add-element-kind-search"
        className="h-7 w-full py-0 text-xs"
      />
      <p
        role="status"
        data-testid="add-element-kind-count"
        className={searching ? 'text-muted-foreground text-[11px] leading-none' : 'sr-only'}
      >
        {!searching
          ? ''
          : found.length === 0
            ? `None of the ${kinds.length} kinds matches.`
            : `${found.length} of ${kinds.length} kinds. Enter takes the marked one.`}
      </p>
      {listed.length > 0 ? (
        <ul
          id={`${id}-list`}
          role="listbox"
          aria-label="Kinds found"
          data-testid="add-element-kinds-found"
          className="border-border max-h-56 overflow-y-auto rounded border"
        >
          {listed.map((kind, index) => (
            // The box keeps the keyboard, and its arrow keys and Enter pick from here.
            <li
              key={kind.value}
              id={`${id}-${index}`}
              role="option"
              aria-selected={index === at}
              onClick={() => take(kind)}
              className={cn(
                'flex cursor-pointer items-baseline justify-between gap-2 px-2 py-1 text-xs',
                index === at ? 'bg-primary/15' : 'hover:bg-muted/60',
              )}
            >
              <span className="text-foreground">{kind.label}</span>
              <span className="text-muted-foreground text-right text-[11px]">{kind.group}</span>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
