/**
 * The table of the lines and the table of the transformers: a branch of either
 * kind, a row each.
 *
 * What the case says of a branch stands first and can be changed in the table,
 * before the case has been run: for both the impedance per unit, the charging, whether
 * it is in service and the rating, and for a transformer its rated power, the rated
 * voltages of its two sides, its turns ratio and its phase shift. Then come the results.
 * The server reports the power at both ends of each branch, so P_to and Q_to are read,
 * and the loss is the sum of the two P (the active power the branch dissipates). The
 * rating (`rate_a`, MVA) and the loading against it (the larger end's apparent power, in
 * percent) follow, with the verdict in words beside them: a branch the case gives no
 * rating has none of the three, and reads `—`. The rating is the case's own `rate_a`, so
 * it shows before a power flow and right after an edit too; the loading needs a solved
 * case, and a branch given a rating here is judged against it by the next power flow.
 *
 * A row goes by the id of the edge on the diagram (`line-<idx>`, `transformer-<idx>`),
 * and a click on it selects the branch and has the diagram pick it.
 */
import { useMemo } from 'react';
import { DataGrid, type ColumnConfig } from './DataGrid';
import { formatParamValue } from './gridCells';
import { useGridEditing, type GridEditTarget } from './useGridEditing';
import { useCurrentTopology } from '@/api/queries';
import { usePflowStore } from '@/store/pflow';
import { __requestRouteEdit, useSldStore } from '@/store/sld';
import { useCaseStore } from '@/store/case';
import { loadingCheckText } from '@/components/sld/loading';
import type { TopologyEntry } from '@/api/types';
import { paramNumber, paramString } from './entryParams';
import { lacksField, useFieldColumns, type FieldColumn } from './fieldColumns';
import { finiteOrNull, isFiniteNumber } from '@/lib/finite';

interface BranchRow {
  rowId: string;
  entry: TopologyEntry;
  idx: string;
  name: string;
  from_bus: string | null;
  to_bus: string | null;
  u: number | null;
  p_from: number | null;
  q_from: number | null;
  p_to: number | null;
  q_to: number | null;
  loss: number | null;
  rate_a: number | null;
  loading: number | null;
  loading_check: string | null;
}

/** The rating the case sets for a branch (`rate_a`, MVA); `null` for a rating of 0, which means none. */
function ratingParam(entry: TopologyEntry): number | null {
  const v = entry.params?.rate_a;
  return isFiniteNumber(v) && v > 0 ? v : null;
}

type BranchKind = 'line' | 'transformer';

/** What the table of each kind is called, and the kind its fields are asked for by. */
const TABLES = {
  line: { fields: 'Line', bucket: 'lines', label: 'Lines' },
  transformer: { fields: 'Transformer', bucket: 'transformers', label: 'Transformers' },
} as const;

const columnsFor = (kind: BranchKind, field: FieldColumn): ColumnConfig<BranchRow>[] => [
  { key: 'idx', label: 'idx', minWidth: 72, accessor: (r) => r.idx },
  { key: 'name', label: 'name', minWidth: 96, accessor: (r) => r.name },
  { key: 'from_bus', label: 'from', minWidth: 60, accessor: (r) => r.from_bus },
  { key: 'to_bus', label: 'to', minWidth: 60, accessor: (r) => r.to_bus },
  ...(kind === 'transformer'
    ? [field('rate_mva'), field('vn_from_kv'), field('vn_to_kv'), field('tap'), field('shift_deg')]
    : []),
  field('r_pu'),
  field('x_pu'),
  field('b_pu'),
  {
    key: 'u',
    label: 'in service',
    title: 'In service: 1. Out of service: 0, and it carries nothing in the next power flow.',
    minWidth: 92,
    numeric: true,
    format: formatParamValue,
    accessor: (r) => r.u,
    edit: { param: 'u' },
  },
  { key: 'p_from', label: 'P_from (MW)', minWidth: 108, numeric: true, accessor: (r) => r.p_from },
  {
    key: 'q_from',
    label: 'Q_from (MVAr)',
    minWidth: 116,
    numeric: true,
    accessor: (r) => r.q_from,
  },
  { key: 'p_to', label: 'P_to (MW)', minWidth: 100, numeric: true, accessor: (r) => r.p_to },
  { key: 'q_to', label: 'Q_to (MVAr)', minWidth: 108, numeric: true, accessor: (r) => r.q_to },
  {
    key: 'loss',
    label: 'loss (MW)',
    title: 'Active power it dissipates: P_from + P_to',
    minWidth: 96,
    numeric: true,
    accessor: (r) => r.loss,
  },
  field('rate_a_mva', { note: 'Type 0 to remove one.', accessor: (r) => r.rate_a }),
  {
    key: 'loading',
    label: 'loading (%)',
    title: 'The larger of the apparent powers at the two ends, in percent of the rating',
    minWidth: 100,
    numeric: true,
    accessor: (r) => r.loading,
  },
  {
    key: 'loading_check',
    label: 'Loading check',
    title: 'Over the rating, or near it (from 80%). Filled in once a power flow has run.',
    minWidth: 116,
    accessor: (r) => r.loading_check,
  },
];

