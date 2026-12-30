import { useId, useMemo, useRef, useState } from 'react';
import type { KeyboardEvent } from 'react';
import { ElementKindGlyph } from '@/components/elements/ElementKindGlyph';
import { useTopologySchema } from '@/api/queries';
import type { TopologySchema } from '@/api/types';
import {
  allElementKinds,
  ELEMENT_KINDS,
  groupElementKinds,
  searchElementKinds,
  type ElementKind,
} from '@/components/elements/elementKinds';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/Input';
import { cn } from '@/lib/cn';
import { enginesInShort, kindInfoOf } from '@/lib/kindEngines';
import { groupOfKind } from '@/lib/modelGroups';
import { requestResetRun } from '@/lib/resetRunRequest';
import { useAddComponent } from '@/lib/useAddComponent';
import { useCaseStore } from '@/store/case';
import { useLayoutStore } from '@/store/layout';
import { useSldStore } from '@/store/sld';
import { COMPONENT_DND_MIME } from './componentDnd';

/**
 * ComponentLibrary: the palette of the left sidebar's Components tab.
 *
 * Every kind of element the Add element form can add (`ELEMENT_KINDS`, the
 * list its Kind picker shows), grouped the way the picker groups them, each
 * with its symbol, its name and a line that says what it is. A search box
 * over the list keeps the kinds that hold every word typed, by name, model,
 * group or one of the other words a kind is known under ("avr" finds the
 * exciters, "storage" the battery), so a model is found without knowing which
 * group it is in.
 *
 * The list opens with the common kinds. All models, a button over it, has every
 * other model that can be added as well (`allElementKinds`), some 150 of them:
 * there each group is closed until it is opened, and says how many it has. A
 * search always looks through all of them and shows what it finds.
 *
 * Not every engine has every model, so each row says which ones run it, and what
 * ANDES does with a model it has none of (`enginesInShort`).
 *
 * Each row is HTML5-draggable (``draggable=true`` + native ``onDragStart``);
 * the canvas (``SldCanvas``) consumes the drag via a matching ``onDrop``
 * handler.
 *
 * MIME type: ``application/andes-component-type``. Custom MIME avoids
 * collision with browser-default DnD types (image, link, plain text)
 * that the canvas would otherwise inadvertently handle. The payload is
 * the kind's ``value`` ("Bus", "PV", "GENROU", "Transformer2W", ...), which
 * is the Kind picker's own value; the canvas places a draft of exactly the
 * model that was dragged where it was dropped (``store/drafts.ts``), and the
 * Inspector opens on its form.
 *
 * A row can also be clicked (or reached with Tab and pressed with Enter or
 * Space), which opens the Add element form on its model without a drag: dragging
 * is a fiddly gesture on a trackpad, and from the keyboard it is not possible at all. The arrow
 * keys move between the rows, and down from the search box into them. The rows
 * are one stop for the Tab key between them (the row the keyboard was last on,
 * or the first), so Tab leaves the list in one press. A line
 * under the search box says how to add, and says instead why nothing can be
 * added when that is so (``useAddComponent``), with a Reset run button in it
 * when the reason is a run that has fixed the system. With no case open, a click
 * starts a blank system as a drop on the empty canvas does, and the line says
 * that too. The saved cases are on the sidebar's other tab, which the palette
 * hides, so with no case open a line above the search box leads there.
 *
 * Drag image: leaves the browser default (no ``dataTransfer.setDragImage``
 * call), which is a picture of the row.
 */

export { COMPONENT_DND_MIME };

/**
 * Shown under the search box while a row can add: to a case that is open, and
 * with none. One verb for the one thing a row does, and the two things a drop
 * on a bus does, by what is dropped.
 */
const HINT =
  'Click a component to add it with a form, or drag it onto the diagram to add it as a draft. A device dropped on the bar or the name of a bus is connected to that bus. A line or transformer dropped on a bus starts there: click the bus it goes to.';
