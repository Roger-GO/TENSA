import { Button } from '@/components/ui/button';
import { useLayoutStore } from '@/store/layout';
import { SHORTCUTS } from '@/lib/shortcuts';
import { withShortcut } from '@/lib/shortcutFormatter';
import { cn } from '@/lib/cn';

/**
 * Toggle the System bar. Ctrl+J is bound to the same action. The icon is a table, which is
 * what the bar holds; the Results bar beside it has a curve. Whether the bar is open is
 * said by the pressed look of the button and by its name.
 */
export function BottomDrawerToggle({ className }: { className?: string }) {
  const collapsed = useLayoutStore((s) => s.bottomDrawerCollapsed);
  const toggle = useLayoutStore((s) => s.toggleBottomDrawer);
  const tooltip = withShortcut(
    collapsed ? 'Show System' : 'Hide System',
    SHORTCUTS.toggleBottomDrawer,
  );
  return (
    <Button
      type="button"
      variant="ghost"
      size="sm"
      onClick={toggle}
      data-testid="top-bar-toggle-drawer"
      data-collapsed={collapsed ? 'true' : 'false'}
      data-active={collapsed ? 'false' : 'true'}
      aria-label={tooltip}
      aria-pressed={!collapsed}
      title={tooltip}
      className={cn('px-2', 'data-[active=true]:bg-muted', className)}
    >
      <svg
        data-testid={
          collapsed ? 'top-bar-toggle-drawer-icon-expand' : 'top-bar-toggle-drawer-icon-collapse'
        }
        aria-hidden="true"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        className="h-4 w-4"
      >
        <rect x="4" y="5" width="16" height="14" rx="1" />
        <path d="M4 10h16M4 14.5h16M10 10v9" />
      </svg>
    </Button>
  );
}
