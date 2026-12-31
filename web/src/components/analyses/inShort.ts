/** The longest account of what is in the way that is shown whole. */
const SHOWN_WHOLE = 160;

/** A detail as what is said first, and what it lists or says after that. */
export interface Short {
  text: string;
  rest: string[];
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
    .flatMap((sentence) => sentence.replace(/\.$/, '').split('; '))
    .map((whole) => {
      const at = whole.search(/: /);
      return at < 0
        ? { whole, said: whole, listed: '' }
        : { whole, said: whole.slice(0, at), listed: whole.slice(at + 2) };
    });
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
