/**
 * Which engines run a kind of element, in words.
 *
 * A case holds models that not every engine has. `kinds` of the topology schema
 * says of each the engines that have it (`engines`, `null` for the parts of the
 * network, which every engine reads) and, for one ANDES has no model for, the
 * model it runs in its place (`andes_runs_it_as`). The palette, the Add element
 * form and the Inspector all say it with the words from here, so a person reads
 * the same thing wherever the kind is.
 */
import type { TopologySchema } from '@/api/types';
import { engineLabel } from '@/lib/engines';

export type KindInfo = NonNullable<TopologySchema['kinds']>[string];

/** What the schema says of a kind, or `null` for one it does not list. */
export function kindInfoOf(
  kind: string,
  schema: TopologySchema | null | undefined,
): KindInfo | null {
  return schema?.kinds?.[kind] ?? null;
}

/** Whether an engine has a model of this name. Every engine has the parts of the network. */
export function engineHas(info: Pick<KindInfo, 'engines'>, engine: string): boolean {
  return info.engines === null || info.engines === undefined || info.engines.includes(engine);
}

/** Whether ANDES has a model of this name. One it has none for has no page in its documentation. */
export function andesHas(info: Pick<KindInfo, 'engines'>): boolean {
  return engineHas(info, 'andes');
}

/** "ANDES", "ANDES and Sienna", "ANDES, Sienna and VeraGrid". */
function listed(names: readonly string[]): string {
  if (names.length <= 1) return names.join('');
  return `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`;
}

/** What ANDES does with a kind it has no model for, or `null` where it has one. */
function andesDoes(info: KindInfo): string | null {
  if (andesHas(info)) return null;
  const standIn = info.andes_runs_it_as ?? null;
  return standIn === null ? 'ANDES leaves it out' : `ANDES runs it as ${standIn}`;
}

/** The few words of a row: "Runs in Sienna, VeraGrid; ANDES runs it as SEXS". */
export function enginesInShort(info: KindInfo): string {
  const engines = info.engines ?? null;
  if (engines === null) return 'Runs in every engine';
  const parts = [
    engines.length === 0 ? 'Kept in the case' : `Runs in ${engines.map(engineLabel).join(', ')}`,
    andesDoes(info),
  ];
  return parts.filter((part) => part !== null).join('; ');
}

/**
 * The line of a form or of the Inspector: "Runs in Sienna and VeraGrid. ANDES
 * runs it as SEXS." It says that what ANDES leaves out stays in the case, since
 * a run that is made without an element is otherwise read as one that had it.
 */
export function enginesInFull(info: KindInfo): string {
  const engines = info.engines ?? null;
  if (engines === null) return 'Runs in every engine.';
  const runs =
    engines.length === 0
      ? 'No engine runs it: it is kept in the case.'
      : `Runs in ${listed(engines.map(engineLabel))}.`;
  const andes = andesDoes(info);
  if (andes === null) return runs;
  const stays = info.andes_runs_it_as == null && engines.length > 0;
  return `${runs} ${andes}${stays ? ' of its runs, and it stays in the case' : ''}.`;
}

/**
 * Why a form does not take the models the session's engine has none of: "ANDES
 * has no model named ESAC6A or GENSAL, so its runs cannot act on them." `null`
 * where there is nothing to say.
 */
export function lackedText(engine: string | null, kinds: readonly string[]): string | null {
  if (engine === null || kinds.length === 0) return null;
  const names =
    kinds.length === 1
      ? kinds[0]
      : `${kinds.slice(0, -1).join(', ')} or ${kinds[kinds.length - 1]}`;
  const them = kinds.length === 1 ? 'it' : 'them';
  return `${engineLabel(engine)} has no model named ${names}, so its runs cannot act on ${them}.`;
}

/** The param that holds the constants of a model whose constants have no names. */
export const CONSTANTS_PARAM = 'constants';

/** Why the constants of such a model are shown and cannot be changed. */
export const CONSTANTS_TEXT =
  'TENSA does not have the names of the constants of this model, so it shows them in the order the PSS/E file has them. They are kept as they are and cannot be changed here.';
