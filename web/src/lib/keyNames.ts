/**
 * The names a case gives its elements, beside the keys a result names them by.
 *
 * A key (`branch:2-6-1`) says the same in every engine and is what a script asks
 * with, but a person knows the element as `Mill feeder`. Both are shown: the name
 * first, which is what tells one row from the next, and the key whole after it.
 */
import type { KeyedElement } from '@/lib/elementKeys';

type Elements = ReadonlyMap<string, KeyedElement>;

/** What reads as a key inside a longer text: `bus:7`, `gen:1-1/exciter`. */
const KEY_IN_TEXT = /[A-Za-z_]\w*:[^\s,;|()]*[^\s,;|().:]/g;

/** The name of the element of a key, or an empty text where the case gives it none. */
export function nameOfKey(key: string, elements: Elements): string {
  return elements.get(key)?.name ?? '';
}

/** A key as a sentence, a legend or a choice says it: `Mill (load:3-1)`. */
export function namedKey(key: string, elements: Elements): string {
  const name = nameOfKey(key, elements);
  return name === '' ? key : `${name} (${key})`;
}

/** A text of the server with the name put to every key in it. */
export function withNames(text: string, elements: Elements): string {
  return text.replace(KEY_IN_TEXT, (key) => namedKey(key, elements));
}

/** The names of the elements a text gives the keys of, in its order. */
export function namesIn(text: string, elements: Elements): string {
  const whole = nameOfKey(text, elements);
  if (whole !== '') return whole;
  const names = (text.match(KEY_IN_TEXT) ?? []).map((key) => nameOfKey(key, elements));
  return names.filter((name) => name !== '').join(', ');
}
