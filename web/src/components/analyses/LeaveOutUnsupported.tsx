/**
 * Whether a dynamic run goes without the models its engine does not have, in the form an
 * analysis has of its own. The words are the ones the server lists for the engine, and an
 * engine that lists no such option shows none. Where the server already says what the engine
 * lacks, the option stands beside that (`SettledNeeds`). It is the draft the form of several
 * engines reads as well, so the choice is made once for an engine.
 */
import type { AnalysisRoutine } from '@/api/analysisTypes';
import { useRunEngine } from '@/lib/chosenEngines';
import type { KeyedElement } from '@/lib/elementKeys';
import { LEAVE_OUT_UNSUPPORTED, settledNeeds } from '@/lib/leaveOutUnsupported';
import { useAnalysesStore } from '@/store/analyses';
import { OptionFields } from './OptionFields';

const NO_ELEMENTS: ReadonlyMap<string, KeyedElement> = new Map();

export function LeaveOutUnsupported({ routine }: { routine: AnalysisRoutine }) {
  const engine = useRunEngine(routine);
  const listed = useAnalysesStore((s) => s.listed);
  const engineOptions = useAnalysesStore((s) => s.forms[routine]?.engineOptions);
  const setForm = useAnalysesStore((s) => s.setForm);
  const analysis = listed?.find((entry) => entry.routine === routine);
  const options = analysis?.engines
    .find((entry) => entry.engine === engine)
    ?.options.filter((option) => option.name === LEAVE_OUT_UNSUPPORTED);
  if (engine === null || analysis === undefined || options === undefined) return null;
  const said = settledNeeds(analysis, engine).some(
    (need) => need.settled_by === LEAVE_OUT_UNSUPPORTED,
  );
  if (said || options.length === 0) return null;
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
