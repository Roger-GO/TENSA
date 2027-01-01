/**
 * LoadsGrid (v3 Unit 13).
 *
 * Bottom-drawer "Loads" tab. rowId is ``Load-${idx}`` matching the
 * React Flow node id shape ``buildGraph`` emits — non-bus device
 * nodes use the ``${kind}-${idx}`` convention but the kind here is
 * always the generic "load" SLD node type. The plan calls for
 * ``Load-${idx}`` to "mirror existing convention" — but the actual
 * SLD node id is ``load-${idx}`` (lowercase, mirrored from the
 * ``rawKind`` in ``SldCanvas.onNodeClick``). We use ``load-${idx}``
 * so canvas highlight + inspector both stay in sync.
 *
 * Columns mirror the retired v2 LOAD_COLUMNS shape (file retired in
 * v3 Unit 15) plus a status column.
 *
 * How a load varies with the voltage is a record of its own in the case (a
 * ``ZIP``), which has no powers: it is no row but the ``voltage dependence`` of
 * the load it names (``lib/loadDependence.ts``), and a click on that load leads
 * to it in the Inspector. One that names no listed load keeps its row.
 *
 * P / Q are what the load draws (MW / MVAr) from the last converged power
 * flow, the same figures the diagram and the inspector print, and read
 * ``—`` until power flow has run. What the case gives stands before them, in
 * the same units and under the words the forms have for it, and can be changed
 * in the table; the headings of the others say "solved".
 */
import { useMemo } from 'react';
import { DataGrid, type ColumnConfig } from './DataGrid';
import { useGridEditing, type GridEditTarget } from './useGridEditing';
import type { TopologyEntry } from '@/api/types';
import { useCurrentTopology } from '@/api/queries';
import { dependenceOf, loadOfRecord, recordsByLoad } from '@/lib/loadDependence';
import { groupOf } from '@/lib/modelGroups';
import { loadBusIdx } from '@/lib/topology';
import { usePflowStore } from '@/store/pflow';
import { useSldStore } from '@/store/sld';
import { useCaseStore } from '@/store/case';
import { paramString } from './entryParams';
import { lacksField, useFieldColumns, type FieldColumn } from './fieldColumns';
import { finiteOrNull } from '@/lib/finite';

interface LoadRow {
  rowId: string;
  entry: TopologyEntry;
  idx: string;
  name: string;
  /** The model of the load (`PQ`, `ZIP`, a motor that stands for one). */
  kind: string;
  bus: string | null;
  p: number | null;
  q: number | null;
  status: string;
  /** How it varies with the voltage: `null` where the case has no record of it. */
  dependence: { short: string; full: string } | null;
}

const CONSUMPTION_TITLE =
  'What the load draws in the last power flow run. Shows a dash until power flow has run.';

const SET_POINT_NOTE =
  'Type a value to change it; a power flow solves what the load draws, in the columns beside it.';

const columnsFor = (field: FieldColumn): ColumnConfig<LoadRow>[] => [
  { key: 'idx', label: 'idx', minWidth: 72, accessor: (r) => r.idx },
  { key: 'name', label: 'name', minWidth: 96, accessor: (r) => r.name },
  { key: 'bus', label: 'bus', minWidth: 56, accessor: (r) => r.bus },
  field('p_mw', { note: SET_POINT_NOTE }),
  field('q_mvar', { note: SET_POINT_NOTE }),
  {
    key: 'p',
    label: 'P solved (MW)',
    title: CONSUMPTION_TITLE,
    minWidth: 124,
    numeric: true,
    accessor: (r) => r.p,
  },
  {
    key: 'q',
    label: 'Q solved (MVAr)',
    title: CONSUMPTION_TITLE,
    minWidth: 136,
    numeric: true,
    accessor: (r) => r.q,
  },
  { key: 'status', label: 'status', minWidth: 72, accessor: (r) => r.status },
  {
    key: 'dependence',
    label: 'voltage dependence',
    title:
      'How the load varies with the voltage in a time-domain run: constant power, constant current, constant impedance, or a mix. A dash where the case has no record of it. Select the load to see the shares in the Inspector.',
    minWidth: 160,
    accessor: (r) => r.dependence?.short ?? null,
    cellTitle: (r) => r.dependence?.full,
  },
];

