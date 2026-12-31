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
import { assessVoltage, busVoltageLimits, voltageStatusText } from '@/components/sld/voltage';
import { formatLoading, loadingCheckText } from '@/components/sld/loading';
import { ModifiedFromOriginalDot } from './ModifiedFromOriginalDot';

/**
 * ElementFormFields (v3 Unit 8 — extracted from ElementInspector).
 *
 * Renders the per-element-kind property form for the currently selected
 * element. Mounted by both the legacy ``ElementInspector`` (back-compat
 * wrapper) and the new v3 ``PropertiesAccordion`` section so the v3
 * inspector accordion shares behaviour with the v2 tabbed inspector.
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
const POWER_EDIT_HINT =
  'The powers here (p0, q0, the limits) are set in per unit of the system base, whatever the display units; the line under each is what it comes to in MW or MVAr. Click the pencil beside a value to change it.';
/** The models whose set-points are powers on the system base (`systemBaseEquivalent`). */
const SET_IN_SYSTEM_PU: ReadonlySet<string> = new Set(['PQ', 'PV', 'Slack']);
const BUS_EDIT_HINT =
  'vmin and vmax are the limits this bus is judged on. Click the pencil beside one to change it.';
const LINE_EDIT_HINT =
  'rate_a is the rating the loading is judged on, and 0 means none. Click the pencil beside a value to change it.';

/** The line of guidance under the Properties heading for an element of this model. */
function editHint(kind: string): string {
  if (kind === 'Bus') return BUS_EDIT_HINT;
  if (kind === 'Line') return LINE_EDIT_HINT;
  if (SET_IN_SYSTEM_PU.has(kind)) return POWER_EDIT_HINT;
  return EDIT_HINT;
}

interface PropertiesBodyProps {
  entry: TopologyEntry | null;
  selected: SelectedElement;
  /** Whether per-field edit affordances should render. */
  editable: boolean;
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
  const params = { ...(entry.params ?? {}), ...overrides };
  // What a unit costs and how it may move is only there once it is given, so the ones it
  // lacks have a row to give them in.
  const absent = [...paramMetas.values()].filter(
    (meta) => editable && meta.group === 'operation' && !(meta.name in params),
  );
  // The ones that are seldom set stay behind a button, but for one that is not
  // what ANDES would take by itself, or that was changed here.
  const isTuckedAway = (key: string, value: ParamValue): boolean => {
    const meta = paramMetas.get(key);
    if (meta?.more !== true || edited.has(key)) return false;
    const fallback = meta.default ?? null;
    return fallback === null ? value === '' : String(value) === String(fallback);
  };
  const allEntries: Array<[string, ParamValue]> = [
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
      <dt className="text-muted-foreground font-mono text-xs">idx</dt>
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
              ? 'no rating (rate_a is 0)'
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
          const meta = paramMetas.get(key);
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
          const leftOut = !(key in overrides) && value !== '' && notGiven(entry, key);
          const canEditThisField = editable && meta !== undefined && !isIdentifierField;
          // A power per unit of the system base, in the unit a user thinks in:
          // at rest too, since the value is typed in pu whatever the display units.
          const equivalent =
            systemBaseEquivalent(entry.kind, key, value, { baseMva }) ??
            branchBaseEquivalent(entry.kind, key, params, { baseMva, busKv });
          return (
            <div key={key} className="contents">
              <dt
                title={meta?.info ?? undefined}
                className="text-muted-foreground flex items-center gap-1 font-mono text-xs"
              >
                {meta?.label ?? key}
                {edited.has(key) ? <ModifiedFromOriginalDot param={key} /> : null}
              </dt>
              <dd className="text-foreground font-mono text-xs">
                {canEditThisField && meta ? (
                  <EditElementButton
                    model={entry.kind}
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
                    {leftOut ? NOT_GIVEN : formatValue(value)}
                    {meta?.unit ? (
                      <span className="text-muted-foreground ml-1 text-[10px]">{meta.unit}</span>
                    ) : null}
                  </span>
                )}
                {leftOut ? (
                  <span
                    data-testid={`inspector-stands-in-${key}`}
                    className="text-muted-foreground block text-[10px]"
                  >
                    {`${formatValue(value)} is taken where one is needed`}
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
              ? 'Hide the parameters left at their default'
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
 * selection exists; the parent (PropertiesAccordion or
 * ElementInspector) surfaces empty-state copy in those cases.
 */
export function ElementFormFields({ className }: ElementFormFieldsProps) {
  const measurementsNote = useMeasurementsNote();
  const selectedElement = useCaseStore((s) => s.selectedElement);
  const topology = useCurrentTopology();
  const runUnderWay = useRunUnderWay();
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
      {hasEditableParams && runUnderWay === null && measurementsNote !== null ? (
        <p data-testid="inspector-measurements-note" className="text-warning text-xs">
          {measurementsNote}
        </p>
      ) : null}
          {runUnderWay ?? editHint(entry.kind)}
        </p>
      ) : null}
      <PropertiesBody
        entry={entry}
        selected={selectedElement}
        editable={editable}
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
// kept private. Tests exercise behaviour through the public component
// shape; the back-compat ``ElementInspector`` wrapper composes
// ``ElementFormFields`` directly without reaching into helpers.
