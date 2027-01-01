import { useMemo, useState } from 'react';
import { EditElementButton } from '@/components/elements/EditElementButton';
import { useCaseStore } from '@/store/case';
import { editedParams, useEditJournalStore } from '@/store/editJournal';
import { usePflowStore } from '@/store/pflow';
import { useUnitsStore } from '@/store/units';
import { useCurrentTopology, useNotGiven, useTopologySchema } from '@/api/queries';
import type { ParamValue, TopologyEntry, TopologyParamMeta } from '@/api/types';
import type { SelectedElement } from '@/store/case';
import { findTopologyEntry } from '@/lib/topology';
import { cn } from '@/lib/cn';
import { NOT_GIVEN, notGivenTitle } from '@/lib/notGiven';
import { useMeasurementsNote } from '@/lib/measurementsNote';
import { useRunUnderWay } from '@/lib/runUnderWay';
import {
  CONSTANTS_PARAM,
  CONSTANTS_TEXT,
  enginesInFull,
  kindInfoOf,
  type KindInfo,
} from '@/lib/kindEngines';
import { entryBaseKv, formatDisplayed, unratedBusIdx, voltageDisplay } from '@/lib/units';
import { branchBaseEquivalent, systemBaseEquivalent } from '@/components/elements/elementHelp';
import { busRatedVoltage } from '@/components/elements/elementValues';
import { fieldsOf, shownValue, usualValue } from '@/components/elements/formFields';
import { assessVoltage, busVoltageLimits, voltageStatusText } from '@/components/sld/voltage';
import { formatLoading, loadingCheckText } from '@/components/sld/loading';
import { ModifiedFromOriginalDot } from './ModifiedFromOriginalDot';

/**
 * ElementFormFields.
 *
 * Renders the per-element-kind property form for the currently selected
 * element. Mounted by the ``PropertiesAccordion`` section of the Inspector.
 *
 * Three render branches:
 *
 * 1. No case loaded → minimal placeholder text.
 * 2. Case loaded but no selection → minimal placeholder text.
 * 3. Element selected → a line on how to edit + the ``PropertiesBody``
 *    (definition-list of params with inline edit affordances).
 *
 * A value can be changed at any time, whatever ran before; only while a run
 * is under way does the session take nothing else, and the form says so.
 */

/**
 * Format a single parameter value for display. Numbers get a fixed-
 * decimal representation; booleans become "true"/"false"; strings pass
 * through unchanged.
 */
function formatValue(v: number | string | boolean): string {
  if (typeof v === 'number') {
    if (!Number.isFinite(v)) return String(v);
    if (Number.isInteger(v)) return String(v);
    return v.toPrecision(6);
  }
  if (typeof v === 'boolean') return v ? 'true' : 'false';
  return v;
}

/** What the Inspector says about the selected bus once a power flow has solved it. */
interface BusReading {
  v: number;
  /** Where `v` stands against the bus's own limits, in words. */
  status: string | null;
  /** The bus's rated voltage in kV when the case gives one, else `null`. */
  baseKv: number | null;
}

/** What the Inspector says about the selected line or transformer once a power flow has solved it. */
interface BranchReading {
  /** The loading against the rating, in percent, and the rating in MVA; `null` when the case sets none. */
  loading: { pct: number; ratingMva: number } | null;
  /** Where the loading stands against the rating, in words. */
  check: string | null;
}

/** A parameter that names the element or links it to a bus is not edited in place. */
function isIdentifierParam(key: string, meta: TopologyParamMeta | undefined): boolean {
  return key === 'idx' || key === 'name' || meta?.kind === 'bus_idx';
}

const EMPTY_OVERRIDES: Readonly<Record<string, ParamValue>> = {};

const EDIT_HINT = 'Click the pencil beside a value to change it.';
const BUS_EDIT_HINT =
  'The bus is judged on its two voltage limits. Click the pencil beside one to change it.';
const LINE_EDIT_HINT =
  'The loading is judged on the flow limit. Click the pencil beside a value to change it.';

