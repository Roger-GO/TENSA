import { useMemo, useState } from 'react';
import { Button } from '@/components/ui/button';
import { useCaseStore } from '@/store/case';
import { sortedDisturbances, useDisturbanceStore } from '@/store/disturbance';
import {
  disturbanceTime,
  disturbanceTitle,
  disturbanceWhen,
  disturbedCase,
  sameDisturbance,
  secondsText,
  type DisturbedCase,
} from '@/lib/disturbances';
import type { DisturbanceLocal } from '@/store/disturbance';
import type { CaseEvent, DisturbanceSpec } from '@/api/types';
import { cn } from '@/lib/cn';
import { LazyMount } from '@/components/ui/Lazy';
import { lazyNamed } from '@/lib/lazyNamed';

// The dialog and the three forms inside it are fetched when it is first opened:
// this list is on the first screen of a loaded case, the forms are not.
const AddEventDialog = lazyNamed(() => import('./AddEventDialog'), 'AddEventDialog', 'overlay');

/**
 * ScheduledDisturbances. The list of what the next TDS run will do to the
 * system (a fault, a line trip, a parameter change), with the button that adds
 * one. It sits in the setup of a time-domain run, in the Analysis tab, beside
 * the end time and the engines of the run it acts in.
 *
 * The list has two kinds of row. The user's own are the same slice the
 * Inspector and ``RunButton`` read, so a disturbance added in either place
 * shows in both and is committed at the next TDS run; they can be edited and
 * deleted. The others are read-only: the events the case's own files define
 * (``kundur_full.xlsx`` trips a line at 2 s), which the topology reports because
 * the run applies them though the user never scheduled them. The ones a bundle
 * import or a snapshot restore replayed are put on the user's own list
 * (``adopt`` of the store), and are drawn read-only only until they are.
 *
 * With neither, it says what that means: the run starts from the power flow
 * and nothing in the list or the case disturbs it.
 */

/** What a read-only row says about where the event comes from. */
function origin(event: CaseEvent): string {
  if (event.source === 'restored') return 'Replayed from a bundle or snapshot';
  return event.name != null && event.name !== ''
    ? `Set by the case (${event.name})`
    : 'Set by the case';
}

/** What an event of the case does and when, in the words of the user's own rows. */
function eventWords(event: CaseEvent, about: DisturbedCase): { title: string; when: string } {
  const spec = event.disturbance as DisturbanceSpec | null | undefined;
  // One a snapshot brought is told in full once it is on the list (``adopt``).
  if (spec == null) return { title: 'A disturbance', when: `At ${secondsText(event.t)}` };
  return {
    title: disturbanceTitle(spec, about),
    when:
      spec.kind === 'bus_fault' && event.tc == null
        ? `Applied at ${secondsText(event.t)}, not cleared`
        : disturbanceWhen(spec),
  };
}

/** The case's events, each once: a change of both powers of a load is two of them. */
function eachOnce(events: readonly CaseEvent[]): CaseEvent[] {
  const told = (event: CaseEvent) => event.disturbance as DisturbanceSpec | null | undefined;
  return events.filter((event, at) => {
    const spec = told(event);
    return (
      spec == null ||
      !events.slice(0, at).some((other) => {
        const before = told(other);
        return other.name === event.name && before != null && sameDisturbance(before, spec);
      })
    );
  });
}

/** One row of the list, in the order the run applies them. */
type Row =
  | { kind: 'event'; time: number; event: CaseEvent; index: number }
  | { kind: 'own'; time: number; disturbance: DisturbanceLocal };

type DialogState =
  { mode: 'closed' } | { mode: 'add' } | { mode: 'edit'; id: string; spec: DisturbanceSpec };

export interface ScheduledDisturbancesProps {
  className?: string;
}

