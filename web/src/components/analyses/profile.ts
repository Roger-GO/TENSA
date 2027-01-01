/** A load profile made from a few numbers, for a study that asks what the load is at each step. */

export type ProfileShape = 'day' | 'ramp';

export interface ProfileAsk {
  shape: ProfileShape;
  /** The lowest and the highest value; of a ramp, the first and the last. */
  low: number;
  high: number;
  /** The hour of the highest value of a day. */
  peakHour: number;
  steps: number;
  stepMinutes: number;
}

const DAY_HOURS = 24;
/** Between the trough and the peak of a day, which is earlier in the night than half a day. */
const RISE_HOURS = 15;

/** Where the day stands between its trough (0) and its peak (1), at an hour of the clock. */
function dayShape(hour: number, peakHour: number): number {
  const sinceTrough = (((hour - peakHour + RISE_HOURS) % DAY_HOURS) + DAY_HOURS) % DAY_HOURS;
  return sinceTrough <= RISE_HOURS
    ? (1 - Math.cos((Math.PI * sinceTrough) / RISE_HOURS)) / 2
    : (1 + Math.cos((Math.PI * (sinceTrough - RISE_HOURS)) / (DAY_HOURS - RISE_HOURS))) / 2;
}

/**
 * The values, to three decimals. A day begins at midnight, rises for fifteen hours to its peak
 * and falls for nine, and goes round again where the steps run past it.
 */
export function profileValues(ask: ProfileAsk): number[] {
  return Array.from({ length: ask.steps }, (_, step) => {
    const at =
      ask.shape === 'ramp'
        ? ask.steps === 1
          ? 0
          : step / (ask.steps - 1)
        : dayShape((step * ask.stepMinutes) / 60, ask.peakHour);
    return Number((ask.low + (ask.high - ask.low) * at).toFixed(3));
  });
}

export const MOST_STEPS = 10_000;

/** What is wrong with the numbers typed, or null. */
export function profileProblem(ask: ProfileAsk): string | null {
  if (![ask.low, ask.high, ask.peakHour].every(Number.isFinite))
    return 'Enter a number in each field.';
  if (ask.low < 0 || ask.high < 0) return 'A load factor is 0 or more.';
  if (ask.shape === 'day' && (ask.peakHour < 0 || ask.peakHour > DAY_HOURS)) {
    return 'The hour of the peak is from 0 to 24.';
  }
  if (!Number.isInteger(ask.steps) || ask.steps < 1 || ask.steps > MOST_STEPS) {
    return `The number of steps is a whole number from 1 to ${MOST_STEPS}.`;
  }
  return null;
}
