/**
 * What a value of an element of the network is called in a sentence: `active power`, for
 * `p_mw` as the forms send it and for `p0` as a step of Undo names it. The words are those of
 * the forms, which come with the topology schema; until it is read, and for a parameter of any
 * other model, a value goes by its name.
 */
import type { TopologyParamMeta, TopologySchema } from '@/api/types';

/**
 * The model a kind of the network is held as: a transformer has fields of its own and is a
 * `Line` with a turns ratio for the engine. An edit names the kind and not the model, since
 * the two have a ratio of the same name (`tap`): the case's is between the rated voltages of
 * the transformer, the engine's between those of the buses.
 */
export function heldAs(kind: string): string {
  return kind === 'Transformer' ? 'Line' : kind;
}

/** What a field is called in a sentence: `active power`, `ID`, or the name of a parameter. */
export function saidAs(meta: TopologyParamMeta): string {
  if (meta.param === undefined || !meta.label) return meta.name;
  const second = meta.label.charAt(1);
  return second !== second.toLowerCase()
    ? meta.label
    : meta.label.charAt(0).toLowerCase() + meta.label.slice(1);
}

let fields: NonNullable<TopologySchema['fields']> = {};

/** Take the words from the schema the server sent. */
export function rememberFieldWords(schema: TopologySchema): void {
  fields = schema.fields ?? {};
}

/** The words for the value `name` of an element of `model`, or of any kind when none is said. */
export function wordsFor(name: string, model?: string): string {
  // A transformer is a `Line` for the engine, so its own fields are looked through after.
  const kinds =
    model === undefined
      ? Object.keys(fields)
      : model === 'Line'
        ? ['Line', 'Transformer']
        : [model];
  for (const kind of kinds) {
    const metas = fields[kind] ?? [];
    const meta =
      metas.find((m) => m.name === name) ??
      (model === undefined ? undefined : metas.find((m) => m.param === name));
    if (meta !== undefined) return saidAs(meta);
  }
  return name;
}
