/**
 * Tables of the dynamic models: the machines, the exciters and
 * the governors, one table to a model, and of every other model no table of the
 * drawer lists (a stabilizer, a converter, a motor, a DC node).
 *
 * The static tables hold what power flow needs; these hold what the time-domain
 * run needs, and the parameters of the model are its columns, read from the
 * topology schema the add and edit forms use, in the order they list it, with its
 * unit in the heading and what ANDES says of it as a tooltip. The ones that are
 * seldom set (`more` in the schema) are columns once More parameters is pressed. A case with more than one model of a kind (IEEEX1 and
 * ESDC2A exciters, say) has a chip per model above the table, since the models
 * have different parameters and cannot share columns.
 *
 * The values are the case's own and can be changed in the table, like those of the
 * static tables, by the same route and with the same locks (see
 * ``useGridEditing``). A machine can be changed before a run only. An exciter or a
 * governor can also be changed after one with Edit mode on, which writes it to a copy
 * of the case file: the switch is in the bar.
 *
 * ANDES holds a GENROU's inertia as ``M`` (= 2H), and engineers think in ``H``, so
 * a GENROU has both columns: ``H`` is ``M`` over two, and typing one sets ``M``. A
 * block that covers both is written as one of them (``settleInertia``).
 *
 * Row click selects the device in the diagram and the Inspector as a click on it
 * there does: a machine as the generator at its idx (the Generators table does the
 * same), a controller by its model class and idx.
 */
import { useMemo, useState } from 'react';
import { DataGrid, type ColumnConfig } from './DataGrid';
import { formatParamValue } from './gridCells';
import { useGridEditing, type GridEditTarget } from './useGridEditing';
import { useCurrentTopology, useTopologySchema } from '@/api/queries';
import type { ParamValue, TopologyEntry, TopologyParamMeta, TopologySummary } from '@/api/types';
import { cn } from '@/lib/cn';
import { finiteOrNull, isFiniteNumber } from '@/lib/finite';
import { subKindForControllerClass } from '@/lib/controllers';
import { groupOf, isMachine } from '@/lib/modelGroups';
import { isUndrawnGroup } from '@/lib/topology';
import { useEngineLacks } from '@/lib/useEngineLacks';
import { useCaseStore } from '@/store/case';
import { useSldStore } from '@/store/sld';

export type ModelFamily = 'machines' | 'exciters' | 'governors' | 'others';

interface ModelRow {
  rowId: string;
  idx: string;
  name: string;
  /** The model (`GENROU`, `IEEEX1`). */
  kind: string;
  /** The group of the model. */
  group: string | null;
  /** Whether the diagram has no symbol for it (`others` of the topology). */
  undrawn: boolean;
  /** A motor the case lists with its loads, which the diagram draws as one. */
  load: boolean;
  params: Readonly<Record<string, ParamValue>>;
}

interface FamilySpec {
  /** Names the table for assistive tech and its test ids. */
  label: string;
  testId: string;
  noun: string;
  /** What to say when the case has none. */
  emptyHint: string;
  controllers: boolean;
  /** The topology entries of the family. */
  entries: (topology: TopologySummary) => TopologyEntry[];
}

const FAMILIES: Record<ModelFamily, FamilySpec> = {
  machines: {
    label: 'Machines',
    testId: 'machines-grid',
    noun: 'machines',
    emptyHint: 'Open the case with its .dyr file, or an .xlsx that has them.',
    controllers: false,
    entries: (t) => t.generators.filter(isMachine),
  },
  exciters: {
    label: 'Exciters',
    testId: 'exciters-grid',
    noun: 'exciters',
    emptyHint: 'Open the case with its .dyr file, or an .xlsx that has them.',
    controllers: true,
    entries: (t) =>
      (t.controllers ?? []).filter((c) => subKindForControllerClass(c.kind, c.group) === 'exciter'),
  },
  governors: {
    label: 'Governors',
    testId: 'governors-grid',
    noun: 'governors',
    emptyHint: 'Open the case with its .dyr file, or an .xlsx that has them.',
    controllers: true,
    entries: (t) =>
      (t.controllers ?? []).filter(
        (c) => subKindForControllerClass(c.kind, c.group) === 'governor',
      ),
  },
  others: {
    label: 'Other models',
    testId: 'other-models-grid',
    noun: 'other models',
    emptyHint: 'Stabilizers, converters, motors, measurements and DC devices are listed here.',
    controllers: true,
    entries: (t) => [
      ...(t.controllers ?? []).filter((c) => {
        const subKind = subKindForControllerClass(c.kind, c.group);
        return subKind !== 'exciter' && subKind !== 'governor';
      }),
      ...t.loads.filter((l) => groupOf(l) === 'Motor'),
      ...(t.others ?? []),
    ],
  },
};

