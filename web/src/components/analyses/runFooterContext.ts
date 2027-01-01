import { createContext } from 'react';

/**
 * The foot of the Analysis tab, which stays in view while the form above it scrolls.
 * Undefined outside the tab, where a run control stays where it is written; null for
 * the moment before the foot is on the page.
 */
export const RunFooterContext = createContext<HTMLElement | null | undefined>(undefined);
