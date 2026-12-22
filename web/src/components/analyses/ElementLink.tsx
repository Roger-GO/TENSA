/** Element keys in a result, which select the element on the diagram. */
import { selectKeyedElement, type KeyedElement } from '@/lib/elementKeys';

export function ElementLink({ element }: { element: KeyedElement }) {
  return (
    <button
      type="button"
      title={element.name === '' ? 'Show on the diagram' : `${element.name}: show on the diagram`}
      onClick={() => selectKeyedElement(element)}
      className="text-primary rounded font-mono underline focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none"
    >
      {element.key}
    </button>
  );
}

/** A key as a link while the open case has the element, and as its text otherwise. */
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
