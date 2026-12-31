/**
 * ShuntsGrid (v3 Unit 13).
 *
 * Bottom-drawer "Shunts" tab. rowId is ``shunt-${idx}`` matching the
 * React Flow node id shape ``buildGraph`` emits for non-bus device
 * nodes. The plan calls for ``Shunt-${idx}`` "mirror existing
 * convention" — the actual SLD shape is lowercase per the legacy
 * v2 results table's ``onRowClick`` mapping (file retired in v3
 * Unit 15). We use lowercase so canvas highlight + inspector stay
 * in sync.
 *
 * Columns: idx, bus, B (susceptance), G (conductance). Mirrors the
 * retired v2 SHUNT_COLUMNS shape (idx, name, bus, g, b, Vn) trimmed
 * to the v3 spec's columns + bus. B and G are the case's own values and can be
 * changed in the table, before the case has been run.
 */
import { useMemo } from 'react';
import { DataGrid, type ColumnConfig } from './DataGrid';
import { useGridEditing, type GridEditTarget } from './useGridEditing';
import { useCurrentTopology } from '@/api/queries';
import { useSldStore } from '@/store/sld';
import { useCaseStore } from '@/store/case';
import type { TopologyEntry } from '@/api/types';
import { paramString } from './entryParams';
import { fieldNumber, lacksField, useFieldColumns, type FieldColumn } from './fieldColumns';
import { finiteOrNull } from '@/lib/finite';

interface ShuntRow {
  rowId: string;
  entry: TopologyEntry;
  idx: string;
  name: string;
  /** The ANDES model (`Shunt`, `ShuntTD`, `ShuntSw`). */
  kind: string;
  bus: string | null;
  b: number | null;
  g: number | null;
}

/**
 * A shunt's `b` or `g` in MVAr or MW: what the case gives, or for a switched one, which the
 * case keeps as a device of its own, its admittance on its rating.
 */
function atOnePu(entry: TopologyEntry, field: string, param: string): number | null {
  const given = fieldNumber(entry, field);
  if (given !== null || lacksField(entry, field)) return given;
  const [own, rating] = [entry.params?.[param], entry.params?.Sn];
  if (own === undefined || own === '' || rating === undefined) return null;
  return finiteOrNull(Number(own) * Number(rating));
}

const columnsFor = (field: FieldColumn): ColumnConfig<ShuntRow>[] => [
  { key: 'idx', label: 'idx', minWidth: 72, accessor: (r) => r.idx },
  { key: 'name', label: 'name', minWidth: 96, accessor: (r) => r.name },
  { key: 'bus', label: 'bus', minWidth: 56, accessor: (r) => r.bus },
  field('b_mvar', { accessor: (r) => r.b }),
  field('g_mw', { accessor: (r) => r.g }),
];

const EDIT_TARGET: GridEditTarget<ShuntRow> = { model: (r) => r.kind, idx: (r) => r.idx };

export interface ShuntsGridProps {
  className?: string;
}

export function ShuntsGrid({ className }: ShuntsGridProps) {
  const topology = useCurrentTopology();
  const setSelectedNodeId = useSldStore((s) => s.setSelectedNodeId);
  const selectedNodeId = useSldStore((s) => s.selectedNodeId);
  const setSelectedElement = useCaseStore((s) => s.setSelectedElement);
  const editing = useGridEditing(EDIT_TARGET);
  const field = useFieldColumns('Shunt');
  const columns = useMemo(() => columnsFor(field), [field]);

  const rows = useMemo<ShuntRow[]>(() => {
    if (!topology) return [];
    const shunts = topology.shunts ?? [];
    return shunts.map((sh) => {
      const idx = String(sh.idx);
      return {
        rowId: `shunt-${idx}`,
        entry: sh,
        idx,
        name: sh.name,
        kind: sh.kind,
        bus: paramString(sh, 'bus'),
        b: atOnePu(sh, 'b_mvar', 'b'),
        g: atOnePu(sh, 'g_mw', 'g'),
      };
    });
  }, [topology]);

  const onRowClick = (id: string) => {
    setSelectedNodeId(id);
    const idx = id.replace(/^shunt-/, '');
    setSelectedElement({ kind: 'shunt', idx });
  };

  return (
    <DataGrid
      columns={columns}
      rows={rows}
      rowIdAccessor={(r) => r.rowId}
      onRowClick={onRowClick}
      selectedRowId={selectedNodeId}
      emptyState={topology ? 'No shunts in this case.' : 'Load a case to see shunts.'}
      testId="shunts-grid"
      ariaLabel="Shunts"
      exportPanel="shunts"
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
