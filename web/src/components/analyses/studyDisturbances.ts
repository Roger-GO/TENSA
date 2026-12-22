/**
 * The scheduled disturbances in the form every engine reads.
 *
 * The list of the page is made for the open session: it names a device by its
 * model and idx. An analysis on several engines takes the neutral kinds instead
 * (`bus_fault`, `branch_trip`, `gen_trip`, ...), which name elements by key.
 * What has no such kind is said in a sentence and never left out.
 */
import type { CaseEvent, DisturbanceSpec, TopologyEntry, TopologySummary } from '@/api/types';

export interface NeutralDisturbances {
  /** Null: what the case itself sets, which no list has to repeat. */
  disturbances: Record<string, unknown>[] | null;
  problems: string[];
}

interface Switching {
  model: string;
  idx: string;
  t: number;
}

const BRANCH_MODEL = 'Line';

function entryOf(
  entries: readonly TopologyEntry[] | undefined,
  idx: string,
  model?: string,
): TopologyEntry | undefined {
  const same = (entries ?? []).filter((entry) => String(entry.idx) === idx);
  return same.find((entry) => entry.kind === model) ?? same[0];
}

/** The unit a machine or a static generator belongs to: its key up to the role. */
function unitKey(key: string): string {
  return key.split('/', 1)[0] ?? key;
}

/** Switchings in time order, each a trip or a closing by the state the one before left. */
function switchings(
  topology: TopologySummary,
  list: readonly Switching[],
  problems: string[],
): Record<string, unknown>[] {
  const inService = new Map<string, boolean>();
  const out: Record<string, unknown>[] = [];
  for (const { model, idx, t } of [...list].sort((a, b) => a.t - b.t)) {
    const branch = model === BRANCH_MODEL;
    const entry = branch
      ? (entryOf(topology.lines, idx) ?? entryOf(topology.transformers, idx))
      : entryOf(topology.generators, idx, model);
    const key = entry?.key ?? null;
    if (entry === undefined || key === null) {
      problems.push(
        `The switching of ${model} ${idx} cannot be sent to these engines: they take one of a line, a transformer or a generator.`,
      );
      continue;
    }
    const target = branch ? key : unitKey(key);
    const on = inService.get(target) ?? String(entry.params?.['u'] ?? 1) !== '0';
    inService.set(target, !on);
    if (branch) out.push({ kind: on ? 'branch_trip' : 'branch_close', target, t });
    else if (on) out.push({ kind: 'gen_trip', target, t });
    else {
      problems.push(
        `Generator ${idx} is out of service when it is switched at ${t} s, and these engines take a generator out only.`,
      );
    }
  }
  return out;
}

/**
 * The scheduled list, and with it the case's own events where `withCase` asks
 * for them, as the request takes it. With nothing scheduled the case speaks for
 * itself: the answer is null, or an empty list when its events are left out.
 */
export function neutralDisturbances(
  topology: TopologySummary,
  scheduled: readonly DisturbanceSpec[],
  withCase: boolean,
): NeutralDisturbances {
  const events: readonly CaseEvent[] = topology.events ?? [];
  if (scheduled.length === 0 && (withCase || events.length === 0)) {
    return { disturbances: null, problems: [] };
  }
  const problems: string[] = [];
  const out: Record<string, unknown>[] = [];
  const switched: Switching[] = [];
  for (const spec of scheduled) {
    if (spec.kind === 'toggle') {
      switched.push({ model: spec.model, idx: String(spec.dev_idx), t: spec.t });
    } else if (spec.kind === 'fault') {
      const key = entryOf(topology.buses, String(spec.bus_idx))?.key ?? null;
      if (key === null) {
        problems.push(`The case has no bus ${spec.bus_idx} for the fault.`);
        continue;
      }
      out.push({
        kind: 'bus_fault',
        bus: key,
        t_on: spec.tf,
        t_clear: spec.tc,
        r_pu: spec.rf ?? 0,
        x_pu: spec.xf ?? 0,
      });
    } else {
      const idx = String(spec.dev_idx);
      const key =
        [
          topology.buses,
          topology.lines,
          topology.transformers,
          topology.generators,
          topology.loads,
          topology.shunts,
          topology.controllers,
        ]
          .flatMap((entries) => entries ?? [])
          .find((entry) => entry.kind === spec.model && String(entry.idx) === idx)?.key ?? null;
      if (key === null || spec.method !== '=') {
        problems.push(
          key === null
            ? `The case has no ${spec.model} ${idx} for the change of ${spec.src}.`
            : `The change of ${spec.src} on ${spec.model} ${idx} cannot be sent to these engines: they take the value it is set to, not an amount to add or multiply by.`,
        );
        continue;
      }
      out.push({ kind: 'set', target: key, param: spec.src, value: spec.amount, t: spec.t });
    }
  }
  if (withCase) {
    for (const event of events) {
      if (event.kind === 'toggle' && event.dev_idx != null) {
        switched.push({ model: event.model ?? '', idx: String(event.dev_idx), t: event.t });
      } else {
        problems.push(
          `The case sets a ${event.kind === 'fault' ? 'fault' : 'change'} at ${event.t} s that cannot be sent beside the disturbances scheduled here.`,
        );
      }
    }
  }
  out.push(...switchings(topology, switched, problems));
  return { disturbances: out, problems };
}
