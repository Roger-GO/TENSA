/**
 * What the server says of an analysis, in the words of its form.
 *
 * A status, a note or a refusal names an option by the name a request takes
 * (`rated_power_factor must be 1 or less`), which is right for a script and means nothing
 * beside a field called "Rated power factor of the machines". `inFormWords` puts the label
 * there. It reads the names off the options the server lists, so it holds for every option
 * of every analysis, and what it does not know stays as it came.
 */
import type { AnalysisOption, AnalysisReadiness } from '@/api/analysisTypes';

interface Names {
  /** The label of each option and column by its wire name. */
  labels: ReadonlyMap<string, string>;
  /** The reading of each choice by its wire name. */
  choices: ReadonlyMap<string, string>;
}

const known = new WeakMap<AnalysisReadiness, Names>();

function namesOf(analysis: AnalysisReadiness): Names {
  const held = known.get(analysis);
  if (held !== undefined) return held;
  const labels = new Map<string, string>();
  const choices = new Map<string, string>();
  const note = (option: Pick<AnalysisOption, 'name' | 'label' | 'choice_labels'>) => {
    if (!labels.has(option.name)) labels.set(option.name, option.label);
    for (const [choice, label] of Object.entries(option.choice_labels)) {
      if (!choices.has(choice)) choices.set(choice, label);
    }
  };
  const options = [...analysis.options, ...analysis.engines.flatMap((entry) => entry.options)];
  // The options first: a column that shares a name with one is the lesser of the two.
  options.forEach(note);
  options.forEach((option) => option.columns.forEach(note));
  const names = { labels, choices };
  known.set(analysis, names);
  return names;
}

/** A name standing by itself: not part of a key (`load:a_1`), a path or a longer name. */
const NAME = /(?<![\w:./\\-])[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)*(?![\w:\\]|[./-]\w)/g;
/** What stands before a name of one word that is a name and not the word itself. */
const BEFORE_NAME = /(?:^|[;:.] |\brow \d+ of |\b(?:is|has) no option ')$/;
/** What follows it there. */
const AFTER_NAME =
  /^'?(?: (?:must|needs?|is missing|is not|has no|takes?|names?|gives?|lists?|in row)\b|$|:)/;
const CHOICE_LIST = /(must be one of )([\w-]+(?:, (?!got\b)[\w-]+)*)/g;

export function inFormWords(text: string, analysis: AnalysisReadiness | null): string {
  if (analysis === null) return text;
  const { labels, choices } = namesOf(analysis);
  const listed = text.replace(CHOICE_LIST, (whole, lead: string, list: string) => {
    const read = list.split(', ').map((choice) => choices.get(choice));
    return read.every((label) => label !== undefined)
      ? `${lead}${read.map((label) => `"${label}"`).join(', ')}`
      : whole;
  });
  return listed.replace(NAME, (word, at: number) => {
    const before = listed.slice(0, at);
    // Text already in quotes is a label put there above, or a value the user gave.
    if (before.endsWith('"')) return word;
    const label = labels.get(word);
    if (word.includes('_')) {
      const reading = label ?? choices.get(word);
      return reading === undefined ? word : `"${reading}"`;
    }
    const after = listed.slice(at + word.length);
    if (label !== undefined && BEFORE_NAME.test(before) && AFTER_NAME.test(after)) {
      return `"${label}"`;
    }
    if (label !== undefined && /\brow \d+ of $/.test(before)) return `"${label}"`;
    // `network_model dc`: the choice right after the name of its option.
    const choice = choices.get(word);
    if (choice !== undefined && /(?<![\w:./\\-])[a-z0-9]+(?:_[a-z0-9]+)+ $/.test(before)) {
      const option = before.trimEnd().split(' ').at(-1) ?? '';
      if (labels.has(option)) return `"${choice}"`;
    }
    return word;
  });
}
