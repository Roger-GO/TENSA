import { useContext, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { RunFooterContext } from './runFooterContext';

/** Draws the run control of a form, and what it says of the run, at the foot of the tab. */
export function RunFooter({ children }: { children: ReactNode }) {
  const foot = useContext(RunFooterContext);
  if (foot === undefined) return <>{children}</>;
  return foot === null ? null : createPortal(children, foot);
}
