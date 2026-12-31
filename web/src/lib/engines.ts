/**
 * Engine names and what an engine can run.
 *
 * The server lists its engines at `GET /engines` (`useEngines`), each with the
 * routines it has and what a run of them takes. No session has an engine: a run
 * names the one it is to run on (`lib/chosenEngines.ts`), and these helpers say
 * what that one can be asked.
 */
import type { EngineList } from '@/api/types';

/**
 * The name shown for an engine: 'ANDES' for 'andes', 'Sienna' for 'sienna',
 * the name itself otherwise.
 */
export function engineLabel(name: string): string {
  switch (name) {
    case 'andes':
      return 'ANDES';
    case 'sienna':
      return 'Sienna';
    case 'pandapower':
      return 'pandapower';
    case 'veragrid':
      return 'VeraGrid';
    default:
      return name;
  }
}

/** ``label`` with the engine a result is from: "TDS #3 (ANDES)". */
export function withEngine(label: string, engine: string | undefined): string {
  return engine === undefined ? label : `${label} (${engineLabel(engine)})`;
}

/** The load models a dynamic run can apply, in the order the server lists them. */
export type TdsLoadModel = 'impedance' | 'power' | 'as-case';

/**
 * Per-routine options of one engine, as `routine_options` carries them. The
 * generated entry type carries the block as an open record; this is the shape
 * the readers below read of it.
 */
export interface RoutineOptions {
  streaming?: boolean;
  abort?: boolean;
  disturbances?: readonly string[];
  options?: { load_model?: readonly TdsLoadModel[] };
  /** The fields of a run request the engine takes beyond those every engine does. */
  fields?: readonly string[];
}

/** The `routine_options` block of one engine entry, or null when it has none. */
function routineOptionsOf(
  engines: EngineList | null | undefined,
  name: string | null,
): Record<string, RoutineOptions> | null {
  if (engines === null || engines === undefined || name === null) return null;
  const entry = engines.engines.find((e) => e.name === name);
  if (entry === undefined) return null;
  const block = (entry as { routine_options?: Record<string, RoutineOptions> }).routine_options;
  return block === undefined || block === null ? null : block;
}

/**
 * The options of routine `routine` of the engine `name`, or null when the
 * engines list is not loaded, does not name the engine, or the engine lists
 * no `routine_options` for the routine.
 */
export function engineRoutineOptions(
  engines: EngineList | null | undefined,
  name: string | null,
  routine: 'tds' | 'eig',
): RoutineOptions | null {
  return routineOptionsOf(engines, name)?.[routine] ?? null;
}

/** A field of a time-domain request that not every engine takes. */
export type TdsField = 'integrator' | 'vars' | 'dae_vars' | 'controllers' | 'tds_config_overrides';

/**
 * Whether the engine takes a field of a time-domain request, by the `fields` it
 * lists. True while the engines list is not loaded, so that no control goes and
 * comes back as the page starts.
 */
export function engineTakesTdsField(
  engines: EngineList | null | undefined,
  name: string | null,
  field: TdsField,
): boolean {
  const options = engineRoutineOptions(engines, name, 'tds');
  return options === null || (options.fields ?? []).includes(field);
}

/**
 * The load models the engine takes for a dynamic run, or null when it lists
 * none or the list is not loaded. Null means: show no load model
 * control and send no load_model field.
 */
export function engineLoadModels(
  engines: EngineList | null | undefined,
  name: string | null,
): readonly TdsLoadModel[] | null {
  return routineOptionsOf(engines, name)?.tds?.options?.load_model ?? null;
}

/** The load model chosen, where the engine of the run takes it; null leaves it to the engine. */
export function takenLoadModel(
  engines: EngineList | null | undefined,
  engine: string | null,
  loadModel: TdsLoadModel | null,
): TdsLoadModel | null {
  // Before the engines are known nothing says that it is not taken.
  if (loadModel === null || engines === null || engines === undefined) return loadModel;
  return engineLoadModels(engines, engine)?.includes(loadModel) === true ? loadModel : null;
}

/** A setting of a power flow that not every engine takes. */
export type PflowField =
  'flat_start' | 'enforce_q_limits' | 'n_factorize' | 'linesearch' | 'distributed_slack';

