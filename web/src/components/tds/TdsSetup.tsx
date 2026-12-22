import { cn } from '@/lib/cn';
import { RunStatusBadge } from './RunStatusBadge';
import { TdsConfigPanel } from './TdsConfigPanel';

/** The TDS status and run options in one narrow, vertically scrolling column. */
export function TdsSetup({ className }: { className?: string }) {
  return (
    <div
      data-testid="tds-setup"
      className={cn(
        'flex h-full min-w-0 flex-col gap-2 overflow-x-hidden overflow-y-auto',
        className,
      )}
    >
      <RunStatusBadge className="self-start" />
      <TdsConfigPanel className="min-w-0" />
    </div>
  );
}
