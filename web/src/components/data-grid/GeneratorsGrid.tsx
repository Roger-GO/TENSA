/**
 * GeneratorsGrid (v3 Unit 13).
 *
 * Bottom-drawer "Generators" tab. rowId is ``${kind}-${idx}`` matching
 * the React Flow node id shape ``buildGraph`` emits for non-bus device
 * nodes (e.g. ``GENROU-0``, ``PV-1``, ``Slack-2``). This means
 * ``setSelectedNodeId`` lights up the matching canvas glyph + drives
 * the pan effect; the inspector form data populates from
 * ``case.selectedElement`` per the F-DESIGN-7 dual-write pattern.
 *
 * Columns mirror the retired v2 GEN_COLUMNS shape (file retired in
 * v3 Unit 15) plus a kind column (e.g. ``GENROU`` vs. ``PV``) and a
 * status column. Per v0.1 the status is not exposed at per-element
 * granularity; falls back to "online" when the param is absent.
 *
 * P / Q are the solved output (MW / MVAr) from the last converged power
 * flow, the same figures the diagram and the inspector print, and read
 * ``—`` until power flow has run. The case's own ``p0`` / ``q0`` are not
 * shown: they are per-unit setpoints, a dynamic machine has none, and a
 * PV generator has no ``q0``. The reactive limits (``qmin`` / ``qmax``, in
 * MVAr) sit beside Q with the verdict in words, since the power flow does not
 * hold a generator to them: an output can lie past one.
 *
 * The set-points of the static generators, the active power `p0` and the
 * voltage `v0` in per unit, stand beside those results and can be changed in
 * the table, before the case has been run. A dynamic machine has neither (its
 * parameters are in the Machines table), so its cells read `—` and stay as they
 * are. The limits, the costs and the ramp rate that a study of the cheapest
 * generation reads follow at the end of the row (`OPERATION`).
 */
import { useMemo } from 'react';
import { DataGrid, type ColumnConfig } from './DataGrid';
import { formatParamValue } from './gridCells';
import { useGridEditing, type GridEditTarget } from './useGridEditing';
import type { TopologyEntry } from '@/api/types';
import { useCurrentTopology, useNotGiven } from '@/api/queries';
import { usePflowStore } from '@/store/pflow';
import { useSldStore } from '@/store/sld';
import { useCaseStore } from '@/store/case';
import { generatorRowKey } from '@/lib/topology';
import { assessQLimit, qLimitText } from '@/components/sld/qLimit';
import { isMachine } from '@/lib/modelGroups';
import { paramNumber, paramString } from './entryParams';
import { finiteOrNull } from '@/lib/finite';

interface GeneratorRow {
  rowId: string;
  entry: TopologyEntry;
  /** Where the reactive limits of the row come from: the static generator of a machine. */
  limitsOf: TopologyEntry;
  idx: string;
  name: string;
  bus: string | null;
  kind: string;
  p0: number | null;
  v0: number | null;
  /** The active power limits, the costs and the ramp rate, by parameter. */
  limits: Readonly<Record<string, number | null>>;
  p: number | null;
  q: number | null;
  q_min: number | null;
  q_max: number | null;
  q_check: string | null;
  status: string;
}

const OUTPUT_TITLE = 'Output from the last power flow run. Shows a dash until power flow has run.';

const NO_Q_LIMIT_TITLE = 'The case sets no limit here.';

const Q_LIMIT_TITLE =
  'The reactive power limit the case sets. Power flow does not enforce it unless Enforce generator Q limits is ticked in the PF options, so Q can lie past it. A dash for a generator that is switched off, and until power flow has run.';

const SET_POINT_TITLE =
  'Set-point the case gives, in per unit on the system base (a static generator only). Type a value to change it; power flow solves the output beside it.';

/**
 * What a study that chooses the generation reads of a unit. A power flow uses none of it,
 * so it stands at the end of the row, and a column of it can be pasted from a spreadsheet.
 */
const OPERATION: ReadonlyArray<{ param: string; label: string; title: string }> = [
  {
    param: 'pmin',
    label: 'Pmin (pu)',
    title: 'Least active power, in per unit of the system base.',
  },
  {
    param: 'pmax',
    label: 'Pmax (pu)',
    title: 'Most active power, in per unit of the system base.',
  },
  { param: 'cost_c1', label: 'Energy cost ($/MWh)', title: 'What one more MWh costs.' },
  {
    param: 'cost_c2',
    label: 'Quadratic cost ($/MW²h)',
    title: 'How fast the price of a MWh rises with the output.',
  },
  { param: 'cost_c0', label: 'Running cost ($/h)', title: 'The cost of each hour the unit runs.' },
  { param: 'cost_startup', label: 'Start-up cost ($)', title: 'The cost of each start.' },
  { param: 'ramp_up', label: 'Ramp-up rate (MW/min)', title: 'How fast the output can rise.' },
];

