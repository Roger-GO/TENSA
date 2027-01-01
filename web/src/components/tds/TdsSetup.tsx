import { cn } from '@/lib/cn';
import { TdsConfigPanel } from './TdsConfigPanel';

/** The options of a time-domain run in one narrow column. How a run goes is in the top bar. */
export function TdsSetup({ className }: { className?: string }) {
  return (
    <div
      data-testid="tds-setup"
      className={cn('h-full min-w-0 overflow-x-hidden overflow-y-auto', className)}
    >
      <TdsConfigPanel className="min-w-0" />
    </div>
  );
}
