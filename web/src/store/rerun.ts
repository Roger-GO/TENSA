/**
 * The old results that are being made again, one after the other ("Run all again"). The
 * list is worked off by `RerunHost`; it is empty when nothing is run again.
 */
import { create } from 'zustand';
import type { AnalysisRoutine } from '@/api/analysisTypes';
import type { ResultRoutine } from './staleResults';

/** A routine of the open session, or an analysis on the engines its last run had. */
export type RerunItem =
  { on: 'session'; routine: ResultRoutine } | { on: 'engines'; routine: AnalysisRoutine };

export interface RerunState {
  items: readonly RerunItem[];
  /** Which of them runs now. */
  at: number;
  start: (items: readonly RerunItem[]) => void;
  /** The one that ran has ended, in a result or an error. */
  next: () => void;
  /** Start no more of them. The one that runs goes on. */
  stop: () => void;
}

const NONE = { items: [], at: 0 };

export const useRerunStore = create<RerunState>((set) => ({
  ...NONE,
  start: (items) => set({ items, at: 0 }),
  next: () => set((s) => (s.at + 1 < s.items.length ? { at: s.at + 1 } : NONE)),
  stop: () => set(NONE),
}));