/** The line of guidance under the Properties heading for an element of this model. */
function editHint(kind: string): string {
  if (kind === 'Bus') return BUS_EDIT_HINT;
  if (kind === 'Line') return LINE_EDIT_HINT;
  return EDIT_HINT;
}

interface PropertiesBodyProps {
  entry: TopologyEntry | null;
  selected: SelectedElement;
  /** Whether per-field edit affordances should render. */
  editable: boolean;
  /** The fields the case has for an element of the network, in TENSA's words; none for another. */
  fields: readonly TopologyParamMeta[];
  /** Per-field metadata from the topology schema; falls back to read-only when missing. */
  paramMetas: Map<string, TopologyParamMeta>;
  /** What the schema says of the model, or `null` for one it does not list. */
  kindInfo: KindInfo | null;
  /** A bus's solved voltage and where it stands against its limits, after a power flow. */
  busReading: BusReading | null;
  /** A line's solved loading against its rating, after a power flow. */
  branchReading: BranchReading | null;
  /** The system base in MVA, for what a per-unit power is in MW; `null` when the case gives none. */
  baseMva: number | null;
  /** The rated voltage of the `bus1` of a branch in kV, or `null`. */
  busKv: number | null;
}

function PropertiesBody({
  entry,
  selected,
  editable,
  fields,
  paramMetas,
  kindInfo,
  busReading,
  branchReading,
  baseMva,
  busKv,
}: PropertiesBodyProps) {
  // Local optimistic mirror so an edited value is reflected immediately
  // without waiting for the topology re-fetch round-trip. It belongs to the
  // topology entry it was made on: once that entry is replaced (the re-fetch
  // after the edit, a reload that put the file's values back) or another
  // element is selected, the topology is the truth again and the mirror is
  // ignored, so the Inspector never shows a value the case no longer holds.
  const [mirror, setMirror] = useState<{
    source: TopologyEntry | null;
    values: Readonly<Record<string, ParamValue>>;
  }>({ source: null, values: EMPTY_OVERRIDES });
  const unitMode = useUnitsStore((s) => s.mode);
  const notGiven = useNotGiven();
  const [showMore, setShowMore] = useState(false);
  // The params changed since the case was opened, each marked beside its name.
  const journal = useEditJournalStore((s) => s.entries);
  const edited = useMemo(
    () => new Set(entry ? editedParams(journal, entry.kind, String(entry.idx)) : []),
    [journal, entry],
  );

  if (!entry) {
    return (
      <p className="text-muted-foreground text-xs">
        No parameters available for {selected.kind} {selected.idx}.
      </p>
    );
  }
  const overrides = mirror.source === entry ? mirror.values : EMPTY_OVERRIDES;
  // What the case says of an element of the network, field by field, and then what an engine
  // has of it besides, by the engine's names.
  const own = new Map(fields.map((meta) => [meta.name, meta]));
  const said = new Set(fields.flatMap((meta) => (meta.param ? [meta.param] : [])));
  const fieldValues = fields.map((meta): [string, ParamValue] => [
    meta.name,
    overrides[meta.name] ??
      entry.fields?.[meta.name] ??
      (meta.kind === 'bus_idx' ? entry.params?.[meta.param ?? meta.name] : undefined) ??
      '',
  ]);
  const params = {
    ...Object.fromEntries(Object.entries(entry.params ?? {}).filter(([key]) => !said.has(key))),
    ...Object.fromEntries(Object.entries(overrides).filter(([key]) => !own.has(key))),
  };
  // What a unit costs and how it may move is only there once it is given, so the ones it
  // lacks have a row to give them in.
  const absent = [...paramMetas.values()].filter(
    (meta) => editable && own.size === 0 && meta.group === 'operation' && !(meta.name in params),
  );
  // The ones that are seldom set stay behind a button, but for one that is not
  // what ANDES would take by itself, or that was changed here.
  const isTuckedAway = (key: string, value: ParamValue): boolean => {
    if (own.size > 0) {
      const field = own.get(key);
      if (edited.has(key)) return false;
      if (field === undefined) return key !== CONSTANTS_PARAM;
      return field.more === true && (value === '' || value === usualValue(field));
    }
    const meta = paramMetas.get(key);
    if (meta?.more !== true || edited.has(key)) return false;
    const fallback = meta.default ?? null;
    return fallback === null ? value === '' : String(value) === String(fallback);
  };
  const allEntries: Array<[string, ParamValue]> = [
    ...fieldValues,
    ...Object.entries(params),
    ...absent.map((meta): [string, ParamValue] => [meta.name, '']),
  ];
  const tuckedAway = allEntries.filter(([key, value]) => isTuckedAway(key, value)).length;
  const entries = showMore
    ? allEntries
    : allEntries.filter(([key, value]) => !isTuckedAway(key, value));
  return (
    <dl
      data-testid="inspector-properties"
      className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 text-sm"
    >
      <dt className="text-muted-foreground font-mono text-xs">{own.size > 0 ? 'ID' : 'idx'}</dt>
      <dd className="text-foreground font-mono text-xs">{String(entry.idx)}</dd>
      <dt className="text-muted-foreground font-mono text-xs">name</dt>
      <dd className="text-foreground truncate text-xs">{entry.name}</dd>
      <dt className="text-muted-foreground font-mono text-xs">kind</dt>
      <dd className="text-foreground font-mono text-xs">{entry.kind}</dd>
      {kindInfo === null ? null : (
        <>
          <dt className="text-muted-foreground font-mono text-xs">engines</dt>
          <dd data-testid="inspector-engines" className="text-foreground text-xs leading-snug">
            {enginesInFull(kindInfo)}
          </dd>
        </>
      )}
      {busReading !== null ? (
        <>
          <dt className="text-muted-foreground font-mono text-xs">voltage</dt>
          <dd data-testid="inspector-bus-voltage" className="text-foreground font-mono text-xs">
            {formatDisplayed(busReading.v, voltageDisplay(unitMode, busReading.baseKv), 4)}
          </dd>
          {busReading.status !== null ? (
            <>
              <dt className="text-muted-foreground font-mono text-xs">limit check</dt>
              <dd
                data-testid="inspector-bus-limit-check"
                className="text-foreground font-mono text-xs"
              >
                {busReading.status}
              </dd>
            </>
          ) : null}
        </>
      ) : null}
      {branchReading !== null ? (
        <>
          <dt className="text-muted-foreground font-mono text-xs">loading</dt>
          <dd data-testid="inspector-line-loading" className="text-foreground font-mono text-xs">
            {branchReading.loading === null
              ? 'no rating'
              : `${formatLoading(branchReading.loading.pct)} of ${branchReading.loading.ratingMva.toFixed(1)} MVA`}
          </dd>
          {branchReading.check !== null ? (
            <>
              <dt className="text-muted-foreground font-mono text-xs">loading check</dt>
              <dd
                data-testid="inspector-line-loading-check"
                className="text-foreground font-mono text-xs"
              >
                {branchReading.check}
              </dd>
            </>
          ) : null}
        </>
      ) : null}
      {entries.length === 0 ? (
        <p className="text-muted-foreground col-span-2 mt-2 text-xs">
          The case holds no other parameters of it.
        </p>
      ) : (
        entries.map(([key, value]) => {
          const field = own.get(key);
          const meta = field ?? paramMetas.get(key);
          if (key === CONSTANTS_PARAM && meta === undefined) {
            return (
              <div key={key} className="contents">
                <dt className="text-muted-foreground font-mono text-xs">{key}</dt>
                <dd className="flex flex-col gap-1 text-xs">
                  <span
                    data-testid="inspector-constants"
                    className="text-foreground font-mono break-words"
                  >
                    {String(value)}
                  </span>
                  <span
                    data-testid="inspector-constants-note"
                    className="text-muted-foreground leading-snug"
                  >
                    {CONSTANTS_TEXT}
                  </span>
                </dd>
              </div>
            );
          }
          const isIdentifierField = isIdentifierParam(key, meta);
          // What the case does not say of an element of the network is not among its fields.
          const leftOut =
            field !== undefined
              ? value === ''
              : !(key in overrides) && value !== '' && notGiven(entry, key);
          // What an engine takes in its place: the same number for a voltage per unit, and one
          // in units of its own for the rest, which would mislead beside this field.
          const standsIn =
            field === undefined
              ? value
              : field.unit === 'pu'
                ? entry.params?.[field.param!]
                : undefined;
          const canEditThisField = editable && meta !== undefined && !isIdentifierField;
          // A power per unit of the system base, in the unit a user thinks in:
          // at rest too, since the value is typed in pu whatever the display units.
          const equivalent =
            field !== undefined
              ? null
              : (systemBaseEquivalent(entry.kind, key, value, { baseMva }) ??
                branchBaseEquivalent(entry.kind, key, params, { baseMva, busKv }));
          return (
            <div key={key} className="contents">
              <dt
                title={[field?.name, meta?.info].filter(Boolean).join(': ') || undefined}
                className={cn(
                  'text-muted-foreground flex items-center gap-1 text-xs',
                  field === undefined && 'font-mono',
                )}
              >
                {meta?.label ?? key}
                {edited.has(key) ? <ModifiedFromOriginalDot param={key} /> : null}
              </dt>
              <dd className="text-foreground font-mono text-xs">
                {canEditThisField && meta ? (
                  <EditElementButton
                    // A field of a transformer is named as one (`heldAs` in `lib/fieldWords.ts`).
                    model={
                      field !== undefined && selected.kind === 'transformer'
                        ? 'Transformer'
                        : entry.kind
                    }
                    idx={String(entry.idx)}
                    meta={meta}
                    value={value}
                    notGiven={leftOut}
                    enabled
                    onUpdated={(next) =>
                      setMirror((curr) => ({
                        source: entry,
                        values: { ...(curr.source === entry ? curr.values : {}), [key]: next },
                      }))
                    }
                  />
                ) : (
                  <span title={leftOut ? notGivenTitle(value) : undefined}>
                    {leftOut ? NOT_GIVEN : field ? shownValue(value) : formatValue(value)}
                    {meta?.unit ? (
                      <span className="text-muted-foreground ml-1 text-[10px]">{meta.unit}</span>
                    ) : null}
                  </span>
                )}
                {leftOut && standsIn !== undefined ? (
                  <span
                    data-testid={`inspector-stands-in-${key}`}
                    className="text-muted-foreground block text-[10px]"
                  >
                    {`${formatValue(standsIn)} is taken where one is needed`}
                  </span>
                ) : null}
                {equivalent !== null && !leftOut ? (
                  <span
                    data-testid={`inspector-equivalent-${key}`}
                    className="text-muted-foreground block text-[10px]"
                  >
                    {equivalent}
                  </span>
                ) : null}
              </dd>
            </div>
          );
        })
      )}
      {tuckedAway > 0 ? (
        <div className="col-span-2">
          <button
            type="button"
            aria-expanded={showMore}
            onClick={() => setShowMore((shown) => !shown)}
            data-testid="inspector-more-params"
            className={cn(
              'text-muted-foreground hover:text-foreground text-[11px] underline underline-offset-2',
              'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
            )}
          >
            {showMore
              ? own.size > 0
                ? 'Hide what is seldom set'
                : 'Hide the parameters left at their default'
              : own.size > 0
                ? `More (${tuckedAway}), seldom set`
                : `More parameters (${tuckedAway}), left at their default`}
          </button>
        </div>
      ) : null}
    </dl>
  );
}