/** Two numbers that say the same inertia, allowing for the rounding a spreadsheet adds. */
function sameInertia(a: number, b: number): boolean {
  return a === b || Math.abs(a - b) <= 1e-9 * Math.max(Math.abs(a), Math.abs(b));
}

/**
 * A GENROU's table has H and M, and a block that covers both (a copy of the table
 * pasted back, a row of it) names the inertia twice, which the server refuses in one
 * edit. One of them goes, and it is the one that says nothing new:
 *
 * - they agree (M = 2H): M goes on its own;
 * - one still matches the machine's held value and the other does not: the one that
 *   changed is the edit, so H tweaked in a spreadsheet beside an old M is H;
 * - both changed and disagree: there is no telling which was meant, so nothing is
 *   written and the reason says so.
 */
function settleInertia(
  row: ModelRow,
  params: Record<string, ParamValue>,
): Record<string, ParamValue> {
  const { H: h, M: m, ...rest } = params;
  if (row.kind !== 'GENROU' || typeof h !== 'number' || typeof m !== 'number') return params;
  if (sameInertia(2 * h, m)) return { ...rest, M: m };
  const held = row.params.M;
  if (typeof held === 'number') {
    if (sameInertia(m, held)) return { ...rest, H: h };
    if (sameInertia(2 * h, held)) return { ...rest, M: m };
  }
  throw new Error(
    `H and M disagree (M is 2H): H of ${h} makes M ${2 * h}, and M is ${m}. Change one of them.`,
  );
}

const MACHINE_TARGET: GridEditTarget<ModelRow> = {
  model: (r) => r.kind,
  idx: (r) => r.idx,
  settle: settleInertia,
};
const CONTROLLER_TARGET: GridEditTarget<ModelRow> = { ...MACHINE_TARGET, controllers: true };

/**
 * A parameter the schema lists that the model has no attribute of: its value comes
 * from others. ANDES holds a GENROU's inertia as ``M`` (= 2H); the schema lists the
 * ``H`` that the add form takes and that an edit converts the same way.
 */
const DERIVED: Record<
  string,
  Record<string, (params: Readonly<Record<string, ParamValue>>) => number | null>
> = {
  GENROU: {
    H: (p) => (isFiniteNumber(p.M) ? p.M / 2 : null),
  },
};

/** What a model's table has columns for: the schema's parameters, or the entries' own when it knows none. */
function metasFor(
  schema: ReadonlyArray<TopologyParamMeta> | undefined,
  rows: ReadonlyArray<ModelRow>,
): TopologyParamMeta[] {
  if (schema !== undefined) return schema.filter((m) => m.name !== 'idx' && m.name !== 'name');
  const names: string[] = [];
  for (const row of rows) {
    for (const name of Object.keys(row.params)) if (!names.includes(name)) names.push(name);
  }
  return names.map((name) => ({
    name,
    kind:
      typeof rows.find((r) => name in r.params)?.params[name] === 'number' ? 'number' : 'string',
    required: false,
    unit: null,
  }));
}

