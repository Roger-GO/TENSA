/**
 * Picks elements of the case by key, one or several.
 *
 * A case can have thousands of elements, so the list is a search: type part of a
 * key, a name or a kind (`buses`, `PQ`) and pick with the mouse or the arrow keys
 * and Enter. Keys that are typed or pasted whole, several at once with commas or
 * spaces between them, are taken by Enter too. What is out of service comes last and is
 * marked, since most runs refuse it.
 */
import { useId, useMemo, useState, type KeyboardEvent } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/Input';
import { cn } from '@/lib/cn';
import { elementsOfKinds, kindsInWords, type KeyedElement } from '@/lib/elementKeys';
import { OUT_OF_SERVICE, inServiceFirst } from '@/lib/inService';
import { namedKey, nameOfKey } from '@/lib/keyNames';
import { useCaseStore, type SelectedElement } from '@/store/case';

/** How many matches the list draws, and how many picked keys are drawn as chips. */
const SHOWN = 50;
const CHIPS = 24;

function matches(element: KeyedElement, words: readonly string[]): boolean {
  const text =
    `${element.key} ${element.name} ${element.bucket} ${element.model} ${element.idx}`.toLowerCase();
  return words.every((word) => text.includes(word));
}

const EVERY_KIND: readonly string[] = [];

/** The model a selection names: two of a kind can share an idx, being of two models. */
const modelOf = (element: SelectedElement): string | undefined =>
  'modelClass' in element ? element.modelClass : undefined;

/** The element of `elements` that is selected on the diagram or in a table, if it is one. */
function selectedOf(
  elements: ReadonlyMap<string, KeyedElement>,
  selected: SelectedElement | null,
): KeyedElement | undefined {
  if (selected === null) return undefined;
  const model = modelOf(selected);
  return [...elements.values()].find(
    ({ target }) =>
      target.kind === selected.kind &&
      target.idx === selected.idx &&
      (model === undefined || (modelOf(target) ?? model) === model),
  );
}

export interface KeyPickerProps {
  id: string;
  /** What the keys are for; names the field and its list. */
  label: string;
  elements: ReadonlyMap<string, KeyedElement>;
  /** The kinds of element to pick from, as the server names them; none is every kind. */
  kinds?: readonly string[];
  value: readonly string[];
  onChange: (value: string[]) => void;
  /** Whether several can be picked; one pick replaces the last otherwise. */
  multiple?: boolean;
  /** Whether the element selected on the diagram is offered with a button of its own. */
  offersSelected?: boolean;
  invalid?: boolean;
  describedBy?: string;
}