const HINT_NO_CASE =
  'Click a component, or drag it onto the diagram, to start a blank system with it.';

export interface ComponentLibraryProps {
  className?: string;
}

export function ComponentLibrary({ className }: ComponentLibraryProps) {
  const { blockedReason, lockedByRun, add } = useAddComponent();
  const caseOpen = useCaseStore((s) => s.selection !== null);
  const caseLoading = useCaseStore((s) => s.loadingPath !== null);
  const showLeftSidebarTab = useLayoutStore((s) => s.showLeftSidebarTab);
  const [query, setQuery] = useState('');
  const [showAll, setShowAll] = useState(false);
  // The groups that were opened in the list of all models.
  const [opened, setOpened] = useState<ReadonlySet<string>>(() => new Set());
  const schema = useTopologySchema().data;
  const everyKind = useMemo(() => allElementKinds(schema), [schema]);
  const searching = query.trim() !== '';
  const sections = useMemo(
    () =>
      groupElementKinds(
        searching ? searchElementKinds(query, everyKind) : showAll ? everyKind : ELEMENT_KINDS,
      ),
    [searching, query, showAll, everyKind],
  );
  const shown = sections.reduce((n, section) => n + section.kinds.length, 0);
  // The list of all models is a list of groups to open; a search and the common
  // kinds show their rows.
  const closable = showAll && !searching;
  const isOpen = (group: string) => !closable || opened.has(group);
  // What the arrow keys walk, in order: the heading of a group that opens and
  // closes, and the rows that are shown.
  const stops = sections.flatMap((section) => [
    ...(closable ? [groupStop(section.group)] : []),
    ...(isOpen(section.group) ? section.kinds.map((kind) => kind.value) : []),
  ]);
  // The one of them Tab stops at: the one that last had the focus while it is
  // still shown, and the first otherwise.
  const [lastStop, setLastStop] = useState<string | null>(null);
  const tabStop = lastStop !== null && stops.includes(lastStop) ? lastStop : (stops[0] ?? null);
  const toggle = (group: string) =>
    setOpened((before) => {
      const next = new Set(before);
      if (!next.delete(group)) next.add(group);
      return next;
    });
  const hintId = useId();
  const searchRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  const rows = (): HTMLElement[] =>
    Array.from(
      listRef.current?.querySelectorAll<HTMLElement>(
        '[data-component-kind], [data-component-group]',
      ) ?? [],
    );

  const clearSearch = () => {
    setQuery('');
    searchRef.current?.focus();
  };

  // The arrow keys walk the rows; up from the first one is the search box.
  const onListKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp' && e.key !== 'Home' && e.key !== 'End') return;
    const all = rows();
    const at = all.indexOf(e.target as HTMLElement);
    if (at === -1) return;
    e.preventDefault();
    if (e.key === 'ArrowUp' && at === 0) {
      searchRef.current?.focus();
      return;
    }
    const next =
      e.key === 'Home'
        ? 0
        : e.key === 'End'
          ? all.length - 1
          : at + (e.key === 'ArrowDown' ? 1 : -1);
    all[Math.min(Math.max(next, 0), all.length - 1)]?.focus();
  };

  return (
    <div data-testid="component-library" className={cn('flex h-full min-h-0 flex-col', className)}>
      {/* The search box and the line under it stay put while the list scrolls. */}
      <div className="border-border flex shrink-0 flex-col gap-1.5 border-b px-2 pt-2 pb-2">
        {/* With no case open: where the saved cases are, which this tab hides.
            Above the search box, so that Tab still goes from the box straight
            into the rows. */}
        {!caseOpen && !caseLoading ? (
          <>
            <p
              data-testid="component-library-no-case"
              className="text-muted-foreground px-0.5 text-[11px] leading-snug"
            >
              No case is open. To open a saved one, go to the{' '}
              <button
                type="button"
                onClick={() => showLeftSidebarTab('project')}
                data-testid="component-library-open-project"
                className={cn(
                  'text-foreground underline underline-offset-2',
                  'hover:text-primary focus-visible:outline-none',
                  'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)]',
                  'rounded-[var(--radius-sm)]',
                )}
              >
                Project tab
              </button>
              .
            </p>
          </>
        ) : null}
        <div className="relative">
          <SearchGlyph />
          <Input
            ref={searchRef}
            type="text"
            value={query}
            onChange={setQuery}
            onKeyDown={(e) => {
              if (e.key === 'Escape' && query !== '') {
                e.preventDefault();
                setQuery('');
              } else if (e.key === 'ArrowDown') {
                const first = rows()[0];
                if (first === undefined) return;
                e.preventDefault();
                first.focus();
              }
            }}
            placeholder="Search components"
            aria-label="Search components"
            data-testid="component-library-search"
            className="h-7 w-full py-0 pr-7 pl-7 text-xs"
          />
          {query !== '' ? (
            <button
              type="button"
              onClick={clearSearch}
              aria-label="Clear the search"
              data-testid="component-library-search-clear"
              className={cn(
                'text-muted-foreground hover:text-foreground',
                'absolute top-1/2 right-1 -translate-y-1/2',
                'rounded px-1.5 text-sm leading-none',
                'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
              )}
            >
              ×
            </button>
          ) : null}
        </div>
        <div
          className={cn(
            'flex flex-col items-start gap-1.5 text-[11px] leading-snug',
            blockedReason === null
              ? 'text-muted-foreground px-0.5'
              : 'border-warning/50 bg-warning/20 text-foreground rounded-[var(--radius-sm)] border px-2 py-1',
          )}
        >
          <p id={hintId} data-testid="component-library-hint">
            {blockedReason ?? (caseOpen ? HINT : HINT_NO_CASE)}
          </p>
          {/* The way out of a run's lock, where the lock is said. */}
          {lockedByRun ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void requestResetRun()}
              data-testid="component-library-reset-run"
              className="h-6 px-2 text-[11px]"
            >
              Reset run
            </Button>
          ) : null}
        </div>
        {!searching && everyKind.length > ELEMENT_KINDS.length ? (
          <div role="group" aria-label="Components shown" className="flex gap-1">
            <ShownButton
              label={`Common (${ELEMENT_KINDS.length})`}
              pressed={!showAll}
              onClick={() => setShowAll(false)}
              testId="component-library-common"
            />
            <ShownButton
              label={`All models (${everyKind.length})`}
              pressed={showAll}
              onClick={() => setShowAll(true)}
              testId="component-library-all"
            />
          </div>
        ) : null}
        {/* Always in the tree, so a screen reader hears the count change as it is typed. */}
        <p
          role="status"
          data-testid="component-library-count"
          className={
            searching ? 'text-muted-foreground px-0.5 text-[11px] leading-none' : 'sr-only'
          }
        >
          {searching ? `${shown} of ${everyKind.length} components` : ''}
        </p>
      </div>

      <div
        ref={listRef}
        onKeyDown={onListKeyDown}
        data-testid="component-library-list"
        className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-2 pt-2.5 pb-3"
      >
        {sections.length === 0 ? (
          <div
            data-testid="component-library-empty"
            className="text-muted-foreground flex flex-col items-start gap-1.5 px-0.5 pt-1 text-xs leading-snug"
          >
            <p>
              No component matches{' '}
              <span className="text-foreground font-medium break-all">“{query.trim()}”</span>.
              Search by name, model or category: “exciter”, “GENROU”, “load”. A model that only
              comes with a PSS/E file, because TENSA has no names for its constants, is not listed.
            </p>
            <button
              type="button"
              onClick={clearSearch}
              data-testid="component-library-empty-clear"
              className={cn(
                'border-border text-primary rounded-[var(--radius-sm)] border px-2 py-0.5',
                'text-[11px] font-medium',
                'hover:bg-muted transition-colors duration-[var(--duration-fast)]',
                'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
              )}
            >
              Show all components
            </button>
          </div>
        ) : (
          sections.map(({ group, kinds }) => (
            <Group
              key={group}
              group={group}
              kinds={kinds}
              schema={schema}
              open={isOpen(group)}
              onToggle={closable ? () => toggle(group) : null}
              blockedReason={blockedReason}
              blockedId={hintId}
              tabStop={tabStop}
              onStopFocus={setLastStop}
              onAdd={add}
            />
          ))
        )}
      </div>
    </div>
  );
}