export interface ElementFormFieldsProps {
  className?: string;
}

/**
 * Renders the form-by-type body for the currently selected element.
 * Self-contained — reads topology, selection, and pflow state directly
 * from the relevant stores. Renders nothing when no case is loaded or no
 * selection exists; the parent (PropertiesAccordion) says so in those cases.
 */
export function ElementFormFields({ className }: ElementFormFieldsProps) {
  const selectedElement = useCaseStore((s) => s.selectedElement);
  const topology = useCurrentTopology();
  const runUnderWay = useRunUnderWay();
  const measurementsNote = useMeasurementsNote();
  const schema = useTopologySchema();
  const pflow = usePflowStore((s) => s.lastRun);

  const entry = useMemo(() => {
    if (!topology || !selectedElement) return null;
    return findTopologyEntry(topology, selectedElement);
  }, [topology, selectedElement]);

  const paramMetas = useMemo(() => {
    const map = new Map<string, TopologyParamMeta>();
    if (!entry || !schema.data) return map;
    const list = schema.data.models[entry.kind] ?? [];
    for (const meta of list) map.set(meta.name, meta);
    return map;
  }, [entry, schema.data]);

  // The fields the case has for it. What a branch can be given by instead of its impedance
  // per unit is no field of the case.
  const fields = useMemo<readonly TopologyParamMeta[]>(() => {
    if (!entry || !selectedElement || Object.keys(entry.fields ?? {}).length === 0) return [];
    const kind = selectedElement.kind === 'transformer' ? 'Transformer2W' : entry.kind;
    const listed = fieldsOf(schema.data, kind, entry.kind);
    return listed.filter((m) => m.param && m.name !== 'idx' && m.name !== 'name');
  }, [entry, selectedElement, schema.data]);

  // A bus's solved voltage and the verdict on it, so the limits it is edited
  // against sit beside what they are judged on.
  const busReading = useMemo<BusReading | null>(() => {
    if (selectedElement?.kind !== 'bus' || !entry || !pflow?.converged) return null;
    const v = pflow.bus_voltages[String(entry.idx)];
    if (typeof v !== 'number' || !Number.isFinite(v)) return null;
    return {
      v,
      status: voltageStatusText(assessVoltage(v, busVoltageLimits(entry))),
      baseKv: entryBaseKv(entry, unratedBusIdx(topology)),
    };
  }, [selectedElement, entry, pflow, topology]);

  // A line's or a transformer's loading against its rating, so the rating it is
  // edited against sits beside what it is judged on.
  const branchReading = useMemo<BranchReading | null>(() => {
    if (
      (selectedElement?.kind !== 'line' && selectedElement?.kind !== 'transformer') ||
      !entry ||
      !pflow?.converged
    ) {
      return null;
    }
    const flow = pflow.line_flows?.[String(entry.idx)];
    if (!flow) return null;
    const pct = flow.loading_pct;
    const ratingMva = flow.rate_a;
    const loading =
      typeof pct === 'number' &&
      Number.isFinite(pct) &&
      typeof ratingMva === 'number' &&
      Number.isFinite(ratingMva)
        ? { pct, ratingMva }
        : null;
    return { loading, check: loadingCheckText(loading?.pct) };
  }, [selectedElement, entry, pflow]);

  if (!selectedElement) return null;

  const editable = topology !== null && runUnderWay === null;
  // Say how to edit, once, where it can be done: the pencils are small, and a
  // first-time user has no other cue that the values are editable.
  const hasEditableParams =
    entry !== null &&
    Object.keys(entry.params ?? {}).some((key) => {
      const meta = paramMetas.get(key);
      return meta !== undefined && !isIdentifierParam(key, meta);
    });

  return (
    <div data-testid="element-form-fields" className={cn('flex min-h-0 flex-col gap-2', className)}>
      {hasEditableParams ? (
        <p data-testid="inspector-edit-hint" className="text-muted-foreground text-xs">
          {runUnderWay ?? editHint(entry.kind)}
        </p>
      ) : null}
      {hasEditableParams && runUnderWay === null && measurementsNote !== null ? (
        <p data-testid="inspector-measurements-note" className="text-warning text-xs">
          {measurementsNote}
        </p>
      ) : null}
      <PropertiesBody
        entry={entry}
        selected={selectedElement}
        editable={editable}
        fields={fields}
        paramMetas={paramMetas}
        kindInfo={entry === null ? null : kindInfoOf(entry.kind, schema.data)}
        busReading={busReading}
        branchReading={branchReading}
        baseMva={topology?.base_mva ?? null}
        busKv={busRatedVoltage(topology, String(entry?.params?.bus1 ?? ''))}
      />
    </div>
  );
}

// PropertiesBody + the helpers above are intentionally
// kept private. Tests exercise behaviour through the public component.
