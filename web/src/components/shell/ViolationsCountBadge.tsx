/** How many limits the last power flow broke, or came near, beside the name of the Violations tab. */
import { cn } from '@/lib/cn';
import { useViolationReport } from '@/lib/useViolationReport';

export function ViolationsCountBadge() {
  const report = useViolationReport();
  if (report === null || report.items.length === 0) return null;
  const violations = report.violationCount > 0;
  const count = violations ? report.violationCount : report.warningCount;
  return (
    <span
      data-testid="violations-tab-count"
      data-severity={violations ? 'violation' : 'warning'}
      title={`${count} ${violations ? 'violation' : 'warning'}${count === 1 ? '' : 's'}`}
      className={cn(
        'ml-1.5 inline-flex min-w-4 items-center justify-center rounded-full px-1',
        'text-[10px] leading-4 font-semibold',
        violations ? 'bg-danger text-danger-foreground' : 'bg-warning text-warning-foreground',
      )}
    >
      {count}
    </span>
  );
}
