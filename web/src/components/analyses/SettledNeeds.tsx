/**
 * What an engine cannot run of the open case, said once, with the switch that lets it run
 * all the same. The sentence and the option are the server's.
 */
import type { AnalysisReadiness } from '@/api/analysisTypes';
import { cn } from '@/lib/cn';
import type { KeyedElement } from '@/lib/elementKeys';
import { settledNeeds } from '@/lib/leaveOutUnsupported';
import { useAnalysesStore } from '@/store/analyses';
import { OptionFields } from './OptionFields';
import { ShortText } from './ShortText';

const NO_ELEMENTS: ReadonlyMap<string, KeyedElement> = new Map();

export function SettledNeeds({
  analysis,
  engines,
}: {
  analysis: AnalysisReadiness;
  /** The engines it is set to run on. */
  engines: readonly string[];
}) {
  const { routine } = analysis;
  const engineOptions = useAnalysesStore((s) => s.forms[routine]?.engineOptions);
  const setForm = useAnalysesStore((s) => s.setForm);
  const several = engines.length > 1;

  return engines.map((engine) => {
    const needs = settledNeeds(analysis, engine);
    const names = new Set(needs.map((need) => need.settled_by));
    const options = analysis.engines
      .find((entry) => entry.engine === engine)
      ?.options.filter((option) => names.has(option.name));
    if (options === undefined || options.length === 0) return null;
    const drafts = engineOptions?.[engine] ?? {};
    const settled = options.every((option) => drafts[option.name] === true);
    return (
      <section
        key={engine}
        aria-label="What the engine lacks"
        data-testid={`analysis-settled-needs-${engine}`}
        className={cn(
          'mx-3 flex min-w-0 flex-col gap-2 rounded border p-2 text-xs',
          settled ? 'border-border' : 'border-warning',
        )}
      >
        <ShortText
          className="text-foreground"
          text={needs.map((need) => need.detail).join(' ')}
          after={
            settled
              ? 'The run goes without them.'
              : `Leave them out or ${several ? 'take this engine off the run' : 'choose another engine'}.`
          }
        />
        <OptionFields
          routine={routine}
          options={options}
          drafts={drafts}
          errors={{}}
          tried={false}
          elements={NO_ELEMENTS}
          onChange={(next) =>
            setForm(routine, { engineOptions: { ...engineOptions, [engine]: next } })
          }
        />
      </section>
    );
  });
}