function columnsFor(
  kind: string,
  metas: ReadonlyArray<TopologyParamMeta>,
): ColumnConfig<ModelRow>[] {
  const derived = DERIVED[kind] ?? {};
  const columns: ColumnConfig<ModelRow>[] = [
    { key: 'idx', label: 'idx', minWidth: 80, accessor: (r) => r.idx },
    { key: 'name', label: 'name', minWidth: 120, accessor: (r) => r.name },
  ];
  for (const meta of metas) {
    const label = meta.unit ? `${meta.name} (${meta.unit})` : meta.name;
    const minWidth = Math.max(80, label.length * 8 + 36);
    const derive = derived[meta.name];
    if (meta.kind === 'number') {
      columns.push({
        key: meta.name,
        label,
        title: derive
          ? `${meta.name} is M divided by two. Typing it sets M.`
          : (meta.info ?? undefined),
        minWidth,
        numeric: true,
        format: formatParamValue,
        accessor: (r) => {
          if (derive) return derive(r.params);
          return finiteOrNull(r.params[meta.name]);
        },
        edit: { param: meta.name },
      });
    } else {
      columns.push({
        key: meta.name,
        label,
        title:
          meta.kind === 'string'
            ? (meta.info ?? undefined)
            : `Links to a ${meta.kind.replace('_idx', '')}`,
        minWidth,
        accessor: (r) => {
          const v = r.params[meta.name];
          return v === undefined ? null : String(v);
        },
      });
    }
  }
  return columns;
}

export interface ModelParamsGridProps {
  family: ModelFamily;
  className?: string;
}