interface ShownButtonProps {
  label: string;
  pressed: boolean;
  onClick: () => void;
  testId: string;
}

/** One of the two buttons that say how much of the list is shown. */
function ShownButton({ label, pressed, onClick, testId }: ShownButtonProps) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      onClick={onClick}
      data-testid={testId}
      className={cn(
        'rounded-[var(--radius-sm)] border px-2 py-0.5 text-[11px]',
        'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
        pressed
          ? 'border-primary bg-primary/10 text-foreground'
          : 'border-border text-muted-foreground hover:text-foreground',
      )}
    >
      {label}
    </button>
  );
}

/** What the heading of a group goes by among the stops of the keyboard; no kind has a space in it. */
function groupStop(group: string): string {
  return `group ${group}`;
}

interface GroupProps {
  group: string;
  kinds: readonly ElementKind[];
  schema: TopologySchema | undefined;
  /** Whether its rows are shown. */
  open: boolean;
  /** Opens or closes it, or `null` for a group that is always open. */
  onToggle: (() => void) | null;
  /** Why nothing can be added now, or `null`. */
  blockedReason: string | null;
  /** The id of the element that shows `blockedReason`. */
  blockedId: string;
  /** The row or heading that is the list's stop for the Tab key, or `null` with none. */
  tabStop: string | null;
  onStopFocus: (stop: string) => void;
  onAdd: (kind: string) => void;
}

