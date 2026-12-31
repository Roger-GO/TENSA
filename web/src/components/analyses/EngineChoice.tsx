/** The engines an analysis runs on: one or several, and why one cannot be chosen. */
import { useId } from 'react';
import type { AnalysisEngine } from '@/api/analysisTypes';
import { Button } from '@/components/ui/button';
import { ClampedText } from '@/components/ui/ClampedText';
import { engineLabel } from '@/lib/engines';
import { toast } from '@/lib/toast';
import { installCommandIn, onlyInSession } from './options';
import { ShortText } from './ShortText';

async function copyCommand(command: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(command);
    toast.success('Install command copied');
  } catch {
    toast.error('The command could not be copied', { description: command });
  }
}

export function EngineChoice({
  engines,
  chosen,
  sessionEngine,
  waiting,
  onChange,
}: {
  engines: readonly AnalysisEngine[];
  chosen: readonly string[];
  sessionEngine: string | null;
  /** What an engine needs that the case does not have, by its name. */
  waiting: ReadonlyMap<string, string>;
  onChange: (engines: string[]) => void;
}) {
  const id = useId();
  const available = engines.filter((entry) => entry.available);
  return (
    <fieldset className="flex min-w-0 flex-col gap-1.5" data-testid="analysis-engines">
      <legend className="text-foreground mb-1 text-xs font-medium">
        {available.length > 1 ? 'Run on (choose several to compare them)' : 'Run on'}
      </legend>
      {engines.map((entry) => {
        const { engine, available: installed, reason } = entry;
        const command = installed || reason === null ? null : installCommandIn(reason);
        const describe = `${id}-${engine}`;
        const need = installed && !chosen.includes(engine) ? waiting.get(engine) : undefined;
        return (
          <div key={engine} className="flex min-w-0 flex-col gap-0.5">
            <div className="flex items-center gap-2 text-xs">
              <label className="text-foreground flex items-center gap-2">
                <input
                  type="checkbox"
                  data-testid={`analysis-engine-${engine}`}
                  checked={chosen.includes(engine)}
                  disabled={!installed}
                  aria-describedby={describe}
                  onChange={(event) =>
                    // The order of the list, so a comparison starts from the same one each time.
                    onChange(
                      engines
                        .map((other) => other.engine)
                        .filter((name) =>
                          name === engine ? event.target.checked : chosen.includes(name),
                        ),
                    )
                  }
                />
                <span className={installed ? undefined : 'text-muted-foreground'}>
                  {engineLabel(engine)}
                </span>
              </label>
              <span id={describe} className="text-muted-foreground">
                {!installed
                  ? 'not available'
                  : onlyInSession(entry)
                    ? 'open session, by itself'
                    : engine === sessionEngine
                      ? 'open session'
                      : ''}
              </span>
            </div>
            {need !== undefined ? (
              <div className="text-muted-foreground ml-5 min-w-0 text-[11px]">
                <ShortText
                  lead="Left out: "
                  text={need}
                  testId={`analysis-engine-left-out-${engine}`}
                  moreLabel={`Why ${engineLabel(engine)} is left out`}
                />
              </div>
            ) : null}
            {!installed && reason !== null ? (
              <div className="text-muted-foreground ml-5 flex min-w-0 items-center gap-1 text-[11px]">
                <ClampedText
                  text={reason}
                  className="truncate"
                  testId={`analysis-engine-reason-${engine}`}
                  moreLabel={`Why ${engineLabel(engine)} is not available`}
                />
                {command !== null ? (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="h-6 shrink-0 px-2"
                    aria-label={`Copy the install command of ${engineLabel(engine)}`}
                    onClick={() => void copyCommand(command)}
                  >
                    Copy command
                  </Button>
                ) : null}
              </div>
            ) : null}
          </div>
        );
      })}
    </fieldset>
  );
}
