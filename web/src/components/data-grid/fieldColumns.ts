/**
 * The columns of the tables below the diagram that hold what the case says of an
 * element of the network: read by the case's own names (`fields` of a topology
 * entry), called as the forms call them, and changed by the same names.
 */
import { useCallback } from 'react';
import { useTopologySchema } from '@/api/queries';
import type { TopologyEntry } from '@/api/types';
import { fieldsOf } from '@/components/elements/formFields';
import { finiteOrNull } from '@/lib/finite';
import type { ColumnConfig } from './DataGrid';
import { formatParamValue } from './gridCells';

/** What the case gives of an element of the network, by the case's own name; `null` for nothing. */
export function fieldNumber(entry: TopologyEntry, name: string): number | null {
  return finiteOrNull(entry.fields?.[name]);
}

/** Whether the case does not say `name` of an element whose fields it gives. */
export function lacksField(entry: TopologyEntry, name: string): boolean {
  return entry.fields !== undefined && Object.keys(entry.fields).length > 0
    ? entry.fields[name] === undefined
    : false;
}

/** Makes the column of a field, called as its form calls it: `Active power (MW)`. */
export type FieldColumn = <Row extends { entry: TopologyEntry }>(
  name: string,
  /** What the column has otherwise, and a `note` that is said after what the field is. */
  extra?: Partial<ColumnConfig<Row>> & { note?: string },
) => ColumnConfig<Row>;

/** `FieldColumn` for the elements of `kind`. */
export function useFieldColumns(kind: string): FieldColumn {
  const schema = useTopologySchema();
  const metas = fieldsOf(schema.data, kind, kind);
  return useCallback(
    (name, { note, ...extra } = {}) => {
      const meta = metas.find((m) => m.name === name);
      const unit = meta?.unit ? ` (${meta.unit})` : '';
      const label = extra.label ?? `${meta?.label ?? name}${unit}`;
      return {
        key: name,
        label,
        title: [meta?.info, note].filter(Boolean).join(' ') || undefined,
        minWidth: Math.max(80, label.length * 8 + 28),
        numeric: true,
        format: formatParamValue,
        accessor: (row) => fieldNumber(row.entry, name),
        edit: { param: name },
        ...extra,
      };
    },
    [metas],
  );
}
