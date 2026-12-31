/**
 * Whether a dynamic run goes without the models its engine does not have, in the form an
 * analysis has of its own. The words are the ones the server lists for the engine, and an
 * engine that lists no such option shows none. It is the draft the form of several engines
 * reads as well, so the choice is made once for an engine.
 */
import type { AnalysisRoutine } from '@/api/analysisTypes';
import { useRunEngine } from '@/lib/chosenEngines';
import type { KeyedElement } from '@/lib/elementKeys';
import { useAnalysesStore } from '@/store/analyses';
import { OptionFields } from './OptionFields';

const NAME = 'leave_out_unsupported';
const NO_ELEMENTS: ReadonlyMap<string, KeyedElement> = new Map();

/** What was chosen for `engine`, for the request of the run. */
// eslint-disable-next-line react-refresh/only-export-components
export function leavesOutUnsupportedNow(routine: AnalysisRoutine, engine: string | null): boolean {
  const drafts = useAnalysesStore.getState().forms[routine]?.engineOptions;
  return engine !== null && drafts?.[engine]?.[NAME] === true;
}

export function LeaveOutUnsupported({ routine }: { routine: AnalysisRoutine }) {
  const engine = useRunEngine(routine);
  const listed = useAnalysesStore((s) => s.listed);
  const engineOptions = useAnalysesStore((s) => s.forms[routine]?.engineOptions);
  const setForm = useAnalysesStore((s) => s.setForm);
  const options = listed
    ?.find((entry) => entry.routine === routine)
    ?.engines.find((entry) => entry.engine === engine)
    ?.options.filter((option) => option.name === NAME);
  if (engine === null || options === undefined || options.length === 0) return null;
  return (
    <OptionFields
      routine={routine}
      options={options}
      drafts={engineOptions?.[engine] ?? {}}
      errors={{}}
      tried={false}
      elements={NO_ELEMENTS}
      onChange={(drafts) =>
        setForm(routine, { engineOptions: { ...engineOptions, [engine]: drafts } })
      }
    />
  );
}
