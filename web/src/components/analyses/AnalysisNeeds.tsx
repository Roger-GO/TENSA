/**
 * What the open case still lacks for an analysis, as a form: a row for each element and a
 * field for each value, which are put in the case together.
 *
 * What every engine of the analysis waits for comes first, then what the chosen engines wait
 * for, then what only an option brings, and last what is assumed where the case says nothing.
 * A value is never filled in by itself: a suggestion says where it comes from and is taken with
 * a press. What is typed is kept while another analysis is looked at, and a value two of them
 * wait for is typed once (`fills` of the analyses store).
 *
 * The code is fetched when an analysis has something to show here.
 */
import { useMemo, useRef, useState } from 'react';
import type { AnalysisMissing, AnalysisRoutine } from '@/api/analysisTypes';
import { ProblemDetailsError } from '@/api/client';
import { useAnalysisNeeds, useFillValues } from '@/api/queries';
import { Button } from '@/components/ui/button';
import { caseRevisionNow, useCaseRevision } from '@/lib/caseRevision';
import { describeError } from '@/lib/describeError';
import { engineLabel } from '@/lib/engines';
import { toast } from '@/lib/toast';
import { UNDO } from '@/lib/undoWording';
import { useElementsByKey } from '@/lib/useElementsByKey';
import { whereEditIsKept } from '@/lib/announceEdit';
import { useSaveOpenCase } from '@/lib/useSaveOpenCase';
import { hasEditsNotInFile, useEditJournalStore } from '@/store/editJournal';
import { __requestPaletteDialog } from '@/lib/commands';
import { useAnalysesStore } from '@/store/analyses';
import { NeedTableForm } from './NeedTableForm';
import { needLabel } from './options';
import {
  openSuggestions,
  placeId,
  placesOnce,
  readFill,
  tablesOf,
  takeSuggestions,
  valueCount,
  type NeedTable,
} from './needs';

/** A value the server would not take, with the text it was refused for. */
interface Refused {
  text: string;
  problem: string;
}

