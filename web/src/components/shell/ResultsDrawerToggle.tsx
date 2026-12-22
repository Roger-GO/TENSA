import { Button } from '@/components/ui/button';
import { useLayoutStore } from '@/store/layout';
import { withShortcut } from '@/lib/shortcutFormatter';
import { cn } from '@/lib/cn';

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
        aria-hidden="true"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        className="h-4 w-4"
      >
        <path d="M4 20h16" />
        {collapsed ? <path d="M8 14l4-4 4 4" /> : <path d="M8 10l4 4 4-4" />}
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