const OPERATION_TITLE =
  'Read by an optimal power flow, a unit commitment and the planning studies. A static generator only.';

const COLUMNS: ColumnConfig<GeneratorRow>[] = [
  { key: 'idx', label: 'idx', minWidth: 72, accessor: (r) => r.idx },
  { key: 'name', label: 'name', minWidth: 96, accessor: (r) => r.name },
  { key: 'bus', label: 'bus', minWidth: 56, accessor: (r) => r.bus },
  { key: 'kind', label: 'kind', minWidth: 72, accessor: (r) => r.kind },
  {
    key: 'p0',
    label: 'p0 set-point (pu)',
    title: `Active power set-point. ${SET_POINT_TITLE}`,
    minWidth: 148,
    numeric: true,
    format: formatParamValue,
    accessor: (r) => r.p0,
    edit: { param: 'p0' },
  },
  {
    key: 'v0',
    label: 'v0 set-point (pu)',
    title: `Voltage set-point. ${SET_POINT_TITLE}`,
    minWidth: 148,
    numeric: true,
    format: formatParamValue,
    accessor: (r) => r.v0,
    edit: { param: 'v0' },
  },
  {
    key: 'p',
    label: 'P solved (MW)',
    title: OUTPUT_TITLE,
    minWidth: 124,
    numeric: true,
    accessor: (r) => r.p,
  },
  {
    key: 'q',
    label: 'Q solved (MVAr)',
    title: OUTPUT_TITLE,
    minWidth: 136,
    numeric: true,
    accessor: (r) => r.q,
  },
  {
    key: 'q_min',
    label: 'Qmin (MVAr)',
    title: Q_LIMIT_TITLE,
    notGivenTitle: NO_Q_LIMIT_TITLE,
    minWidth: 108,
    numeric: true,
    accessor: (r) => r.q_min,
  },
  {
    key: 'q_max',
    label: 'Qmax (MVAr)',
    title: Q_LIMIT_TITLE,
    notGivenTitle: NO_Q_LIMIT_TITLE,
    minWidth: 108,
    numeric: true,
    accessor: (r) => r.q_max,
  },
  {
    key: 'q_check',
    label: 'Q check',
    title:
      'Where Q stands against Qmin and Qmax: within them, on one, or past one. Filled in once a power flow has run.',
    minWidth: 104,
    accessor: (r) => r.q_check,
  },
  { key: 'status', label: 'status', minWidth: 72, accessor: (r) => r.status },
  ...OPERATION.map(({ param, label, title }): ColumnConfig<GeneratorRow> => ({
    key: param,
    label,
    title: `${title} ${OPERATION_TITLE}`,
    minWidth: label.length * 8 + 28,
    numeric: true,
    format: formatParamValue,
    accessor: (r) => r.limits[param] ?? null,
    edit: { param },
  })),
];

const EDIT_TARGET: GridEditTarget<GeneratorRow> = {
  model: (r) => r.kind,
  idx: (r) => r.idx,
};

export interface GeneratorsGridProps {
  className?: string;
}

