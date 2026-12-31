/**
 * The picked analysis: what it answers, what the case still lacks for it, the
 * engines it runs on and what it is asked.
 *
 * An analysis that has a form of its own on the one engine chosen shows that
 * (`routineSetups.tsx`). Otherwise the form is drawn from the options the server
 * lists, and the run goes to every engine chosen.
 */
import { useId, useMemo, useRef, useState } from 'react';
import type { AnalysisReadiness, RunAnalysisRequest } from '@/api/analysisTypes';
import { useRunAnalysis, useStartEngines } from '@/api/queries';
import { ProblemDetailsErrorSurface } from '@/components/error/ProblemDetailsErrorSurface';
import { ScheduledDisturbances } from '@/components/disturbance/ScheduledDisturbances';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/Input';
import { LazyMount } from '@/components/ui/Lazy';
import { ProblemDetailsError } from '@/api/client';
import { cn } from '@/lib/cn';
import { useElementsByKey } from '@/lib/useElementsByKey';
import { useChosenEngines } from '@/lib/chosenEngines';
import { useRunUnderWay } from '@/lib/runUnderWay';
import { RUNNING } from '@/lib/runWords';
import { useRequestedRun } from '@/lib/useRequestedRun';
import type { RunRoutine } from '@/lib/useRunReadiness';
import { engineLabel } from '@/lib/engines';
import { LOAD_MODEL_CHOICES } from '@/lib/loadModel';
import { CHOICE_FIRST, settledNeeds, useWaitsForChoice } from '@/lib/leaveOutUnsupported';
import { unmetNeeds } from '@/lib/startingEngines';
import { EMPTY_FORM, useAnalysesStore } from '@/store/analyses';
import { useCaseStore } from '@/store/case';
import { useDisturbanceStore } from '@/store/disturbance';
import { useSessionStore } from '@/store/session';
import { lazyNamed } from '@/lib/lazyNamed';
import { midSentence } from '@/lib/midSentence';
import { EngineChoice } from './EngineChoice';
import { routineSetupFor } from './routineSetups';
import { FIELD_CONTROL } from './fieldControl';
import { Field, OptionFields } from './OptionFields';
import {
  choiceProblems,
  needLabel,
  readOptions,
  asFilled,
  withTypical,
  type OptionDrafts,
} from './options';
import { RunFooter } from './RunFooter';
import { RunFooterContext } from './runFooterContext';
import { RunStatus } from './RunStatus';
import { SettledNeeds } from './SettledNeeds';
import { ShortText } from './ShortText';
import { inFormWords } from './wording';
import { TOLERANCE_FIELDS, readTolerances } from './tolerances';

const NO_DRAFTS: OptionDrafts = {};

const AnalysisNeeds = lazyNamed(() => import('./AnalysisNeeds'), 'AnalysisNeeds');

