import { useCallback, useMemo, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/Input';
import { useAddElement, useCurrentTopology, useTopologySchema } from '@/api/queries';
import { useSessionStore } from '@/store/session';
import { useCaseStore } from '@/store/case';
import { ProblemDetailsError } from '@/api/client';
import type { ParamValue } from '@/api/types';
import { cn } from '@/lib/cn';
import { useMeasurementsNote } from '@/lib/measurementsNote';
import { isUndrawnGroup, UNDRAWN_TEXT } from '@/lib/topology';
import { selectAdded } from '@/components/sld/selectAdded';
import { groupOfKind } from '@/lib/modelGroups';
import { ElementForm } from './ElementForm';
import { CancelConfirmDialog } from './CancelConfirmDialog';
import { elementDefaults } from './elementHelp';
import {
  allElementKinds,
  ELEMENT_KINDS,
  elementKindOf,
  groupElementKinds,
  searchElementKinds,
} from './elementKinds';

/**
 * AddElementPanel — compact slide-over from the right edge of the dock
 * (fixed ~420px wide). The canvas and Inspector remain visible to the
 * left so the user can watch the diagram grow while adding elements
 * (e.g., picking a bus from the dropdown while viewing Bus 1's
 * properties underneath).
 *
 * R18-compliant: this is a slide-over, not a modal — no backdrop
 * click-to-dismiss, no scroll lock, dismissable only via Cancel /
 * back-arrow. The CancelConfirmDialog (destructive) IS a modal.
 *
 * State flow (per the plan's "Submit sequence"):
 *
 *   pick kind → form renders → fill → Submit →
 *     Saving (button locks, spinner) →
 *     201 → topology re-fetch starts → the form resets for the next element,
 *           under a line that names what was added and says the panel stays
 *           open. The form is back before the re-fetch is, and holds no
 *           generator chosen from the case as it was (`ElementForm`)
 *     a refusal → inline error, panel stays open
 *
 * Opened from a bus of the diagram ("Add element here"), the panel says which
 * bus and every form with a bus field opens on it (`addPanelBus`).
 */

/**
 * A caller may name a family, not a model: "Battery" is what the Add a battery
 * button of Frequency control asks for, and it cannot say which storage model
 * the picker has. The panel opens on the most common model of the family, with
 * the picker one click away, rather than on a kind it has no form for (the
 * picker's own values are the model names of `ELEMENT_KINDS`, which is what a
 * row of the Components palette names).
 */
const DEFAULT_KIND_OF_FAMILY: Readonly<Record<string, string>> = {
  Generator: 'PV',
  Load: 'PQ',
  Transformer: 'Transformer2W',
  Battery: 'ESD1',
};

/** The picker kind a requested kind stands for: the family's default, else itself. */
function pickerKindFor(kind: string | null): string | null {
  return kind === null ? null : (DEFAULT_KIND_OF_FAMILY[kind] ?? kind);
}

/** "PV generator 6 on bus 4": what an add made, for the line that confirms it. */
function describeAdded(label: string, params: Readonly<Record<string, ParamValue>>): string {
  const text = (value: ParamValue | undefined) =>
    value === undefined || value === '' ? null : String(value);
  const idx = text(params.idx);
  const bus = text(params.bus);
  return `${label}${idx === null ? '' : ` ${idx}`}${bus === null ? '' : ` on bus ${bus}`}`;
}

/** The entry of the Group list for the kinds listed first. */
const COMMON = '';

/** Whether the picker lists the requested kind without being asked for every model. */
function isCommonKind(requested: string): boolean {
  const kind = pickerKindFor(requested);
  return ELEMENT_KINDS.some((k) => k.value === kind);
}

export interface AddElementPanelProps {
  className?: string;
}

export function AddElementPanel({ className }: AddElementPanelProps) {
  const measurementsNote = useMeasurementsNote();
  const open = useCaseStore((s) => s.addPanelOpen);
  const requestedKind = useCaseStore((s) => s.addPanelKind);
  const dirty = useCaseStore((s) => s.addPanelDirty);
  const setKind = useCaseStore((s) => s.setAddPanelKind);
  const closeAddPanel = useCaseStore((s) => s.closeAddPanel);
  const openAddPanelOnBus = useCaseStore((s) => s.openAddPanelOnBus);
  const setDirty = useCaseStore((s) => s.setAddPanelDirty);
  // The bus "Add element here" was chosen on, which each form opens on.
  const seedBus = useCaseStore((s) => s.addPanelBus);
  const sessionId = useSessionStore((s) => s.sessionId);
  const addMutation = useAddElement();
  const schema = useTopologySchema();
  const topology = useCurrentTopology();
  const baseMva = topology?.base_mva ?? null;
  const [serverError, setServerError] = useState<string | null>(null);
  // What the server refused goes once the form no longer holds it.
  const clearServerError = useCallback(() => setServerError(null), []);
  const [confirmCancelOpen, setConfirmCancelOpen] = useState(false);
  // Building a system means adding many elements in a row, so the panel stays
  // OPEN after a successful add and resets the form for the next element
  // (close explicitly via the ✕). ``addedCount`` bumps the form ``key`` so it
  // remounts with fresh defaults; ``lastAdded`` drives a brief confirmation.
  const [addedCount, setAddedCount] = useState(0);
  const [lastAdded, setLastAdded] = useState<string | null>(null);
  const panelRef = useRef<HTMLElement>(null);

  // The picker lists the common kinds. Once every model is asked for, or the
  // panel was opened on one of the others (a row of the palette), a group is
  // chosen or a word searched, and it lists the kinds of that: all of them in
  // one list are some 150.
  const [showAll, setShowAll] = useState(false);
  const [chosenGroup, setChosenGroup] = useState<string | null>(null);
  const [kindQuery, setKindQuery] = useState('');
  const everyKind = useMemo(() => allElementKinds(schema.data), [schema.data]);
  const everyGroup = useMemo(() => groupElementKinds(everyKind), [everyKind]);
  const common = requestedKind === null || isCommonKind(requestedKind);
  const allShown = showAll || !common;
  const searching = allShown && kindQuery.trim() !== '';

  // The confirmation is about this visit to the panel: the next time it opens,
  // the element it names was added a while ago.
  if (!open && lastAdded !== null) setLastAdded(null);

  if (!open) return null;

  const kind = pickerKindFor(requestedKind);

  const requestClose = () => {
    if (dirty) {
      setConfirmCancelOpen(true);
      return;
    }
    closeAddPanel();
    setServerError(null);
  };

  const kindEntry = kind === null ? undefined : elementKindOf(kind);
  // With no group chosen, the one of a kind the common list does not have.
  const group =
    chosenGroup ??
    (common
      ? COMMON
      : (everyGroup.find((s) => s.kinds.some((k) => k.value === kind))?.group ?? COMMON));
  const listed = searching
    ? searchElementKinds(kindQuery, everyKind)
    : allShown && group !== COMMON
      ? (everyGroup.find((s) => s.group === group)?.kinds ?? [])
      : ELEMENT_KINDS;
  const sections = groupElementKinds(listed);
  // The kind of the form below, when the list as it is narrowed leaves it out.
  const kept = kindEntry !== undefined && !listed.some((k) => k.value === kind) ? kindEntry : null;
  const submitModel = kindEntry?.submitModel ?? '';
  const undrawn = isUndrawnGroup(schema.data?.kinds?.[submitModel]?.group);
  const formModel = submitModel; // ElementForm renders fields from this model's schema.
  // What the kind itself sets (a transformer's tap and its flag), then what the model opens
  // with for this case (a battery's rating is the system base).
  const defaultParams = kindEntry?.defaultParams ?? elementDefaults(submitModel, { baseMva });

  const handleSubmit = (params: Record<string, ParamValue>) => {
    if (!sessionId || !submitModel) return;
    setServerError(null);
    // What the kind sets goes with the values of the form (a transformer is marked as one).
    // The user can override by editing the field on the form.
    const finalParams = defaultParams ? { ...defaultParams, ...params } : params;
    addMutation.mutate(
      { sessionId, body: { model: submitModel, params: finalParams } },
      {
        onSuccess: () => {
          // Keep the panel OPEN so the user can add the next element without
          // re-opening it (building a system is many adds in a row). Reset the
          // form via a key bump and clear the dirty flag; the kind is kept so
          // a run of same-kind adds (e.g. 9 buses) is fast. ✕ closes manually.
          setServerError(null);
          setDirty(false);
          setLastAdded(describeAdded(kindEntry?.label ?? submitModel, finalParams));
          setAddedCount((c) => c + 1);
          // Properties shows it once the panel is closed, as after a draft is added.
          selectAdded(submitModel, groupOfKind(submitModel, schema.data), finalParams);
          // The submit button is at the foot of a long form and the line that
          // confirms the add at its head: bring the head back into view.
          if (panelRef.current) panelRef.current.scrollTop = 0;
        },
        onError: (err) => {
          if (err instanceof ProblemDetailsError) {
            setServerError(err.detail ?? err.title ?? 'Add rejected');
          } else {
            setServerError(err.message ?? 'Add failed');
          }
        },
      },
    );
  };

  // The name of the bus the panel was opened from, or null once the case has no such bus.
  const seedBusName =
    seedBus === null
      ? null
      : ((topology?.buses ?? []).find((b) => String(b.idx) === seedBus)?.name ?? null);

  return (
    <>
      <aside
        ref={panelRef}
        role="region"
        aria-label="Add element"
        data-testid="add-element-panel"
        className={cn(
          // ``pointer-events-auto`` opts THIS visible panel into hit-testing.
          // Required because v3 AppShell's dock-overlay wrapper is
          // ``pointer-events-none`` to avoid blocking chassis clicks.
          'pointer-events-auto absolute inset-y-0 right-0 z-30',
          // Compact fixed width so the canvas stays visible while the
          // user adds elements; max-w guards small viewports.
          'w-[420px] max-w-[90vw]',
          'bg-background border-border border-l shadow-xl',
          'flex flex-col gap-3 overflow-auto p-4',
          className,
        )}
      >
        <header className="flex items-center justify-between">
          <h2 className="text-foreground font-semibold">Add element</h2>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={requestClose}
            aria-label="Close add-element panel"
            data-testid="add-element-close"
          >
            ✕
          </Button>
        </header>
        {measurementsNote !== null ? (
          <p data-testid="add-element-measurements-note" className="text-warning text-xs">
            {measurementsNote}
          </p>
        ) : null}

        <div className="flex flex-col gap-1">
          {allShown && everyKind.length > ELEMENT_KINDS.length ? (
            <div className="mb-1 flex flex-col gap-1">
              <label
                htmlFor="add-element-group"
                className="text-muted-foreground text-xs font-medium"
              >
                Group
              </label>
              <select
                id="add-element-group"
                data-testid="add-element-group"
                value={group}
                disabled={searching}
                onChange={(e) => setChosenGroup(e.target.value)}
                className="bg-background border-border h-8 rounded border px-2 text-sm"
              >
                <option value={COMMON}>Common kinds ({ELEMENT_KINDS.length})</option>
                {everyGroup.map((section) => (
                  <option key={section.group} value={section.group}>
                    {section.group} ({section.kinds.length})
                  </option>
                ))}
              </select>
              <Input
                type="text"
                value={kindQuery}
                onChange={setKindQuery}
                placeholder={`Search all ${everyKind.length} kinds`}
                aria-label="Search all kinds"
                data-testid="add-element-kind-search"
                className="h-7 w-full py-0 text-xs"
              />
              <p
                role="status"
                data-testid="add-element-kind-count"
                className={searching ? 'text-muted-foreground text-[11px] leading-none' : 'sr-only'}
              >
                {searching
                  ? `${listed.length} of ${everyKind.length} kinds, in the list below`
                  : ''}
              </p>
            </div>
          ) : null}
          <label htmlFor="add-element-kind" className="text-muted-foreground text-xs font-medium">
            Kind
          </label>
          <select
            id="add-element-kind"
            data-testid="add-element-kind"
            value={kind ?? ''}
            onChange={(e) => {
              setKind(e.target.value || null);
              // What the server refused was a value of the form this replaces.
              setServerError(null);
            }}
            className="bg-background border-border h-8 rounded border px-2 text-sm"
          >
            <option value="" disabled>
              Pick a kind…
            </option>
            {kept === null ? null : <option value={kept.value}>{kept.label}</option>}
            {sections.map(({ group: name, kinds }) => (
              <optgroup key={name} label={name}>
                {kinds.map((k) => (
                  <option key={k.value} value={k.value}>
                    {k.label}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
          {common && everyKind.length > ELEMENT_KINDS.length ? (
            <button
              type="button"
              onClick={() => {
                setShowAll((shown) => !shown);
                setChosenGroup(null);
                setKindQuery('');
              }}
              aria-expanded={showAll}
              data-testid="add-element-all-kinds"
              className={cn(
                'text-muted-foreground hover:text-foreground self-start text-[11px] underline underline-offset-2',
                'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
              )}
            >
              {showAll
                ? 'List only the common kinds'
                : `List all ${everyKind.length} kinds, by group`}
            </button>
          ) : null}
          {undrawn ? (
            <p
              data-testid="add-element-undrawn"
              className="text-muted-foreground text-[11px] leading-snug"
            >
              {UNDRAWN_TEXT}
            </p>
          ) : null}
        </div>

        {seedBus !== null && seedBusName !== null ? (
          <div
            data-testid="add-element-seed-bus"
            className={cn(
              'border-border bg-muted/40 text-muted-foreground',
              'rounded-[var(--radius-sm)] border px-2 py-1 text-[11px] leading-snug',
            )}
          >
            Adding on bus{' '}
            <span className="text-foreground font-mono">
              {seedBusName !== seedBus ? `${seedBusName} (idx ${seedBus})` : seedBus}
            </span>
            : a form that has a bus opens with it chosen.
          </div>
        ) : null}

        {lastAdded ? (
          <div
            role="status"
            data-testid="add-element-success"
            className={cn(
              'border-success/30 bg-success/10 text-foreground',
              'rounded-[var(--radius-sm)] border px-2 py-1 text-[11px] leading-snug',
            )}
          >
            Added {lastAdded}. The panel stays open for the next element: pick another Kind above,
            or close the panel when you are done.
          </div>
        ) : null}

        {kind && schema.data && formModel ? (
          <ElementForm
            // A fresh form after each add, and when it is sent to another bus.
            key={`${formModel}-${addedCount}-${seedBus ?? ''}`}
            model={formModel}
            kindHint={kind}
            defaultParams={defaultParams}
            seedBus={seedBus}
            // From a battery or a machine on a bus without a static generator:
            // the PV form on that bus. The panel stays on the bus, so the form
            // that asked comes back with the bus and the new generator chosen.
            onAddGenerator={(bus) => {
              openAddPanelOnBus(bus);
              setKind('PV');
              setServerError(null);
            }}
            saving={addMutation.isPending}
            serverError={serverError}
            onSubmit={handleSubmit}
            onCancel={requestClose}
            onDirtyChange={setDirty}
            onEdit={clearServerError}
          />
        ) : (
          <p className="text-muted-foreground text-xs">
            Pick a kind above to start filling out the form.
          </p>
        )}
      </aside>
      <CancelConfirmDialog
        open={confirmCancelOpen}
        onCancel={() => setConfirmCancelOpen(false)}
        onConfirm={() => {
          setConfirmCancelOpen(false);
          closeAddPanel();
          setServerError(null);
        }}
      />
    </>
  );
}
