/** Element keys in a result, which select the element on the diagram. */
import { selectKeyedElement, type KeyedElement } from '@/lib/elementKeys';

/** The name of the element, where the case gives it one, and its key. */
function Called({ element: { name, key } }: { element: KeyedElement }) {
  return name === '' ? (
    <span className="font-mono">{key}</span>
  ) : (
    <>
      {name} <span className="font-mono">({key})</span>
    </>
  );
}

export function ElementLink({ element }: { element: KeyedElement }) {
  return (
    <button
      type="button"
      title="Show on the diagram"
      onClick={() => selectKeyedElement(element)}
      className="text-primary rounded text-left break-words underline focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none"
    >
      <Called element={element} />
    </button>
  );
}

/** A key, with the name of its element, as a link while the open case has the element, and as its text otherwise. */
export function KeyText({
  value,
  elements,
}: {
  value: string;
  elements: ReadonlyMap<string, KeyedElement>;
}) {
  const element = elements.get(value);
  return element === undefined ? (
    <span className="font-mono">{value}</span>
  ) : (
    <ElementLink element={element} />
  );
}
