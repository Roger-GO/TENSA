// IEC 60617-style icon manifest: maps a model to its SVG asset URL.
//
// A model with a symbol of its own is in `iconManifest`. Any other is drawn by
// what it is, which its group says (`iconOfGroup`): every synchronous machine has
// the machine's symbol, whatever it is called. A model that is neither falls back
// to `bus.svg`, so the diagram always draws something.
//
// Vite resolves these `?url` imports to the final hashed asset URL at build
// time (and to a dev-server URL in `pnpm dev`). Consumers receive a string and
// can drop it into an <img src> or fetch it for inline-SVG injection.

import { groupOf } from '@/lib/modelGroups';
import busUrl from './bus.svg?url';
import lineUrl from './line.svg?url';
import transformer2wUrl from './transformer-2w.svg?url';
import transformer3wUrl from './transformer-3w.svg?url';
import generatorUrl from './generator.svg?url';
import generatorSyngenUrl from './generator-syngen.svg?url';
import loadUrl from './load.svg?url';
import shuntCapUrl from './shunt-cap.svg?url';
import shuntReactorUrl from './shunt-reactor.svg?url';
import groundUrl from './ground.svg?url';

/**
 * Raw map from model name → resolved SVG URL.
 *
 * Keys mirror the `kind` strings the substrate's topology endpoint emits.
 * Multiple models can map to the same icon when they share a one-line
 * diagram convention (e.g., PV / Slack both render as a generator symbol).
 */
export const iconManifest: Readonly<Record<string, string>> = Object.freeze({
  // Buses
  Bus: busUrl,

  // Transmission lines / branches
  Line: lineUrl,

  // Transformers
  Transformer: transformer2wUrl,
  Trafo: transformer2wUrl,
  Trafo2: transformer2wUrl,
  Transformer2W: transformer2wUrl,
  Trafo3: transformer3wUrl,
  Transformer3W: transformer3wUrl,

  // Static generators (power-flow only)
  PV: generatorUrl,
  Slack: generatorUrl,
  SW: generatorUrl,

  // Shunts — capacitive
  Shunt: shuntCapUrl,
  ShuntCap: shuntCapUrl,
  ShuntC: shuntCapUrl,

  // Shunts — inductive
  ShuntL: shuntReactorUrl,
  ShuntReactor: shuntReactorUrl,

  // Reference / ground (rarely emitted directly by stock cases; included for
  // completeness so the SLD can annotate explicit ground references).
  Ground: groundUrl,
});

/**
 * The symbol of a model by its group: a machine takes part in a time-domain run
 * and has the synchronous machine's, a load and a motor that stands for one the
 * load's.
 */
export const iconOfGroup: Readonly<Record<string, string>> = Object.freeze({
  ACNode: busUrl,
  ACLine: lineUrl,
  StaticGen: generatorUrl,
  SynGen: generatorSyngenUrl,
  StaticLoad: loadUrl,
  DynLoad: loadUrl,
  Motor: loadUrl,
  StaticShunt: shuntCapUrl,
});

/**
 * The URL used when neither the model nor its group has a symbol. Renders a bus
 * symbol so the canvas stays visually coherent.
 */
export const fallbackIconUrl: string = busUrl;

/**
 * The icon URL of a model, by its name and then by its group. `group` is the
 * one the server gives with the element.
 *
 * Matching is exact and case-sensitive: the server sends canonical names, and
 * silently coercing case would mask a bug of its own.
 */
export function iconForModel(model: string, group?: string | null): string {
  const known = groupOf({ kind: model, group });
  return (
    iconManifest[model] ?? (known === null ? undefined : iconOfGroup[known]) ?? fallbackIconUrl
  );
}
