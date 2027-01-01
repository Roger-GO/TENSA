/**
 * A label as it reads inside a sentence: "Power flow" is "power flow" there, and
 * "DC power flow" stays as it is.
 *
 * Only the first letter can change, and only where it starts an ordinary word: a capital
 * with small letters after it to the end of the word, or the article "A". An acronym
 * ("DC", "IEC"), a symbol ("P from", "R is given at", "V2/V1"), a name with a capital
 * inside ("VeraGrid") and what already starts small keep their form.
 */
const ORDINARY_WORD = /^(?:[A-Z][a-z]+(?![A-Za-z0-9])|A(?= [a-z]))/;

/** Names written like an ordinary word. */
const NAMES: ReadonlySet<string> = new Set([
  'Excel',
  'Gauss',
  'Julia',
  'Newton',
  'Norton',
  'Sienna',
  'Thevenin',
  'Ybus',
]);

export function midSentence(label: string): string {
  const word = ORDINARY_WORD.exec(label)?.[0];
  if (word === undefined || NAMES.has(word)) return label;
  return label.charAt(0).toLowerCase() + label.slice(1);
}
