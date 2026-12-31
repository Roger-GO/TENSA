/**
 * What a system that is started from nothing is started with: its frequency and its
 * base power. Every per-unit value of the edits made to it is on that base, so the two
 * are part of what the page has open (`CaseSelection`), go into the mark a reload of the
 * page reads (`store/reloadedCase.ts`) and are sent again wherever the system is started
 * again (`api/restoreEdits.ts`).
 */
import type { CaseSelection } from '@/store/case';

export interface SystemBase {
  freqHz: number;
  baseMva: number;
}

/** What a new system has unless another is asked for, the server's own defaults. */
export const USUAL_BASE: SystemBase = { freqHz: 60, baseMva: 100 };

/** The most the server takes of each; both are above zero. */
export const MAX_FREQ_HZ = 1000;
export const MAX_BASE_MVA = 1e6;

const within = (value: unknown, most: number): value is number =>
  typeof value === 'number' && value > 0 && value <= most;

/** The base `held` carries, or none for one kept without it or with no usable value. */
export function baseOf(held: { freqHz?: unknown; baseMva?: unknown }): SystemBase | null {
  const { freqHz, baseMva } = held;
  return within(freqHz, MAX_FREQ_HZ) && within(baseMva, MAX_BASE_MVA) ? { freqHz, baseMva } : null;
}

/** The open case for a system started from nothing on `base`. */
export function blankSelection(base: SystemBase | null): CaseSelection {
  return { primaryPath: null, addfiles: [], blank: true, ...(base ?? {}) };
}

/** `base` as `POST /sessions/{id}/blank` takes it; nothing for none, which is the usual one. */
export function blankBody(base: SystemBase | null): { freq_hz?: number; base_mva?: number } {
  return base === null ? {} : { freq_hz: base.freqHz, base_mva: base.baseMva };
}