/** The branches of one kind, as a table. */
export function BranchGrid({ kind, className }: { kind: BranchKind; className?: string }) {
  const { fields, bucket, label } = TABLES[kind];
  const topology = useCurrentTopology();
  const pflow = usePflowStore((s) => s.lastRun);
  const setSelectedNodeId = useSldStore((s) => s.setSelectedNodeId);
  const selectedNodeId = useSldStore((s) => s.selectedNodeId);
  const setSelectedElement = useCaseStore((s) => s.setSelectedElement);
  const target = useMemo<GridEditTarget<BranchRow>>(
    () => ({ model: () => fields, idx: (r) => r.idx }),
    [fields],
  );
  const editing = useGridEditing(target);
  const field = useFieldColumns(fields);
  const columns = useMemo(() => columnsFor(kind, field), [kind, field]);

  const rows = useMemo<BranchRow[]>(() => {
    if (!topology) return [];
    return topology[bucket].map((branch) => {
      const idx = String(branch.idx);
      const flow = pflow?.converged ? pflow.line_flows?.[idx] : undefined;
      const loading = finiteOrNull(flow?.loading_pct);
      return {
        rowId: `${kind}-${idx}`,
        entry: branch,
        idx,
        name: branch.name,
        from_bus: paramString(branch, 'bus1'),
        to_bus: paramString(branch, 'bus2'),
        u: paramNumber(branch, 'u'),
        p_from: finiteOrNull(flow?.p),
        q_from: finiteOrNull(flow?.q),
        p_to: finiteOrNull(flow?.p_to),
        q_to: finiteOrNull(flow?.q_to),
        loss: finiteOrNull(flow?.loss),
        // The case's own first: it can have been changed since the run the loading is of.
        rate_a: isFiniteNumber(branch.params?.rate_a)
          ? ratingParam(branch)
          : finiteOrNull(flow?.rate_a),
        loading,
        loading_check: loadingCheckText(loading),
      };
    });
  }, [topology, pflow, kind, bucket]);

  const onRowClick = (id: string) => {
    setSelectedNodeId(id);
    const idx = id.slice(kind.length + 1);
    setSelectedElement({ kind, idx });
    // The diagram picks the branch as a click on it does: it comes into view
    // with the handles its route is moved by.
    __requestRouteEdit(idx);
  };

  return (
    <DataGrid
      columns={columns}
      rows={rows}
      rowIdAccessor={(r) => r.rowId}
      onRowClick={onRowClick}
      selectedRowId={selectedNodeId}
      emptyState={topology ? `No ${bucket} in this case.` : `Load a case to see ${bucket}.`}
      testId={`${bucket}-grid`}
      ariaLabel={label}
      exportPanel={bucket}
      filterable
      copyable
      editing={editing}
      notGiven={(row, column) =>
        column.key !== 'u' && column.edit !== undefined && lacksField(row.entry, column.edit.param)
      }
      className={className}
    />
  );
}
