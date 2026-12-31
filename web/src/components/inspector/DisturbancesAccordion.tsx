import { useMemo, useState } from 'react';
import { Button } from '@/components/ui/button';
import { BoltIcon, EmptyState } from '@/components/ui/EmptyState';
import { useCaseStore } from '@/store/case';
import { sortedDisturbances, useDisturbanceStore } from '@/store/disturbance';
import {
  blankFault,
  blankTrip,
  disturbanceSummary,
  disturbedCase,
  disturbedKey,
} from '@/lib/disturbances';
import type { DisturbanceLocal } from '@/store/disturbance';
import type { DisturbanceSpec, TopologySummary } from '@/api/types';
import type { SelectedElement } from '@/store/case';
import { unitGenerators } from '@/lib/generatingUnits';
import { findTopologyEntry } from '@/lib/topology';
import { AddEventDialog } from '@/components/disturbance/AddEventDialog';
import { cn } from '@/lib/cn';

/**
 * The disturbances that act on the selected element, with Edit and Delete, and an Add button
 * whose form starts on the element.
 *
 * A disturbance names its element by key, and the selection is an element of the topology, so
 * the two are held against each other by key. A generator is one with the machine that takes
 * its place in a run (the diagram draws them as one symbol) and with the unit a trip or a
 * reference change names: any of them lists what acts on the others.
 */
/** The keys a disturbance can name the selected element by. */
function keysOf(topology: TopologySummary | null, selected: SelectedElement): ReadonlySet<string> {
  if (topology === null) return new Set();
  const own = findTopologyEntry(topology, selected)?.key;
  const unit = unitGenerators(topology, selected).map((member) => member.entry.key);
  const keys = [own, ...unit].filter((key) => key != null);
  const units = selected.kind === 'generator' ? keys.map((key) => key.split('/', 1)[0]!) : [];
  return new Set([...keys, ...units]);
}

export interface DisturbancesAccordionProps {
  className?: string;
}

export function DisturbancesAccordion({ className }: DisturbancesAccordionProps) {
  const selectedElement = useCaseStore((s) => s.selectedElement);
  const topology = useCaseStore((s) => s.topology);
  const disturbances = useDisturbanceStore((s) => s.disturbances);
  const addDisturbance = useDisturbanceStore((s) => s.addDisturbance);
  const updateDisturbance = useDisturbanceStore((s) => s.updateDisturbance);
  const removeDisturbance = useDisturbanceStore((s) => s.removeDisturbance);

  type DialogState =
    { mode: 'closed' } | { mode: 'add' } | { mode: 'edit'; id: string; spec: DisturbanceSpec };
  const [dialog, setDialog] = useState<DialogState>({ mode: 'closed' });

  const about = useMemo(() => disturbedCase(topology), [topology]);
  const filtered = useMemo<DisturbanceLocal[]>(() => {
    if (!selectedElement) return [];
    const keys = keysOf(topology, selectedElement);
    const matching = disturbances.filter((d) => keys.has(disturbedKey(d.spec)));
    return sortedDisturbances(matching);
  }, [disturbances, selectedElement, topology]);

  // What the form starts on: a fault on a bus, a change of a load, a trip of anything else that
  // has one. Memoized, since the dialog starts again on another draft.
  const seedSpec = useMemo<DisturbanceSpec | null>(() => {
    if (!selectedElement || topology === null) return null;
    const entry = findTopologyEntry(topology, selectedElement);
    const key = entry?.key ?? '';
    switch (selectedElement.kind) {
      case 'bus':
        return blankFault(key);
      case 'line':
      case 'transformer':
        return blankTrip(key);
      case 'generator':
        return { kind: 'gen_trip', target: key.split('/', 1)[0]!, t: 1 };
      case 'load': {
        const { p_mw, q_mvar } = entry?.fields ?? {};
        if (typeof p_mw !== 'number' || typeof q_mvar !== 'number') return null;
        return { kind: 'load_step', target: key, t: 1, p_mw, q_mvar };
      }
      default:
        return null;
    }
  }, [selectedElement, topology]);

  if (!selectedElement) {
    return (
      <div data-testid="disturbances-accordion" className={cn('flex flex-col gap-2', className)}>
        <EmptyState
          icon={<BoltIcon />}
          title="No disturbances"
          description="Select an element to manage disturbances on it."
          emptyStateKey="disturbances-accordion-no-selection"
          className="py-4"
        />
      </div>
    );
  }

  const openAdd = () => setDialog({ mode: 'add' });
  const openEdit = (d: DisturbanceLocal) => setDialog({ mode: 'edit', id: d.id, spec: d.spec });
  const closeDialog = (next: boolean) => {
    if (!next) setDialog({ mode: 'closed' });
  };
  const handleSave = (spec: DisturbanceSpec) => {
    if (dialog.mode === 'add') addDisturbance(spec);
    else if (dialog.mode === 'edit') updateDisturbance(dialog.id, spec);
  };

  return (
    <div data-testid="disturbances-accordion" className={cn('flex flex-col gap-2', className)}>
      <div className="flex items-center justify-between">
        <span className="text-muted-foreground text-xs">
          {filtered.length} on {selectedElement.kind} {selectedElement.idx}
        </span>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={openAdd}
          data-testid="disturbances-accordion-add"
          className={cn(
            'h-7 gap-1 px-2 text-xs font-medium',
            // Tinted ghost so the add affordance reads as the primary
            // action in this section without competing with the section
            // header for visual weight.
            'text-primary border-primary/30 hover:bg-primary/10 border',
          )}
        >
          <span aria-hidden className="text-base leading-none">
            +
          </span>
          Add
        </Button>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          icon={<BoltIcon />}
          title="No disturbances"
          description="Nothing is scheduled on this element."
          emptyStateKey="disturbances-accordion-empty"
          className="py-4"
        />
      ) : (
        <ul data-testid="disturbances-accordion-list" className="flex flex-col gap-1">
          {filtered.map((d) => (
            <li
              key={d.id}
              data-testid={`disturbances-accordion-row-${d.id}`}
              className="border-border bg-background flex items-center justify-between gap-2 rounded border px-2 py-1"
            >
              <button
                type="button"
                onClick={() => openEdit(d)}
                data-testid={`disturbances-accordion-edit-${d.id}`}
                className={cn(
                  'flex-1 text-left text-xs',
                  'hover:underline focus-visible:underline',
                  'focus-visible:outline-none',
                )}
              >
                {disturbanceSummary(d.spec, about)}
              </button>
              <button
                type="button"
                onClick={() => removeDisturbance(d.id)}
                aria-label={`Delete: ${disturbanceSummary(d.spec, about)}`}
                title="Delete this disturbance"
                data-testid={`disturbances-accordion-delete-${d.id}`}
                className={cn(
                  'inline-flex h-6 w-6 items-center justify-center rounded-[var(--radius-sm)]',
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
          ))}
        </ul>
      )}

      <AddEventDialog
        open={dialog.mode !== 'closed'}
        onOpenChange={closeDialog}
        initialSpec={dialog.mode === 'edit' ? dialog.spec : null}
        seedSpec={seedSpec}
        onSave={handleSave}
      />
    </div>
  );
}