export function KeyPicker({
  id,
  label,
  elements: every,
  kinds = EVERY_KIND,
  value,
  onChange,
  multiple = false,
  offersSelected = false,
  invalid = false,
  describedBy,
}: KeyPickerProps) {
  const listId = useId();
  const elements = useMemo(() => elementsOfKinds(every, kinds), [every, kinds]);
  const [text, setText] = useState('');
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [unknown, setUnknown] = useState<string | null>(null);

  const picked = useMemo(() => new Set(value), [value]);
  const selection = useCaseStore((s) => (offersSelected ? s.selectedElement : null));
  const selected = useMemo(() => selectedOf(elements, selection), [elements, selection]);
  const found = useMemo(() => {
    const words = text.toLowerCase().split(/\s+/).filter(Boolean);
    return inServiceFirst(
      [...elements.values()].filter(
        (element) => !picked.has(element.key) && matches(element, words),
      ),
      (element) => element.inService,
    );
  }, [elements, picked, text]);
  // Adding all at once leaves out what a run would refuse, which can still be picked by itself.
  const running = found.filter((element) => element.inService);
  const together = running.length > 0 ? running : found;
  const shown = found.slice(0, SHOWN);
  const current = Math.min(active, shown.length - 1);

  const type = (next: string) => {
    setText(next);
    setActive(0);
    setUnknown(null);
    setOpen(true);
  };
  const pick = (keys: readonly string[]) => {
    onChange(multiple ? [...new Set([...value, ...keys])] : keys.slice(0, 1));
    setText('');
    setActive(0);
    setUnknown(null);
    if (!multiple) setOpen(false);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (!open) setOpen(true);
      else if (shown.length > 0) {
        const step = event.key === 'ArrowDown' ? 1 : -1;
        setActive((current + step + shown.length) % shown.length);
      }
    } else if (event.key === 'Enter') {
      event.preventDefault();
      const typed = text.split(/[\s,;]+/).filter(Boolean);
      const known = typed.filter((key) => elements.has(key));
      if (typed.length > 0 && known.length === typed.length) pick(known);
      else if (known.length > 0) setUnknown(typed.find((key) => !elements.has(key)) ?? null);
      else if (open && shown[current] !== undefined) pick([shown[current].key]);
      else if (typed.length > 0) setUnknown(text.trim());
    } else if (event.key === 'Escape' && open) {
      event.preventDefault();
      event.stopPropagation();
      setOpen(false);
    } else if (event.key === 'Backspace' && text === '' && value.length > 0) {
      onChange(value.slice(0, -1));
    }
  };

  return (
    <div
      className="flex min-w-0 flex-col gap-1"
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
    >
      <Input
        id={id}
        value={text}
        onChange={type}
        onFocus={() => setOpen(true)}
        onClick={() => setOpen(true)}
        onKeyDown={onKeyDown}
        role="combobox"
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={open && current >= 0 ? `${listId}-${current}` : undefined}
        aria-invalid={invalid || unknown !== null ? true : undefined}
        aria-describedby={describedBy}
        placeholder={multiple || value.length === 0 ? 'Search by key or name' : 'Pick another'}
        autoComplete="off"
        className="h-7 px-1.5 text-xs"
      />
      {unknown !== null ? (
        <p role="alert" className="text-danger text-xs">
          {every.has(unknown)
            ? `${unknown} is not a ${kindsInWords(kinds)}.`
            : `The case has no element ${unknown}.`}
        </p>
      ) : null}
      <div
        id={listId}
        role="listbox"
        aria-label={`Elements for ${label}`}
        hidden={!open}
        className="border-border bg-background max-h-40 overflow-y-auto rounded border"
      >
        {open
          ? shown.map((element, index) => (
              <div
                key={element.key}
                id={`${listId}-${index}`}
                role="option"
                aria-selected={index === current}
                // The input keeps the focus, so its list stays open for the next pick.
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => pick([element.key])}
                className={cn(
                  'flex cursor-pointer items-baseline gap-2 px-1.5 py-0.5 text-xs',
                  index === current ? 'bg-primary/15' : 'hover:bg-muted/60',
                )}
              >
                <span className="font-mono">{element.key}</span>
                <span className="text-muted-foreground truncate">
                  {element.name === '' ? element.model : element.name}
                </span>
                {element.inService ? null : (
                  <span className="text-muted-foreground ml-auto shrink-0">{OUT_OF_SERVICE}</span>
                )}
              </div>
            ))
          : null}
      </div>
      {open && shown.length === 0 ? (
        <p className="text-muted-foreground text-xs">
          {elements.size === 0
            ? `The case has no ${kindsInWords(kinds)}.`
            : picked.size >= elements.size
              ? 'All of them are picked.'
              : `No ${kindsInWords(kinds)} matches.`}
        </p>
      ) : null}
      {open && found.length > SHOWN ? (
        <p className="text-muted-foreground text-xs">
          {found.length - SHOWN} more. Type to narrow the list.
        </p>
      ) : null}
      {multiple && text.trim() !== '' && together.length > 1 ? (
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="self-start"
          onClick={() => pick(together.map((element) => element.key))}
        >
          Add all {together.length} that match
          {together.length < found.length ? ' and are in service' : ''}
        </Button>
      ) : null}
      {selected !== undefined && !picked.has(selected.key) ? (
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="h-auto min-h-6 self-start py-0.5 text-left whitespace-normal"
          onClick={() => pick([selected.key])}
        >
          Use {namedKey(selected.key, elements)}, the selected one
        </Button>
      ) : null}
      {/* Under the list: over it, each pick would push the next one from the pointer. */}
      {value.length > 0 ? (
        <ul aria-label={`Picked for ${label}`} className="flex flex-wrap gap-1">
          {value.slice(0, CHIPS).map((key) => (
            <li
              key={key}
              className="border-border bg-muted/40 flex max-w-full items-center gap-1 rounded border pl-1.5 text-xs"
            >
              <span className="truncate" title={namedKey(key, elements)}>
                {nameOfKey(key, elements) === '' ? null : `${nameOfKey(key, elements)} `}
                <span className="text-muted-foreground font-mono">{key}</span>
                {elements.get(key)?.inService === false ? (
                  <span className="text-muted-foreground"> {OUT_OF_SERVICE}</span>
                ) : null}
              </span>
              <button
                type="button"
                aria-label={`Remove ${key}`}
                onClick={() => onChange(value.filter((entry) => entry !== key))}
                className="text-muted-foreground hover:text-danger rounded px-1 focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none"
              >
                <span aria-hidden="true">×</span>
              </button>
            </li>
          ))}
          {value.length > CHIPS ? (
            <li className="text-muted-foreground text-xs">and {value.length - CHIPS} more</li>
          ) : null}
          {value.length > 1 ? (
            <li>
              <button
                type="button"
                onClick={() => onChange([])}
                className="text-muted-foreground hover:text-foreground rounded text-xs underline focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none"
              >
                Clear
              </button>
            </li>
          ) : null}
        </ul>
      ) : null}
    </div>
  );
}