export function ModelParamsGrid({ family, className }: ModelParamsGridProps) {
  const spec = FAMILIES[family];
  const topology = useCurrentTopology();
  const schema = useTopologySchema();
  const setSelectedNodeId = useSldStore((s) => s.setSelectedNodeId);
  const selectedNodeId = useSldStore((s) => s.selectedNodeId);
  const setSelectedElement = useCaseStore((s) => s.setSelectedElement);
  const [chosen, setChosen] = useState<string | null>(null);

  const rowsByKind = useMemo(() => {
    const byKind = new Map<string, ModelRow[]>();
    if (!topology) return byKind;
    const loads = new Set(topology.loads);
    for (const entry of spec.entries(topology)) {
      const idx = String(entry.idx);
      const row: ModelRow = {
        rowId: `${entry.kind}-${idx}`,
        idx,
        name: entry.name,
        kind: entry.kind,
        group: entry.group ?? null,
        undrawn: isUndrawnGroup(entry.group),
        load: loads.has(entry),
        params: entry.params ?? {},
      };
      byKind.set(entry.kind, [...(byKind.get(entry.kind) ?? []), row]);
    }
    return byKind;
  }, [topology, spec]);

  const kinds = [...rowsByKind.keys()];
  const kind = chosen !== null && rowsByKind.has(chosen) ? chosen : (kinds[0] ?? null);
  const rows = useMemo(
    () => (kind === null ? [] : (rowsByKind.get(kind) ?? [])),
    [rowsByKind, kind],
  );
  const [showMore, setShowMore] = useState(false);
  const everyMeta = kind === null ? undefined : schema.data?.models[kind];
  const moreCount = everyMeta?.filter((m) => m.more).length ?? 0;
  const schemaMetas = useMemo(
    () => (showMore ? everyMeta : everyMeta?.filter((m) => !m.more)),
    [showMore, everyMeta],
  );
  const columns = useMemo(
    () => (kind === null ? [] : columnsFor(kind, metasFor(schemaMetas, rows))),
    [kind, schemaMetas, rows],
  );

  // A device the diagram does not draw is changed like a bus: before a run, or
  // after Reset run, and so is a model the engine has none of. Edit mode's copy
  // of the case is for the controllers the engine runs.
  const engineLacks = useEngineLacks();
  const controllers =
    spec.controllers && rows[0]?.undrawn !== true && !(kind !== null && engineLacks(kind));
  const editing = useGridEditing(controllers ? CONTROLLER_TARGET : MACHINE_TARGET);

  const onRowClick = (id: string) => {
    const row = rows.find((r) => r.rowId === id);
    if (row === undefined) return;
    if (row.load) {
      setSelectedElement({ kind: 'load', idx: row.idx, modelClass: row.kind });
      setSelectedNodeId(`load-${row.idx}`);
    } else if (spec.controllers) {
      setSelectedElement({
        kind: 'controller',
        subKind: subKindForControllerClass(row.kind, row.group),
        modelClass: row.kind,
        idx: row.idx,
      });
      setSelectedNodeId(`controller-${row.kind}-${row.idx}`);
    } else {
      // The diagram has one node per bus's generators, named for the idx.
      setSelectedNodeId(`generator-${row.idx}`);
      setSelectedElement({ kind: 'generator', idx: row.idx, modelClass: row.kind });
    }
  };

  let selectedRowId: string | null = null;
  if (spec.controllers) {
    if (selectedNodeId?.startsWith('controller-')) {
      selectedRowId = selectedNodeId.replace(/^controller-/, '');
    } else if (selectedNodeId?.startsWith('load-')) {
      const selectedIdx = selectedNodeId.replace(/^load-/, '');
      selectedRowId = rows.find((r) => r.load && r.idx === selectedIdx)?.rowId ?? null;
    }
  } else if (selectedNodeId?.startsWith('generator-')) {
    const selectedIdx = selectedNodeId.replace(/^generator-/, '');
    selectedRowId = rows.find((r) => r.idx === selectedIdx)?.rowId ?? null;
  }

  return (
    <div className={cn('flex min-h-0 flex-1 flex-col', className)}>
      {kinds.length > 0 ? (
        <div className="border-border bg-muted/10 flex shrink-0 items-start gap-1 border-b px-1 py-0.5">
          <div
            role="group"
            aria-label="Model"
            data-testid={`${spec.testId}-models`}
            className="flex min-w-0 flex-1 flex-wrap items-center gap-1"
          >
            {kinds.map((k) => (
              <button
                key={k}
                type="button"
                aria-pressed={k === kind}
                data-testid={`${spec.testId}-model-${k}`}
                onClick={() => setChosen(k)}
                className={cn(
                  'rounded-[var(--radius-sm)] border px-2 py-0.5 font-mono text-[11px]',
                  'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
                  k === kind
                    ? 'border-primary bg-primary/10 text-foreground'
                    : 'border-border text-muted-foreground hover:text-foreground',
                )}
              >
                {k} <span className="text-muted-foreground">{rowsByKind.get(k)?.length ?? 0}</span>
              </button>
            ))}
          </div>
          {moreCount > 0 ? (
            <button
              type="button"
              aria-pressed={showMore}
              data-testid={`${spec.testId}-more`}
              onClick={() => setShowMore((shown) => !shown)}
              className={cn(
                'shrink-0 rounded-[var(--radius-sm)] border px-2 py-0.5 text-[11px]',
                'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
                showMore
                  ? 'border-primary bg-primary/10 text-foreground'
                  : 'border-border text-muted-foreground hover:text-foreground',
              )}
            >
              More parameters ({moreCount})
            </button>
          ) : null}
        </div>
      ) : null}
      <DataGrid<ModelRow>
        columns={columns}
        rows={rows}
        rowIdAccessor={(r) => r.rowId}
        onRowClick={onRowClick}
        selectedRowId={selectedRowId}
        emptyState={
          topology
            ? `No ${spec.noun} in this case. ${spec.emptyHint}`
            : `Load a case to see ${spec.noun}.`
        }
        testId={spec.testId}
        ariaLabel={spec.label}
        exportPanel={kind === null ? family : `${family}-${kind.toLowerCase()}`}
        filterable
        copyable
        editing={editing}
      />
    </div>
  );
}

export function MachinesGrid({ className }: { className?: string }) {
  return <ModelParamsGrid family="machines" className={className} />;
}

export function ExcitersGrid({ className }: { className?: string }) {
  return <ModelParamsGrid family="exciters" className={className} />;
}

export function GovernorsGrid({ className }: { className?: string }) {
  return <ModelParamsGrid family="governors" className={className} />;
}

export function OtherModelsGrid({ className }: { className?: string }) {
  return <ModelParamsGrid family="others" className={className} />;
}