export function GeneratorsGrid({ className }: GeneratorsGridProps) {
  const topology = useCurrentTopology();
  const pflow = usePflowStore((s) => s.lastRun);
  const setSelectedNodeId = useSldStore((s) => s.setSelectedNodeId);
  const setSelectedElement = useCaseStore((s) => s.setSelectedElement);
  // Row highlight: rows are kind-namespaced (`pv-1`, `genrou-1`) but
  // selectedNodeId is the kind-agnostic canvas id `generator-1`. We
  // accept that selecting a generator highlights ALL rows sharing the
  // idx (PV + GENROU together) — the user picked "generator at bus 1"
  // and both records belong to it. DataGrid takes a single selectedRowId
  // string, so we pass the idx-only suffix and adjust the row matcher.
  const selectedNodeId = useSldStore((s) => s.selectedNodeId);
  const editing = useGridEditing(EDIT_TARGET);
  const notGiven = useNotGiven();
  const selectedIdx = selectedNodeId?.startsWith('generator-')
    ? selectedNodeId.replace(/^generator-/, '')
    : null;

  const rows = useMemo<GeneratorRow[]>(() => {
    if (!topology) return [];
    const outputs = pflow?.converged ? pflow.generator_outputs : undefined;
    const statics = new Map(
      topology.generators.filter((gen) => !isMachine(gen)).map((gen) => [String(gen.idx), gen]),
    );
    return topology.generators.map((gen) => {
      const idx = String(gen.idx);
      const kind = gen.kind;
      // The PF result has a row per static generator (PV, Slack) only. A
      // synchronous machine reads the row of the static
      // generator it names, so both of the pair show the same output.
      const output = outputs?.[generatorRowKey(gen)];
      const limitsOf = statics.get(generatorRowKey(gen)) ?? gen;
      const p = finiteOrNull(output?.p);
      const q = finiteOrNull(output?.q);
      const qMin = finiteOrNull(output?.q_min ?? undefined);
      const qMax = finiteOrNull(output?.q_max ?? undefined);
      // Generators in ANDES split across multiple kinds (PV, Slack,
      // GENROU, GENCLS, …) that all use the model-local idx (1, 2, 3,
      // …). A bus may carry BOTH a PV record AND a GENROU dynamic
      // record at the same idx, producing duplicate row keys when we
      // namespace only by idx. Use `${kind}-${idx}` so each substrate
      // entry maps to a unique grid row. The canvas's React Flow node
      // id is `generator-${idx}` (one node per bus regardless of which
      // kind contributed it) — selection-sync from grid → canvas
      // therefore highlights the canvas node by matching idx alone via
      // the trailing fragment.
      return {
        rowId: `${kind.toLowerCase()}-${idx}`,
        entry: gen,
        limitsOf,
        idx,
        name: gen.name,
        bus: paramString(gen, 'bus'),
        kind,
        p0: paramNumber(gen, 'p0'),
        v0: paramNumber(gen, 'v0'),
        limits: Object.fromEntries(OPERATION.map(({ param }) => [param, paramNumber(gen, param)])),
        p,
        q,
        q_min: qMin,
        q_max: qMax,
        q_check: qLimitText(
          assessQLimit(
            q,
            notGiven(limitsOf, 'qmin') ? null : qMin,
            notGiven(limitsOf, 'qmax') ? null : qMax,
          ),
        ),
        // Status (online/off) isn't surfaced per-element by the v0.1
        // substrate; render "online" as the practical default — every
        // element loaded from a case file is online unless an explicit
        // ``u`` param flips it. Mirrors how the SLD treats unflagged
        // devices.
        status: paramString(gen, 'u') === '0' ? 'off' : 'online',
      };
    });
  }, [topology, pflow, notGiven]);

  const onRowClick = (id: string) => {
    // id is ``${kind.toLowerCase()}-${idx}`` (e.g. "pv-1", "genrou-1").
    // Pan the canvas via the SLD's per-bus generator node which uses
    // the bare ``generator-${idx}`` id, not the kind-namespaced id.
    const idx = id.replace(/^[^-]+-/, '');
    setSelectedNodeId(`generator-${idx}`);
    // The row's own model, so a machine and a static generator that share an idx
    // are not mistaken for each other in the Inspector.
    setSelectedElement({
      kind: 'generator',
      idx,
      modelClass: rows.find((r) => r.rowId === id)?.kind,
    });
  };

  return (
    <DataGrid
      columns={COLUMNS}
      rows={rows}
      rowIdAccessor={(r) => r.rowId}
      onRowClick={onRowClick}
      // Highlight any row whose idx matches the selected generator. We
      // use a callback predicate via a derived selectedRowId per row by
      // mapping idx back to a wildcard rowId — but DataGrid only takes
      // a single string. Instead, just compare idx via a selected-row
      // lambda by feeding the matching rowId for the FIRST kind that
      // shares idx (PV usually appears before GENROU in topology). A
      // future refactor would extend DataGrid with a multi-select
      // predicate; for v3 the single-row highlight is acceptable.
      selectedRowId={(() => {
        if (selectedIdx === null) return null;
        return rows.find((r) => r.idx === selectedIdx)?.rowId ?? null;
      })()}
      emptyState={topology ? 'No generators in this case.' : 'Load a case to see generators.'}
      testId="generators-grid"
      ariaLabel="Generators"
      exportPanel="generators"
      filterable
      copyable
      editing={editing}
      notGiven={(row, column) => {
        // Before a power flow has run the two read a dash, as the outputs beside them do.
        if (column.key === 'q_min') return row.q_min !== null && notGiven(row.limitsOf, 'qmin');
        if (column.key === 'q_max') return row.q_max !== null && notGiven(row.limitsOf, 'qmax');
        return notGiven(row.entry, column.edit?.param ?? column.key);
      }}
      className={className}
    />
  );
}