/** `ANDES and VeraGrid` */
function inWords(engines: readonly string[]): string {
  const names = engines.map(engineLabel);
  return names.length < 2
    ? names.join('')
    : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`;
}

function refusedValues(error: Error, sent: Readonly<Record<string, string>>) {
  const body = error instanceof ProblemDetailsError ? error.rawBody : null;
  const problems = (body as { problems?: unknown } | null)?.problems;
  if (!Array.isArray(problems)) return {};
  return Object.fromEntries(
    (problems as { key: string; field: string; problem: string }[]).map((one) => [
      placeId(one),
      { text: sent[placeId(one)] ?? '', problem: one.problem } satisfies Refused,
    ]),
  );
}

export function AnalysisNeeds({
  routine,
  label,
  engines,
  enabled,
}: {
  routine: AnalysisRoutine;
  label: string;
  /** The engines it is set to run on. */
  engines: readonly string[];
  /** False while the analysis has nothing to show here. */
  enabled: boolean;
}) {
  const revision = useCaseRevision();
  const query = useAnalysisNeeds(routine, revision, enabled);
  const drafts = useAnalysesStore((s) => s.fills);
  const setFills = useAnalysesStore((s) => s.setFills);
  const fill = useFillValues();
  const elements = useElementsByKey();
  const rootRef = useRef<HTMLDivElement>(null);
  const [tried, setTried] = useState(false);
  const [refused, setRefused] = useState<Record<string, Refused>>({});
  // What was filled in is said until the case changes again: an Undo takes it back.
  const [filled, setFilled] = useState<{ at: string; text: string } | null>(null);
  const done = filled?.at === revision ? filled.text : null;

  // An analysis with nothing to show is not asked about again, and the last answer is of before.
  const entry = enabled ? query.data?.analyses[0] : undefined;
  const canFill = query.data?.can_fill ?? false;
  const mine = (need: AnalysisMissing) =>
    need.engines.length === 0 || need.engines.some((engine) => engines.includes(engine));
  const waits = (entry?.conditional ?? []).filter(mine);
  const always = [...(entry?.missing ?? []), ...waits.filter((need) => need.when === '')];
  const sometimes = waits.filter((need) => need.when !== '');
  const assumed = (entry?.assumed ?? []).filter(mine);

  const places = useMemo(
    () =>
      placesOnce([
        ...(entry?.missing ?? []),
        ...(entry?.conditional ?? []),
        ...(entry?.assumed ?? []),
      ]),
    [entry],
  );
  const read = readFill(places, drafts);
  const errors: Record<string, string> = tried ? { ...read.errors } : {};
  for (const [id, one] of Object.entries(refused)) {
    if ((drafts[id] ?? '') === one.text) errors[id] = one.problem;
  }

  const onApply = () => {
    setTried(true);
    setFilled(null);
    if (Object.keys(read.errors).length > 0) {
      requestAnimationFrame(() =>
        rootRef.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus(),
      );
      return;
    }
    const sent = Object.fromEntries(
      places.flatMap((place) => {
        const text = drafts[placeId(place)] ?? '';
        return text.trim() === '' ? [] : [[placeId(place), text]];
      }),
    );
    fill.mutate(read.values, {
      onSuccess: (answer) => {
        const now = answer.readiness.analyses.find((one) => one.routine === routine);
        const left = (now?.missing ?? []).reduce((sum, need) => sum + need.values, 0);
        const count = valueCount(answer.filled.length);
        const after = now?.ready
          ? `${label} has all it needs.`
          : left > 0
            ? `${label} still needs ${valueCount(left)}.`
            : `${label} is not ready yet.`;
        setTried(false);
        setRefused({});
        setFills(Object.fromEntries(Object.keys(sent).map((id) => [id, ''])));
        setFilled({ at: caseRevisionNow(), text: `Filled in ${count}. ${after}` });
        toast.success(`Filled in ${count}`, {
          description: `${UNDO} takes ${answer.filled.length === 1 ? 'it' : 'them'} back. ${whereEditIsKept()}`,
          duration: 9000,
        });
        // The fields go with what they were for, and the keyboard stays in the form.
        rootRef.current?.focus();
      },
      onError: (error) => {
        setRefused(refusedValues(error, sent));
        requestAnimationFrame(() =>
          rootRef.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus(),
        );
      },
    });
  };

  const form = (needs: AnalysisMissing[]) => (
    <NeedForm
      key={needs[0]?.id}
      needs={needs}
      canFill={canFill}
      drafts={drafts}
      errors={errors}
      elements={elements}
      onChange={(change) => {
        setFilled(null);
        setFills(change);
      }}
    />
  );
  const suggested = canFill ? openSuggestions(always, drafts) : [];
  const shown = always.length + sometimes.length + assumed.length > 0;
  const cells = Object.keys(errors).length;

  return (
    <div
      ref={rootRef}
      tabIndex={-1}
      data-testid="analysis-needs"
      className={
        enabled || done !== null
          ? 'mx-3 flex min-w-0 flex-col gap-2 text-xs focus:outline-none'
          : 'hidden'
      }
    >
      <p role="status" className="text-foreground empty:hidden">
        {done ?? ''}
      </p>
      {done !== null ? <WhereTheyAre /> : null}
      {query.isError ? (
        <p role="alert" className="text-danger">
          What the case needs could not be read: {describeError(query.error)}
        </p>
      ) : null}
      {query.isPending && enabled ? (
        <p role="status" className="text-muted-foreground">
          Reading what the case needs…
        </p>
      ) : null}
      {always.length > 0 ? (
        <section
          aria-label="What the case still needs"
          data-testid="analysis-missing"
          className="border-warning flex min-w-0 flex-col gap-3 rounded border p-2"
        >
          <h3 className="text-foreground font-medium">
            {(entry?.missing ?? []).length > 0
              ? 'The case still needs'
              : `${inWords([
                  ...new Set(
                    always.flatMap((need) => need.engines.filter((one) => engines.includes(one))),
                  ),
                ])} still needs`}
          </h3>
          {suggested.length > 1 ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="self-start"
              data-testid="analysis-use-suggested"
              title="Each stays to be changed, and none is in the case before you fill them in."
              onClick={() => {
                setFilled(null);
                setFills(takeSuggestions(suggested));
                // This button goes with what it was for: the next step is to fill them in.
                requestAnimationFrame(() =>
                  rootRef.current
                    ?.querySelector<HTMLElement>('[data-testid="analysis-fill-apply"]')
                    ?.focus(),
                );
              }}
            >
              Use the {suggested.length} suggested values
            </Button>
          ) : null}
          {inTables(always).map(form)}
        </section>
      ) : null}
      {sometimes.map((need) => (
        <Folded
          key={need.id}
          testId={`analysis-need-when-${need.id}`}
          title={`Also needed ${need.when}${need.engines.length === 0 ? '' : ` by ${inWords(need.engines)}`}: ${needLabel(need.id)}`}
        >
          {form([need])}
        </Folded>
      ))}
      {assumed.length > 0 ? (
        <Folded
          testId="analysis-assumed"
          title={`Assumed where the case says nothing (${assumed.length})`}
        >
          {assumed.map((need) => form([need]))}
        </Folded>
      ) : null}
      {shown && query.data?.can_fill_reason != null ? (
        <p data-testid="analysis-cannot-fill" className="text-muted-foreground">
          {query.data.can_fill_reason}
        </p>
      ) : null}
      {canFill && (always.some((need) => need.places.length > 0) || read.count > 0 || cells > 0) ? (
        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            size="sm"
            data-testid="analysis-fill-apply"
            disabled={fill.isPending || (read.count === 0 && Object.keys(read.errors).length === 0)}
            onClick={onApply}
          >
            {fill.isPending
              ? 'Filling in…'
              : read.count === 0
                ? 'Fill in'
                : `Fill in ${valueCount(read.count)}`}
          </Button>
          {cells > 0 ? (
            <span role="alert" className="text-danger">
              Nothing was filled in: {cells === 1 ? 'one value' : `${cells} values`} cannot be
              taken.
            </span>
          ) : fill.isError ? (
            <span role="alert" className="text-danger">
              {describeError(fill.error)}
            </span>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

/** That the values are not in the file of the case yet, and how to put them there. */
function WhereTheyAre() {
  const { target, save } = useSaveOpenCase();
  const unsaved = useEditJournalStore((s) => s.replaced || hasEditsNotInFile());
  const file = target.ok ? target.filename : 'a file';
  if (!unsaved) return null;
  return (
    <div data-testid="analysis-filled-kept" className="flex flex-wrap items-center gap-2">
      <p className="text-muted-foreground">
        The values are in the open case and not yet in {file}.
      </p>
      <Button
        type="button"
        variant="outline"
        size="sm"
        data-testid="analysis-filled-save"
        onClick={() => (target.ok ? save() : __requestPaletteDialog('save-system'))}
      >
        {target.ok ? `Save ${file}` : 'Save system as…'}
      </Button>
    </div>
  );
}

/** A part that is drawn once it is opened. */
function Folded({
  title,
  testId,
  children,
}: {
  title: string;
  testId: string;
  children: React.ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <details
      data-testid={testId}
      className="border-border min-w-0 rounded border p-2"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary className="text-foreground cursor-pointer font-medium focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none">
        {title}
      </summary>
      {open ? <div className="mt-2 flex min-w-0 flex-col gap-3">{children}</div> : null}
    </details>
  );
}

/**
 * The needs that share a table: those that want a value of every element they name, so that an
 * element has one row for its cost and its limits. One that a single element meets is apart.
 */
function inTables(needs: readonly AnalysisMissing[]): AnalysisMissing[][] {
  const every = needs.filter((need) => need.enough === 'all');
  const one = needs.filter((need) => need.enough === 'one').map((need) => [need]);
  return every.length === 0 ? one : [every, ...one];
}

/** The longest account of a need that is shown whole. */
const SHOWN_WHOLE = 160;

/**
 * A long account of what is in the way ("Wind has values VeraGrid does not take: REPCA1 Ki = 2
 * (it takes 0), ..."; several with a semicolon between them) as what it says, and what it lists.
 */
function inShort(detail: string): { text: string; rest: string[] } {
  if (detail.length <= SHOWN_WHOLE) return { text: detail, rest: [] };
  const parts = detail.split('; ').map((part) => {
    const at = part.search(/: /);
    return at < 0
      ? { said: part, listed: '' }
      : { said: part.slice(0, at), listed: part.slice(at + 2) };
  });
  if (parts.every((part) => part.listed === '')) return { text: detail, rest: [] };
  const [first, ...others] = parts;
  const more = others.length === 0 ? '' : `, and ${others.length} more`;
  return {
    text: `${first!.said}${more}.`,
    rest: parts.flatMap(({ said, listed }) => {
      const items = listed === '' ? [] : listed.replace(/\.$/, '').split(/(?<=\)), /);
      return others.length === 0
        ? items
        : [items.length === 0 ? said : `${said}: ${items.join(', ')}`];
    }),
  };
}

/** What a few needs say, over the tables of the values that meet them. */
function NeedForm({
  needs,
  canFill,
  ...form
}: {
  needs: readonly AnalysisMissing[];
  canFill: boolean;
} & Omit<Parameters<typeof NeedTableForm>[0], 'table'>) {
  const tables: NeedTable[] = tablesOf(placesOnce(needs));
  return (
    <div className="flex min-w-0 flex-col gap-1">
      {needs.map((need) => (
        <div
          key={need.id}
          data-testid={`analysis-need-${need.id}`}
          className="flex min-w-0 flex-col gap-1"
        >
          <p className="text-muted-foreground">
            <span className="text-foreground">{needLabel(need.need)}: </span>
            {inShort(need.detail).text}
          </p>
          {inShort(need.detail).rest.length > 0 ? (
            <details className="text-muted-foreground text-[11px]">
              <summary className="text-primary cursor-pointer focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none">
                More
              </summary>
              <ul className="ml-4 list-disc">
                {inShort(need.detail).rest.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </details>
          ) : null}
          {[...new Set(need.places.map((place) => place.why))].filter(Boolean).map((why) => (
            <p key={why} className="text-muted-foreground text-[11px]">
              {why}
            </p>
          ))}
          {need.enough === 'one' && need.places.length > need.values ? (
            <p className="text-foreground text-[11px]">One of these is enough.</p>
          ) : null}
        </div>
      ))}
      {canFill
        ? tables.map((table) => <NeedTableForm key={table.kind} table={table} {...form} />)
        : null}
    </div>
  );
}