const EDIT_TARGET: GridEditTarget<LoadRow> = { model: (r) => r.kind, idx: (r) => r.idx };

/** What the dependence column says of a load, from its records, or of a record on its own row. */
function dependenceIn(
  load: TopologyEntry,
  records: readonly TopologyEntry[] | undefined,
): LoadRow['dependence'] {
  const found = (records ?? (groupOf(load) === 'DynLoad' ? [load] : [])).map(dependenceOf);
  return found.length === 0
    ? null
    : {
        short: found.map((one) => one.short).join(', '),
        full: found.map((one) => one.full).join('\n'),
      };
}

export interface LoadsGridProps {
  className?: string;
}

export function LoadsGrid({ className }: LoadsGridProps) {
  const topology = useCurrentTopology();
  const pflow = usePflowStore((s) => s.lastRun);
  const setSelectedNodeId = useSldStore((s) => s.setSelectedNodeId);
  const selectedNodeId = useSldStore((s) => s.selectedNodeId);
  const setSelectedElement = useCaseStore((s) => s.setSelectedElement);
  const editing = useGridEditing(EDIT_TARGET);
  const field = useFieldColumns('PQ');
  const columns = useMemo(() => columnsFor(field), [field]);

  const rows = useMemo<LoadRow[]>(() => {
    if (!topology) return [];
    const consumption = pflow?.converged ? pflow.load_consumption : undefined;
    const records = recordsByLoad(topology.loads);
    const own = topology.loads.filter((load) => loadOfRecord(load, topology.loads) === null);
    return own.map((load) => {
      const idx = String(load.idx);
      // The power flow has no row for a motor: one under its idx is a load's.
      const row = groupOf(load) === 'Motor' ? undefined : consumption?.[idx];
      return {
        rowId: `load-${idx}`,
        entry: load,
        idx,
        name: load.name,
        kind: load.kind,
        bus: loadBusIdx(load, topology.loads),
        p: finiteOrNull(row?.p),
        q: finiteOrNull(row?.q),
        status: paramString(load, 'u') === '0' ? 'off' : 'online',
        dependence: dependenceIn(load, records.get(load)),
      };
    });
  }, [topology, pflow]);

  // A record goes by the row of its load, as it has none.
  const selectedRowId = useMemo(() => {
    if (selectedNodeId === null || rows.some((row) => row.rowId === selectedNodeId)) {
      return selectedNodeId;
    }
    const loads = topology?.loads ?? [];
    const record = loads.find((load) => `load-${String(load.idx)}` === selectedNodeId);
    const load = record === undefined ? null : loadOfRecord(record, loads);
    return load === null ? null : `load-${String(load.idx)}`;
  }, [rows, selectedNodeId, topology]);

  const onRowClick = (id: string) => {
    setSelectedNodeId(id);
    const idx = id.replace(/^load-/, '');
    setSelectedElement({ kind: 'load', idx });
  };

  return (
    <DataGrid
      columns={columns}
      rows={rows}
      rowIdAccessor={(r) => r.rowId}
      onRowClick={onRowClick}
      selectedRowId={selectedRowId}
      emptyState={topology ? 'No loads in this case.' : 'Load a case to see loads.'}
      testId="loads-grid"
      ariaLabel="Loads"
      exportPanel="loads"
      filterable
      copyable
      editing={editing}
      notGiven={(row, column) =>
        column.edit !== undefined && lacksField(row.entry, column.edit.param)
      }
      className={className}
    />
  );
}