function Group({
  group,
  kinds,
  schema,
  open,
  onToggle,
  blockedReason,
  blockedId,
  tabStop,
  onStopFocus,
  onAdd,
}: GroupProps) {
  const headingId = useId();
  const listId = useId();
  const stop = groupStop(group);
  return (
    <section
      aria-labelledby={headingId}
      data-testid={`component-library-group-${group}`}
      className="flex flex-col gap-0.5"
    >
      <h2
        id={onToggle === null ? headingId : undefined}
        className={cn(
          // Room under the heading for the focus ring of the first row.
          'text-muted-foreground/90 px-1 pb-1.5',
          'text-[10px] leading-none font-semibold tracking-[0.12em] uppercase',
        )}
      >
        {onToggle === null ? (
          group
        ) : (
          <button
            type="button"
            aria-expanded={open}
            aria-controls={open ? listId : undefined}
            tabIndex={tabStop === stop ? 0 : -1}
            onFocus={() => onStopFocus(stop)}
            onClick={onToggle}
            data-component-group={group}
            data-testid={`component-library-toggle-${group}`}
            className={cn(
              'flex w-full items-center gap-1.5 rounded-[var(--radius-sm)] py-1 text-left',
              'tracking-[inherit] uppercase',
              'hover:text-foreground transition-colors duration-[var(--duration-fast)]',
              'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
            )}
          >
            <Chevron open={open} />
            <span id={headingId}>{group}</span>
            <span className="ml-auto font-mono font-normal tracking-normal">{kinds.length}</span>
          </button>
        )}
      </h2>
      {open ? (
        <ul id={listId} role="list" className="flex flex-col gap-0.5">
          {kinds.map((kind) => (
            <li key={kind.value}>
              <Row
                kind={kind}
                schema={schema}
                blockedReason={blockedReason}
                blockedId={blockedId}
                tabStop={kind.value === tabStop}
                onFocus={onStopFocus}
                onAdd={onAdd}
              />
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}

interface RowProps {
  kind: ElementKind;
  schema: TopologySchema | undefined;
  blockedReason: string | null;
  blockedId: string;
  /** Whether Tab stops at this row; the arrow keys reach every row. */
  tabStop: boolean;
  onFocus: (kind: string) => void;
  onAdd: (kind: string) => void;
}

function Row({ kind, schema, blockedReason, blockedId, tabStop, onFocus, onAdd }: RowProps) {
  const blocked = blockedReason !== null;
  const descriptionId = useId();
  const info = kindInfoOf(kind.submitModel, schema);
  return (
    <div
      role="button"
      tabIndex={tabStop ? 0 : -1}
      onFocus={() => onFocus(kind.value)}
      draggable={!blocked}
      aria-disabled={blocked ? true : undefined}
      data-testid={`component-library-item-${kind.value}`}
      data-component-kind={kind.value}
      aria-label={`Add ${kind.label}`}
      // What the kind is, then why it cannot be added now.
      aria-describedby={blocked ? `${descriptionId} ${blockedId}` : descriptionId}
      title={blocked ? blockedReason : `Add ${kind.label}: click here, or drag it onto the diagram`}
      onClick={() => {
        if (!blocked) onAdd(kind.value);
      }}
      onKeyDown={(e) => {
        // A button made of a div has to answer Enter and Space itself.
        if (e.key !== 'Enter' && e.key !== ' ') return;
        e.preventDefault();
        if (!blocked) onAdd(kind.value);
      }}
      onDragStart={(e) => {
        if (blocked) {
          e.preventDefault();
          return;
        }
        // Native HTML5 DnD: write the kind payload + force the copy
        // cursor so the user gets a "+" affordance over the canvas.
        // The canvas onDrop reads the same MIME below.
        e.dataTransfer.setData(COMPONENT_DND_MIME, kind.value);
        e.dataTransfer.effectAllowed = 'copy';
        // A drop target cannot read the payload before the drop: the diagram
        // marks the bus under the pointer only for a kind that connects to one.
        useSldStore.getState().setPaletteDragKind(kind.value);
      }}
      onDragEnd={() => useSldStore.getState().setPaletteDragKind(null)}
      className={cn(
        'flex items-start gap-2 px-1 py-1',
        'rounded-[var(--radius-sm)] border border-transparent',
        blocked
          ? 'cursor-not-allowed opacity-50'
          : [
              'text-foreground hover:bg-muted hover:border-border',
              'cursor-pointer active:cursor-grabbing',
            ],
        'transition-colors duration-[var(--duration-fast)]',
        'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
        'select-none',
      )}
    >
      <span
        aria-hidden="true"
        className={cn(
          'border-border bg-muted/40 text-muted-foreground',
          'flex h-7 w-7 shrink-0 items-center justify-center rounded-[var(--radius-sm)] border',
        )}
      >
        <ElementKindGlyph kind={kind.value} modelGroup={groupOfKind(kind.submitModel, schema)} />
      </span>
      <span className="flex min-w-0 flex-col gap-0.5">
        <span className="text-xs leading-tight font-medium">{kind.label}</span>
        <span id={descriptionId} className="text-muted-foreground text-[11px] leading-snug">
          {kind.description}
          {info === null ? null : (
            <span
              data-testid={`component-library-engines-${kind.value}`}
              className="text-muted-foreground/80 block text-[10px]"
            >
              {enginesInShort(info)}
            </span>
          )}
        </span>
      </span>
    </div>
  );
}

function Chevron({ open }: { open: boolean }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={cn(
        'h-2.5 w-2.5 shrink-0 transition-transform duration-[var(--duration-fast)]',
        open ? 'rotate-90' : '',
      )}
    >
      <path d="M9 5l7 7-7 7" />
    </svg>
  );
}

function SearchGlyph() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      className="text-muted-foreground pointer-events-none absolute top-1/2 left-2 h-3.5 w-3.5 -translate-y-1/2"
    >
      <circle cx="11" cy="11" r="6.5" />
      <path d="m20 20-4.2-4.2" />
    </svg>
  );
}
