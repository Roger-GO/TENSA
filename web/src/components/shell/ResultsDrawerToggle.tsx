import { Button } from '@/components/ui/button';
import { useLayoutStore } from '@/store/layout';
import { withShortcut } from '@/lib/shortcutFormatter';
import { cn } from '@/lib/cn';

/** Toggle the Results bar. The icon is a curve on its axes; the System bar has a table. */
export function ResultsDrawerToggle({ className }: { className?: string }) {
  const collapsed = useLayoutStore((s) => s.resultsCollapsed);
  const hasUnread = useLayoutStore((s) => s.drawerHasUnreadResults);
  const toggle = useLayoutStore((s) => s.toggleResults);
  const tooltip = withShortcut(collapsed ? 'Show Results' : 'Hide Results', 'ctrl+shift+j');
  return (
    <Button
      type="button"
      variant="ghost"
      size="sm"
      onClick={toggle}
      data-testid="top-bar-toggle-results"
      data-collapsed={collapsed ? 'true' : 'false'}
      data-active={collapsed ? 'false' : 'true'}
      data-has-unread={hasUnread ? 'true' : 'false'}
      aria-label={tooltip}
      aria-pressed={!collapsed}
      title={tooltip}
      className={cn('relative px-2', 'data-[active=true]:bg-muted', className)}
    >
      <svg
        data-testid={
          collapsed ? 'top-bar-toggle-results-icon-expand' : 'top-bar-toggle-results-icon-collapse'
        }
        aria-hidden="true"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        className="h-4 w-4"
      >
        <path d="M4 4v16h16" />
        <path d="M7.5 15l4-5 3 3 5-7" />
      </svg>
      {hasUnread ? (
        <span
          data-testid="top-bar-toggle-results-unread-dot"
          aria-hidden="true"
          className="bg-primary ring-background absolute -top-0.5 -right-0.5 size-2 rounded-full ring-2"
        />
      ) : null}
    </Button>
  );
}
