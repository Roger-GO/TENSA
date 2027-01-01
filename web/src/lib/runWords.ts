/**
 * What a button that starts an analysis says, whichever engines it is for and wherever it
 * stands: `Run`, and the name the analysis has in the list of the Analysis tab.
 */
export const RUN_WORDS = {
  pflow: 'Run power flow',
  tds: 'Run time domain',
  eig: 'Run eigenvalues',
  cpf: 'Run continuation power flow',
  se: 'Run state estimation',
} as const;

/** What it says while the analysis is at work. */
export const RUNNING = 'Running…';
