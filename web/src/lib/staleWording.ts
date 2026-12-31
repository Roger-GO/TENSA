/**
 * What is said over a result of another case than the open one, in every place that shows
 * one: the tabs of the Results bar and the results of a run on chosen engines. It names the
 * change when it was one, and says how many there were when they all came after the result.
 */
import { wordsFor } from '@/lib/fieldWords';
import type { JournalOp } from '@/store/editJournal';
import type { CaseChanges } from '@/store/staleResults';

const RESULTS = 'Results of the case before';

/** `PQ_1`, and `Bus 4` for an idx that says nothing by itself. */
function nameOf(model: string, idx: unknown): string {
  const text = idx === undefined || idx === null ? '' : String(idx);
  if (text === '') return `a ${model}`;
  return /^\d/.test(text) ? `${model} ${text}` : text;
}

/** `active power`, `active power and reactive power`, `4 values` */
function valuesOf(sent: readonly string[], model?: string): string {
  const names = [...new Set(sent.map((name) => wordsFor(name, model)))];
  if (names.length === 0) return 'values';
  if (names.length > 3) return `${names.length} values`;
  const last = names[names.length - 1]!;
  return names.length === 1 ? last : `${names.slice(0, -1).join(', ')} and ${last}`;
}

/** One edit as what the user did, and as the thing Undo takes back. */
function wordsOf(edit: JournalOp): { did: string; thing: string } | null {
  switch (edit.op) {
    case 'add': {
      const name = nameOf(edit.model, edit.params.idx);
      return { did: `added ${name}`, thing: `the addition of ${name}` };
    }
    case 'edit': {
      const what = `${valuesOf(Object.keys(edit.params), edit.model)} of ${nameOf(edit.model, edit.idx)}`;
      return { did: `changed ${what}`, thing: `the change of ${what}` };
    }
    case 'delete': {
      const name = nameOf(edit.model, edit.idx);
      return { did: `deleted ${name}`, thing: `the deletion of ${name}` };
    }
    case 'fill': {
      const elements = Object.entries(edit.values);
      const [key, fields] = elements[0] ?? ['', {}];
      const what =
        elements.length === 1
          ? `${valuesOf(Object.keys(fields))} of ${key}`
          : `values of ${elements.length} elements`;
      return { did: `filled in ${what}`, thing: `the filling in of ${what}` };
    }
    default:
      return null;
  }
}

/** `more` without its last `few`, when `few` is how it begins. */
function added(few: CaseChanges, more: CaseChanges): CaseChanges | null {
  if (more.length <= few.length || few.some((change, i) => change.id !== more[i]?.id)) return null;
  return more.slice(few.length);
}

/** The line over a result made on `made`, with the case at `now`. */
export function staleResultsText(made: CaseChanges | undefined, now: CaseChanges): string {
  if (made === undefined) return `${RESULTS} your last change`;
  const since = added(made, now);
  if (since !== null) {
    if (since.length > 1) return `${RESULTS} your last ${since.length} changes`;
    const words = since[0]!.edit === null ? null : wordsOf(since[0]!.edit);
    return `${RESULTS} ${words === null ? 'your last change' : `you ${words.did}`}`;
  }
  const back = added(now, made);
  if (back?.length === 1 && back[0]!.edit !== null) {
    const words = wordsOf(back[0]!.edit);
    if (words !== null) return `${RESULTS} you took back ${words.thing}`;
  }
  return `${RESULTS} your last changes`;
}
