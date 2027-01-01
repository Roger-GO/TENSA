/**
 * Where the run control of the power flow and the time-domain run is drawn.
 *
 * `RunButton` owns the power flow and the streamed time-domain run, and with the
 * run its connection, so it is mounted once for as long as the page lives. Its
 * control belongs to the setup of the analysis it runs, which comes and goes: the
 * setup gives the element it is to be drawn in, and says which of the two it is.
 */
import { create } from 'zustand';

export interface RunSlotState {
  element: HTMLElement | null;
  mode: 'pf' | 'tds' | null;
  setSlot: (element: HTMLElement | null, mode: 'pf' | 'tds' | null) => void;
}

export const useRunSlotStore = create<RunSlotState>((set) => ({
  element: null,
  mode: null,
  setSlot: (element, mode) => set({ element, mode }),
}));
