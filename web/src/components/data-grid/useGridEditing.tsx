/**
 * useGridEditing: lets a ``DataGrid`` change the values of the devices its rows
 * stand for, through the route the Inspector uses, ``PUT /elements/{model}/{idx}``
 * (``useEditElement``), at any time, whatever ran before.
 *
 * The cells of one device are sent in one request, so a set that has to be in
 * order (the reactances of a machine) is judged as a set. A table whose model has
 * two columns for one value (a machine's H and M) settles them first, through
 * ``GridEditTarget.settle``, since the server refuses both in one request.
 *
 * While a run is under way the session takes nothing else: the cells are
 * read-only then, with the reason in the bar.
 *
 * Writes go one after another, since the server holds one request per session,
 * and each ends once the topology has been read again, so a cell shows the value
 * that was written and not the one before it. A value typed into a cell is then
 * confirmed with a toast that says Undo takes it back (``announceEdit``), as one
 * changed with the Inspector's pencil is.
 */
import { useCallback, useMemo, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { ProblemDetailsError } from '@/api/client';
import { queryKeys, useCurrentTopology, useEditElement, useTopologySchema } from '@/api/queries';
import type { ParamValue } from '@/api/types';
import { announceEdit } from '@/lib/announceEdit';
import { useMeasurementsNote } from '@/lib/measurementsNote';
import { useRunUnderWay } from '@/lib/runUnderWay';
import { useSessionStore } from '@/store/session';
import type { CellEdit, CommitResult, GridEditing } from './DataGrid';
import { heldAs, saidAs } from '@/components/elements/formFields';
import { cellKey } from './gridCells';

export interface GridEditTarget<Row> {
  /** The kind of the device a row stands for, as an edit names it (`Bus`, `Transformer`, `GENROU`). */
  model: (row: Row) => string;
  /** Its idx. */
  idx: (row: Row) => string;
  /**
   * Settles the params of one device's cells before they are sent as one request,
   * for a model whose table has two columns that set one value (a machine's H and
   * M). ``row`` is the device as the table shows it. It throws an ``Error`` whose
   * message is the reason when the cells cannot be settled, and then nothing of
   * the batch is written.
   */
  settle?: (row: Row, params: Record<string, ParamValue>) => Record<string, ParamValue>;
}

const EDIT_HINT = 'Double-click a value to change it, or paste values copied from a spreadsheet.';

/** What the server or the client said about a refused write, as a sentence. */
function reasonOf(err: unknown): string {
  const text =
    err instanceof ProblemDetailsError
      ? (err.detail ?? err.title)
      : err instanceof Error
        ? err.message
        : 'The write failed';
  return /[.!?]$/.test(text) ? text : `${text}.`;
}

interface ElementGroup<Row> {
  model: string;
  idx: string;
  /** The device's row, as the table showed it when the cells were edited. */
  row: Row;
  params: Record<string, ParamValue>;
  count: number;
}

export function useGridEditing<Row>(target: GridEditTarget<Row>): GridEditing<Row> {
  const { model: modelOf, idx: idxOf, settle } = target;
  const queryClient = useQueryClient();
  const topology = useCurrentTopology();
  const schema = useTopologySchema();
  const sessionId = useSessionStore((s) => s.sessionId);
  const lockedReason = useRunUnderWay();
  const measurementsNote = useMeasurementsNote();
  const editElement = useEditElement();

  const [pending, setPending] = useState<ReadonlySet<string>>(() => new Set());
  const [error, setError] = useState<string | null>(null);
  // Writes queue behind each other: the server answers a second request on a
  // session that is busy with a 409. The chain never rejects (a write resolves
  // with its result), so a failed one does not stop the next.
  const chain = useRef<Promise<unknown>>(Promise.resolve());

  const editable = topology !== null && sessionId !== null && lockedReason === null;

  // The numeric parameters each model takes, from the schema the add and edit
  // forms use, so a column the model has no such parameter for stays read-only.
  const numericParams = useMemo(() => {
    const byModel = new Map<string, ReadonlySet<string>>();
    const { models = {}, fields = {} } = schema.data ?? {};
    for (const model of new Set([...Object.keys(models), ...Object.keys(fields)])) {
      const both = [...(models[heldAs(model)] ?? []), ...(fields[model] ?? [])];
      byModel.set(model, new Set(both.filter((m) => m.kind === 'number').map((m) => m.name)));
    }
    return byModel;
  }, [schema.data]);

  // What a field of the network is called in a sentence; a parameter goes by its name.
  const calledOf = useCallback(
    (name: string) => {
      const listed = Object.values(schema.data?.fields ?? {}).flat();
      const meta = listed.find((m) => m.name === name);
      return meta === undefined ? name : saidAs(meta);
    },
    [schema.data],
  );

  const canEdit = useCallback<GridEditing<Row>['canEdit']>(
    (row, column) =>
      editable &&
      column.edit !== undefined &&
      numericParams.get(modelOf(row))?.has(column.edit.param) === true,
    [editable, numericParams, modelOf],
  );

  const commit = useCallback(
    (edits: ReadonlyArray<CellEdit<Row>>): Promise<CommitResult> => {
      const keys = edits.map((e) => cellKey(e.rowId, e.column.key));
      setPending((prev) => new Set([...prev, ...keys]));
      setError(null);

      const run = async (): Promise<CommitResult> => {
        let applied = 0;
        let writing = '';
        const calledIn = ({ params, model, idx }: ElementGroup<Row>) =>
          `${Object.keys(params).map(calledOf).join(', ')} of ${model} ${idx}`;
        try {
          if (sessionId === null || !editable) {
            throw new Error('The values cannot be changed now.');
          }
          const groups = new Map<string, ElementGroup<Row>>();
          for (const e of edits) {
            const model = modelOf(e.row);
            const idx = idxOf(e.row);
            const key = `${model}\u0000${idx}`;
            const group = groups.get(key) ?? { model, idx, row: e.row, params: {}, count: 0 };
            group.params[e.column.edit?.param ?? e.column.key] = e.value;
            group.count += 1;
            groups.set(key, group);
          }
          // Every device's cells are settled before the first is written, so a
          // block that cannot be settled writes nothing.
          if (settle !== undefined) {
            for (const group of groups.values()) {
              writing = calledIn(group);
              group.params = settle(group.row, group.params);
            }
          }
          for (const group of groups.values()) {
            writing = calledIn(group);
            await editElement.mutateAsync({
              sessionId,
              model: group.model,
              idx: group.idx,
              params: group.params,
            });
            applied += group.count;
          }
          return { applied, failed: false };
        } catch (err) {
          const partial =
            edits.length > 1 ? ` ${applied} of ${edits.length} values were written before it.` : '';
          setError(`Could not set ${writing || 'the value'}. ${reasonOf(err)}${partial}`);
          return { applied, failed: true };
        } finally {
          // Wait for the read of the topology that follows a write, so the cell
          // shows what was written when it stops being marked as pending. The
          // write's own hook has asked for that read already: join it, rather
          // than cancel it for another.
          if (sessionId !== null) {
            await queryClient.invalidateQueries(
              { queryKey: queryKeys.topology(sessionId) },
              { cancelRefetch: false },
            );
          }
          setPending((prev) => {
            const next = new Set(prev);
            for (const key of keys) next.delete(key);
            return next;
          });
        }
      };

      const result = chain.current.then(run);
      chain.current = result;
      return result;
    },
    [sessionId, editable, settle, modelOf, idxOf, editElement, queryClient, calledOf],
  );

  // Named by the column that was typed into, which for a machine's H is not the
  // param the request carried (``settle`` sends M).
  const confirmTyped = useCallback(
    (edit: CellEdit<Row>) =>
      announceEdit(modelOf(edit.row), idxOf(edit.row), [
        calledOf(edit.column.edit?.param ?? edit.column.key),
      ]),
    [modelOf, idxOf, calledOf],
  );

  const dismissError = useCallback(() => setError(null), []);

  return {
    canEdit,
    commit,
    confirmTyped,
    pending,
    error,
    dismissError,
    lockedReason,
    hint:
      lockedReason ??
      (editable ? [EDIT_HINT, measurementsNote].filter(Boolean).join(' ') : undefined),
  };
}
