/** The longest account of what is in the way that is shown whole. */
const SHOWN_WHOLE = 160;

/** A detail as what is said first, and what it lists or says after that. */
export interface Short {
  text: string;
  rest: string[];
}

/** How many brackets are open where each character of `text` stands. */
function depths(text: string): number[] {
  let open = 0;
  return [...text].map((letter) => {
    if (letter === ')') open = Math.max(open - 1, 0);
    const here = open;
    if (letter === '(') open += 1;
    return here;
  });
}

/** `text` cut at each semicolon that stands in no bracket. */
function accounts(text: string): string[] {
  const depth = depths(text);
  const cuts = [...text.matchAll(/; /g)]
    .map((found) => found.index)
    .filter((at) => depth[at] === 0);
  return [...cuts, text.length].map((end, n) =>
    text.slice(n === 0 ? 0 : (cuts[n - 1] ?? 0) + 2, end),
  );
}

/**
 * One account as what is said and what is listed after its colon. A colon in a bracket belongs
 * to the bracket, which is then what is left for later, whole.
 */
function saidAndListed(whole: string): { whole: string; said: string; listed: string } {
  const at = whole.search(/: /);
  if (at < 0) return { whole, said: whole, listed: '' };
  const depth = depths(whole);
  if (depth[at] === 0) return { whole, said: whole.slice(0, at), listed: whole.slice(at + 2) };
  const opens = [...whole.slice(0, at)].findLastIndex(
    (letter, n) => letter === '(' && depth[n] === 0,
  );
  return { whole, said: whole.slice(0, opens).trimEnd(), listed: whole };
}

/**
 * A long account of what is in the way, as its first sentence and the rest of it.
 *
 * The server writes such an account as one text: a sentence for each unit, or several with a
 * semicolon between them, each with its list after a colon ("Wind has values VeraGrid does not
 * take: REPCA1 Ki = 2 (it takes 0), ..."). A short one stays whole.
 */
export function inShort(detail: string): Short {
  if (detail.length <= SHOWN_WHOLE) return { text: detail, rest: [] };
  const parts = detail
    .split(/(?<=[.!?]) (?=[A-Z"])/)
    .flatMap((sentence) => accounts(sentence.replace(/\.$/, '')))
    .map(saidAndListed);
  const [first, ...others] = parts;
  if (first === undefined || (others.length === 0 && first.listed === '')) {
    return { text: detail, rest: [] };
  }
  // A list for each says that they are accounts of the same kind, one for each unit.
  const alike = others.length > 0 && parts.every((part) => part.listed !== '');
  return {
    text: `${first.said}${alike ? `, and ${others.length} more` : ''}${/[!?]$/.test(first.said) ? '' : '.'}`,
    rest:
      others.length === 0
        ? first.listed.split(/(?<=\)), /)
        : parts.filter((part, at) => at > 0 || part.listed !== '').map((part) => part.whole),
  };
}