export function AnalysisSetup({ analysis }: { analysis: AnalysisReadiness }) {
  const { routine } = analysis;
  const engineList = useSessionStore((s) => s.engines);
  const remembered = useAnalysesStore((s) => s.engines[routine]);
  const setEngines = useAnalysesStore((s) => s.setEngines);
  const answered = useAnalysesStore((s) => s.answered.engines);
  const slow = useMemo(
    () =>
      (engineList?.engines ?? []).filter((entry) => entry.slow_start).map((entry) => entry.name),
    [engineList],
  );
  const slowReasons = useMemo(
    () =>
      new Map(
        (engineList?.engines ?? []).flatMap(({ name, slow_reason: why }) =>
          why == null ? [] : [[name, why] as const],
        ),
      ),
    [engineList],
  );
  const waiting = useMemo(() => unmetNeeds(analysis), [analysis]);
  const chosen = useChosenEngines(routine, analysis);
  const own = routineSetupFor(routine, chosen, engineList);

  const running = useAnalysesStore((s) => s.activity[routine]?.state === 'running');
  // One that is slow to start is started ahead of a run only for a user who chose it.
  const cold = chosen.filter(
    (engine) =>
      !answered.includes(engine) && (!slow.includes(engine) || remembered?.includes(engine)),
  );
  // A run that goes has started its own.
  useStartEngines(running || analysis.missing.length > 0 || cold.length === 0 ? null : cold);

  const [foot, setFoot] = useState<HTMLElement | null>(null);
  const needs = [analysis.missing, analysis.conditional, analysis.assumed].some((entries) =>
    entries.some((need) => need.settled_by === ''),
  );

  return (
    <section
      aria-label={analysis.label}
      data-testid={`analysis-setup-${routine}`}
      className="flex h-full min-h-0 min-w-0 flex-col"
    >
      <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-3 overflow-y-auto pt-3 pb-4">
        <header className="flex flex-col gap-1 px-3">
          <h2 className="text-foreground text-sm font-medium">{analysis.label}</h2>
          <p className="text-muted-foreground text-xs">{analysis.description}</p>
        </header>
        <div className="px-3">
          <EngineChoice
            engines={analysis.engines}
            chosen={chosen}
            waiting={waiting}
            slow={slowReasons}
            onChange={(engines) => setEngines(routine, engines)}
          />
        </div>
        {/* Under the engines: what one still needs comes and goes with its box, and over the
            list it would move the next box out from under the pointer. */}
        <SettledNeeds analysis={analysis} engines={chosen} />
        <LazyMount when={needs} fallback={<MissingSentences analysis={analysis} />}>
          <AnalysisNeeds
            routine={routine}
            label={analysis.label}
            engines={chosen}
            enabled={needs}
          />
        </LazyMount>
        <RunFooterContext value={foot}>
          {own !== undefined ? (
            <div data-testid="analysis-own-setup" className="border-border min-w-0 border-t">
              {own.setup()}
            </div>
          ) : (
            <GenericSetup analysis={analysis} engines={chosen} />
          )}
        </RunFooterContext>
      </div>
      <div
        ref={setFoot}
        data-testid="analysis-run-footer"
        className="border-border flex max-h-1/2 shrink-0 flex-col gap-1.5 overflow-y-auto border-t p-3 empty:hidden"
      />
    </section>
  );
}

/** What the case lacks in words, while the form that takes it is on its way. */
function MissingSentences({ analysis }: { analysis: AnalysisReadiness }) {
  if (analysis.missing.length === 0) return null;
  return (
    <div className="border-warning mx-3 flex flex-col gap-1 rounded border p-2 text-xs">
      <p className="text-foreground font-medium">The case still needs</p>
      <ul className="flex flex-col gap-1">
        {analysis.missing.map((entry) => (
          <li key={entry.id}>
            <ShortText
              className="text-muted-foreground"
              lead={<span className="text-foreground">{needLabel(entry.need)}: </span>}
              text={entry.detail}
            />
          </li>
        ))}
      </ul>
    </div>
  );
}