export function ScheduledDisturbances({ className }: ScheduledDisturbancesProps) {
  const disturbances = useDisturbanceStore((s) => s.disturbances);
  const addDisturbance = useDisturbanceStore((s) => s.addDisturbance);
  const updateDisturbance = useDisturbanceStore((s) => s.updateDisturbance);
  const removeDisturbance = useDisturbanceStore((s) => s.removeDisturbance);
  const topology = useCaseStore((s) => s.topology);
  const [dialog, setDialog] = useState<DialogState>({ mode: 'closed' });

  const about = useMemo(() => disturbedCase(topology), [topology]);
  // What a snapshot or a bundle brought is on the list once it was adopted.
  const adopted = useDisturbanceStore((s) => s.adopted);
  const events = useMemo(
    () => eachOnce(topology?.events ?? []).filter((e) => !(adopted && e.source === 'restored')),
    [topology, adopted],
  );
  // Time order, the case's events first where one ties with the user's own.
  const rows = useMemo<Row[]>(() => {
    const own = sortedDisturbances(disturbances).map((d): Row => ({
      kind: 'own',
      time: disturbanceTime(d.spec),
      disturbance: d,
    }));
    const fromCase = events.map((event, index): Row => ({
      kind: 'event',
      time: event.t,
      event,
      index,
    }));
    return [...fromCase, ...own].sort((a, b) => a.time - b.time);
  }, [disturbances, events]);

  const openAdd = () => setDialog({ mode: 'add' });
  const openEdit = (d: DisturbanceLocal) => setDialog({ mode: 'edit', id: d.id, spec: d.spec });
  const handleSave = (spec: DisturbanceSpec) => {
    if (dialog.mode === 'add') addDisturbance(spec);
    else if (dialog.mode === 'edit') updateDisturbance(dialog.id, spec);
  };

  return (
    <div
      data-testid="scheduled-disturbances"
      className={cn('flex flex-col gap-2 px-3 pb-3', className)}
    >
      {rows.length === 0 ? (
        <p data-testid="scheduled-disturbances-empty" className="text-muted-foreground text-xs">
          Nothing is scheduled, here or in the case, so nothing disturbs a time-domain run. Add a
          fault, a trip or a change of a load. You can also right-click a bus or a line on the
          diagram.
        </p>
      ) : (
        <>
          <ul data-testid="scheduled-disturbances-list" className="flex flex-col gap-1">
            {rows.map((row) => {
              if (row.kind === 'event') {
                const { title, when } = eventWords(row.event, about);
                return (
                  <li
                    key={`event-${row.index}`}
                    data-testid={`scheduled-case-event-${row.index}`}
                    className="border-border bg-background rounded border border-dashed px-2 py-1 text-xs"
                  >
                    <span className="block">{title}</span>
                    <span className="text-muted-foreground block">{when}</span>
                    <span className="text-muted-foreground block">{origin(row.event)}</span>
                  </li>
                );
              }
              const d = row.disturbance;
              const title = disturbanceTitle(d.spec, about);
              return (
                <li
                  key={d.id}
                  data-testid={`scheduled-disturbance-${d.id}`}
                  className="border-border bg-background flex items-center justify-between gap-2 rounded border px-2 py-1"
                >
                  <button
                    type="button"
                    onClick={() => openEdit(d)}
                    title="Edit this disturbance"
                    data-testid={`scheduled-disturbance-edit-${d.id}`}
                    className={cn(
                      'flex-1 text-left text-xs',
                      'hover:underline focus-visible:underline',
                      'focus-visible:outline-none',
                    )}
                  >
                    <span className="block">{title}</span>
                    <span className="text-muted-foreground block">{disturbanceWhen(d.spec)}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => removeDisturbance(d.id)}
                    aria-label={`Delete: ${title}`}
                    title="Delete this disturbance"
                    data-testid={`scheduled-disturbance-delete-${d.id}`}
                    className={cn(
                      'inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-[var(--radius-sm)]',
                      'text-muted-foreground hover:text-danger hover:bg-danger/10',
                      'transition-colors',
                      'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
                    )}
                  >
                    <svg
                      aria-hidden="true"
                      viewBox="0 0 16 16"
                      width="12"
                      height="12"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.5"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    >
                      <path d="M2.5 4 L13.5 4" />
                      <path d="M6 4 V2.5 H10 V4" />
                      <path d="M3.5 4 L4.5 13.5 L11.5 13.5 L12.5 4" />
                    </svg>
                  </button>
                </li>
              );
            })}
          </ul>
          <p className="text-muted-foreground text-xs">Applied in the next time-domain run.</p>
        </>
      )}
      <Button
        type="button"
        variant="outline"
        size="sm"
        onClick={openAdd}
        data-testid="scheduled-disturbances-add"
        className="self-start text-xs"
      >
        Add disturbance
      </Button>

      <LazyMount when={dialog.mode !== 'closed'} onLoadFailed={() => setDialog({ mode: 'closed' })}>
        <AddEventDialog
          open={dialog.mode !== 'closed'}
          onOpenChange={(next) => {
            if (!next) setDialog({ mode: 'closed' });
          }}
          initialSpec={dialog.mode === 'edit' ? dialog.spec : null}
          onSave={handleSave}
        />
      </LazyMount>
    </div>
  );
}