/**
 * Whether the engine takes a setting of a power flow, by the `fields` it lists.
 * True while the engines list is not loaded, as for the fields of a time-domain run.
 */
export function engineTakesPflowField(
  engines: EngineList | null | undefined,
  name: string | null,
  field: PflowField,
): boolean {
  const options = routineOptionsOf(engines, name)?.pflow;
  return options === undefined || (options.fields ?? []).includes(field);
}

/**
 * Whether a request for `routine` in the engine can give the settings of the power flow it
 * starts from: `pflow` among the `fields` of the routine. An engine that does not list it
 * solves that power flow by itself. True while the engines list is not loaded.
 */
export function engineStartsFromPflow(
  engines: EngineList | null | undefined,
  name: string | null,
  routine: 'eig' | 'tds' | 'cpf' | 'se',
): boolean {
  const options = routineOptionsOf(engines, name);
  return options === null || (options[routine]?.fields ?? []).includes('pflow');
}

/**
 * Whether the engine tells a time-domain run as it goes. One that does not answers
 * when the run has ended. True while the engines list is not loaded.
 */
export function engineStreams(engines: EngineList | null | undefined, name: string): boolean {
  return engineRoutineOptions(engines, name, 'tds')?.streaming ?? true;
}

/**
 * The power flow methods of the engine `name` in `engines`: the `methods` of
 * its `routine_options.pflow` (`NR`, `dishonest`, `NK` for ANDES; `ac`, `dc`,
 * `ptdf-dc` for Sienna), or null when the list is not loaded, does not name
 * the engine, or the entry carries no such array (an older server).
 */
export function enginePflowMethods(
  engines: EngineList | null | undefined,
  name: string | null,
): readonly string[] | null {
  if (engines === null || engines === undefined || name === null) return null;
  const entry = engines.engines.find((e) => e.name === name);
  const options = entry?.routine_options as Record<string, unknown> | undefined;
  const pflow = options?.['pflow'] as Record<string, unknown> | undefined;
  const methods = pflow?.['methods'];
  if (!Array.isArray(methods) || !methods.every((m) => typeof m === 'string')) return null;
  return methods as readonly string[];
}

/**
 * The engines here that have the worker op `op`, in the server's order. None while the
 * list is not loaded: an answer that is not there hides a feature and offers no route
 * the server refuses.
 */
export function enginesWithOp(engines: EngineList | null | undefined, op: string): string[] {
  return (engines?.engines ?? [])
    .filter((entry) => entry.available && Array.isArray(entry.ops) && entry.ops.includes(op))
    .map((entry) => entry.name);
}

/**
 * The versions of the engine's packages as one compact line
 * (`PowerSystems 5.12.5, PowerFlows 0.16.4`), or null when the engine
 * reports none (absent or empty map): nothing is shown for such an engine.
 * `julia` comes first, then the packages alphabetically; an engine that is one
 * package of its own name gives the version alone. The generated type carries `versions` as a required map;
 * the parameter also takes `undefined` so a reader of an older server
 * without the field reads it as none.
 */
export function engineVersionsLine(
  engine: string,
  versions: Record<string, string> | undefined,
): string | null {
  if (versions === undefined) return null;
  const names = Object.keys(versions);
  if (names.length === 0) return null;
  if (names.length === 1 && names[0] === engine) return versions[engine] ?? null;
  names.sort((a, b) => {
    if (a === 'julia') return b === 'julia' ? 0 : -1;
    if (b === 'julia') return 1;
    return a < b ? -1 : a > b ? 1 : 0;
  });
  return names.map((pkg) => `${pkg} ${versions[pkg] ?? ''}`).join(', ');
}

/** A format `POST /sessions/{id}/save` writes a case file in. TENSA writes all of them itself. */
export type SaveFormat = 'tensa' | 'xlsx' | 'json' | 'raw' | 'm';

/**
 * The order the Save system dialog lists the formats in: TENSA's
 * own workbook first, which keeps everything, then the two exchange formats, then json.
 */
export const SAVE_FORMATS: readonly SaveFormat[] = ['tensa', 'xlsx', 'raw', 'm', 'json'];