function GenericSetup({
  analysis,
  engines,
}: {
  analysis: AnalysisReadiness;
  engines: readonly string[];
}) {
  const { routine } = analysis;
  const loadModelId = useId();
  const formRef = useRef<HTMLDivElement>(null);
  const topology = useCaseStore((s) => s.topology);
  const scheduled = useDisturbanceStore((s) => s.disturbances);
  const form = useAnalysesStore((s) => s.forms[routine]) ?? EMPTY_FORM;
  const setForm = useAnalysesStore((s) => s.setForm);
  const activity = useAnalysesStore((s) => s.activity[routine]);
  const show = useAnalysesStore((s) => s.show);
  const run = useRunAnalysis();
  const [tried, setTried] = useState(false);

  const elements = useElementsByKey();
  const compares = engines.length > 1 && analysis.comparable && !analysis.study;
  const takesDisturbances = analysis.takes.includes('disturbances');
  const hasCaseEvents = (topology?.events ?? []).length > 0;

  const chosenEngines = analysis.engines.filter((entry) => engines.includes(entry.engine));
  const own = chosenEngines
    .map((entry) => {
      const drafts = form.engineOptions[entry.engine] ?? NO_DRAFTS;
      return { ...entry, options: asFilled(entry.options, drafts), drafts };
    })
    .filter((entry) => entry.options.length > 0);
  // An option that settles what the engine lacks is asked beside that (`SettledNeeds`).
  const ownShown = own
    .map((entry) => {
      const asked = new Set(settledNeeds(analysis, entry.engine).map((need) => need.settled_by));
      return { ...entry, options: entry.options.filter((option) => !asked.has(option.name)) };
    })
    .filter((entry) => entry.options.length > 0);
  const options = asFilled(analysis.options, form.options);
  const read = readOptions(options, form.options);
  Object.assign(
    read.errors,
    choiceProblems(analysis.options, form.options, chosenEngines, engineLabel),
  );
  const readOwn = own.map((entry) => ({
    engine: entry.engine,
    ...readOptions(entry.options, entry.drafts),
  }));
  const tolerances = compares ? readTolerances(form.tolerances) : { values: {}, errors: {} };
  // The fields that stop the run, by the names they have in the form.
  const wrong = [
    ...options.filter(({ name }) => name in read.errors).map(({ label }) => label),
    ...own.flatMap(({ engine, options: fields }) => {
      const errors = readOwn.find((entry) => entry.engine === engine)?.errors ?? {};
      return fields
        .filter(({ name }) => name in errors)
        .map(({ label }) => `${label} (${engineLabel(engine)})`);
    }),
    ...TOLERANCE_FIELDS.filter(({ name }) => name in tolerances.errors).map(
      ({ label }) => `the tolerance ${midSentence(label)}`,
    ),
  ];

  // How long a step is, which says how many of them make a day of a load profile.
  const stepMinutes = Number(
    read.values['step_min'] ??
      analysis.options.find((option) => option.name === 'step_min')?.default ??
      60,
  );
  const usual = withTypical(options, form.options);
  const usualOwn = own.map((entry) => ({
    engine: entry.engine,
    ...withTypical(entry.options, entry.drafts),
  }));
  const usualCount = usualOwn.reduce((sum, entry) => sum + entry.filled, usual.filled);
  const running = activity?.state === 'running';
  const underWay = useRunUnderWay();
  const waitsForChoice = useWaitsForChoice(routine);
  const held = !analysis.ready
    ? 'Fill in what the case still needs first.'
    : engines.length === 0
      ? analysis.engines.some((entry) => entry.available)
        ? 'Choose an engine to run it on.'
        : 'None of its engines can run it here.'
      : waitsForChoice
        ? CHOICE_FIRST
        : underWay;

  const onRun = () => {
    setTried(true);
    // The results on screen are of this analysis from here on, or say that it has none.
    show(routine);
    if (wrong.length > 0) {
      // The field that stops the run is marked once this render is on screen.
      requestAnimationFrame(() => {
        const field = formRef.current?.querySelector<HTMLElement>(
          '[aria-invalid="true"], [data-invalid="true"]',
        );
        field?.closest('details')?.setAttribute('open', '');
        field?.focus();
      });
      return;
    }
    const request: RunAnalysisRequest = {
      routine,
      engines: [...engines],
      options: read.values,
      engine_options: Object.fromEntries(
        readOwn
          .filter((entry) => Object.keys(entry.values).length > 0)
          .map((entry) => [entry.engine, entry.values]),
      ),
      load_model: analysis.takes.includes('load_model') ? form.loadModel : null,
      // Null is what the session has: the list beside the events of the case. A list given here
      // is all that happens, so the events are left out by it.
      disturbances:
        takesDisturbances && hasCaseEvents && !form.caseEvents
          ? scheduled.map((entry) => entry.spec)
          : null,
      tolerances: tolerances.values,
    };
    run.mutate({ request, analysis });
  };

  // A command that says Run ("Run power flow", Ctrl+Enter) starts what is set up here.
  useRequestedRun([routine as RunRoutine], () => {
    if (held === null && !running) onRun();
  });

  const error = activity?.state === 'failed' ? activity.error : null;

  return (
    <div ref={formRef} className="border-border flex min-w-0 flex-col gap-3 border-t px-3 pt-3">
      {usualCount > 1 ? (
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="self-start"
          data-testid="analysis-fill-usual"
          onClick={() =>
            setForm(routine, {
              options: usual.drafts,
              engineOptions: {
                ...form.engineOptions,
                ...Object.fromEntries(usualOwn.map((entry) => [entry.engine, entry.drafts])),
              },
            })
          }
        >
          Fill {usualCount} empty fields with usual values
        </Button>
      ) : null}
      <OptionFields
        routine={routine}
        options={options}
        drafts={form.options}
        errors={read.errors}
        cells={read.cells}
        stepMinutes={stepMinutes}
        tried={tried}
        elements={elements}
        engines={chosenEngines}
        onChange={(options) => setForm(routine, { options })}
      />
      {analysis.takes.includes('load_model') ? (
        <Field id={loadModelId} label="Load model">
          <select
            id={loadModelId}
            value={form.loadModel ?? ''}
            onChange={(event) =>
              setForm(routine, {
                loadModel:
                  event.target.value === ''
                    ? null
                    : (event.target.value as RunAnalysisRequest['load_model']),
              })
            }
            className={cn(FIELD_CONTROL, 'h-7')}
          >
            {LOAD_MODEL_CHOICES.map(({ value, label }) => (
              <option key={label} value={value ?? ''}>
                {label}
              </option>
            ))}
          </select>
        </Field>
      ) : null}
      {ownShown.map((entry) => (
        <fieldset
          key={entry.engine}
          data-testid={`analysis-engine-options-${entry.engine}`}
          className="border-border flex min-w-0 flex-col gap-3 rounded border p-2"
        >
          <legend className="text-foreground px-1 text-xs font-medium">
            {engineLabel(entry.engine)} only
          </legend>
          <OptionFields
            routine={routine}
            options={entry.options}
            drafts={entry.drafts}
            errors={readOwn.find((one) => one.engine === entry.engine)?.errors ?? {}}
            cells={readOwn.find((one) => one.engine === entry.engine)?.cells ?? {}}
            tried={tried}
            elements={elements}
            onChange={(drafts) =>
              setForm(routine, {
                engineOptions: { ...form.engineOptions, [entry.engine]: drafts },
              })
            }
          />
        </fieldset>
      ))}
      {takesDisturbances ? (
        <section aria-label="Disturbances" className="flex min-w-0 flex-col gap-1">
          <h3 className="text-foreground text-xs font-medium">Disturbances</h3>
          <ScheduledDisturbances className="px-0" />
          {hasCaseEvents ? (
            <label className="text-foreground flex items-center gap-2 text-xs">
              <input
                type="checkbox"
                checked={form.caseEvents}
                onChange={(event) => setForm(routine, { caseEvents: event.target.checked })}
              />
              Apply the events the case sets
            </label>
          ) : null}
        </section>
      ) : null}
      {compares ? (
        <details data-testid="analysis-tolerances" className="text-xs">
          <summary className="text-foreground cursor-pointer font-medium focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none">
            Tolerances of the comparison
          </summary>
          <p className="text-muted-foreground mt-1 text-[11px]">
            Two results agree while they differ by no more than this. A tolerance counts where the
            results have its quantity.
          </p>
          <div className="mt-2 grid grid-cols-2 gap-2">
            {TOLERANCE_FIELDS.map((field) => (
              <Field
                key={field.name}
                id={`${loadModelId}-${field.name}`}
                label={field.unit === '' ? field.label : `${field.label} (${field.unit})`}
                error={tolerances.errors[field.name]}
              >
                <Input
                  id={`${loadModelId}-${field.name}`}
                  value={form.tolerances[field.name] ?? ''}
                  placeholder={field.text}
                  inputMode="decimal"
                  aria-invalid={tolerances.errors[field.name] === undefined ? undefined : true}
                  onChange={(text) =>
                    setForm(routine, { tolerances: { ...form.tolerances, [field.name]: text } })
                  }
                  className="h-7 px-1.5 text-xs"
                />
              </Field>
            ))}
          </div>
        </details>
      ) : null}
      <RunFooter>
        <Button
          type="button"
          size="sm"
          data-testid="analysis-run"
          // A long name goes on in a second line, where the pane is narrow.
          className="h-auto min-h-8 max-w-full self-start py-1 text-left whitespace-normal"
          disabled={held !== null || running}
          aria-describedby={held === null ? undefined : `${loadModelId}-held`}
          onClick={onRun}
        >
          {running ? RUNNING : `Run ${midSentence(analysis.label)}`}
        </Button>
        {held !== null ? (
          <p id={`${loadModelId}-held`} className="text-muted-foreground text-xs">
            {held}
          </p>
        ) : null}
        {!running && tried && wrong.length > 0 ? (
          <p role="status" className="text-muted-foreground text-xs">
            Not started.{' '}
            {wrong.length === 1 ? 'This field needs a value' : 'These fields need values'} that{' '}
            {wrong.length === 1 ? 'fits' : 'fit'}: {wrong.join(', ')}.
          </p>
        ) : (
          <RunStatus routine={routine} />
        )}
        {error !== null ? (
          <ProblemDetailsErrorSurface
            variant="banner"
            tone="danger"
            testId="analysis-run-error"
            hideRawDisclosure
            error={
              error instanceof ProblemDetailsError
                ? {
                    title: inFormWords(error.detail ?? error.title, analysis),
                    recovery: error.recovery,
                  }
                : { title: error.message, recovery: null }
            }
          />
        ) : null}
      </RunFooter>
    </div>
  );
}
