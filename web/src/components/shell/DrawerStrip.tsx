import type { ReactNode } from 'react';
import * as TabsPrimitive from '@radix-ui/react-tabs';
import { cn } from '@/lib/cn';

export interface DrawerStripTab {
  value: string;
  label: string;
  title?: string;
  count?: ReactNode;
}

interface DrawerStripProps {
  name: string;
  tabs: readonly DrawerStripTab[];
  collapsed: boolean;
  onToggle: () => void;
  onTabClick?: (tab: string) => void;
  testIdPrefix: string;
  ariaLabel: string;
}

/** The shared tab strip and collapse button of the System and Results bars. */
export function DrawerStrip({
  name,
  tabs,
  collapsed,
  onToggle,
  onTabClick,
  testIdPrefix,
  ariaLabel,
}: DrawerStripProps) {
  const collapseLabel = collapsed ? `Open the ${name} bar` : `Collapse the ${name} bar to its tabs`;
  return (
    <div className="border-border bg-muted/30 flex h-8 shrink-0 items-stretch border-b">
      <span
        data-testid={`${testIdPrefix}-name`}
        className="text-muted-foreground flex shrink-0 items-center px-2 text-[10px] font-semibold tracking-[0.12em] uppercase"
      >
        {name}
      </span>
      <TabsPrimitive.List
        aria-label={ariaLabel}
        className="flex min-w-0 flex-1 items-stretch overflow-x-auto"
      >
        {tabs.map((tab) => (
          <TabsPrimitive.Trigger
            key={tab.value}
            value={tab.value}
            title={tab.title}
            data-testid={`${testIdPrefix}-tab-${tab.value}`}
            onClick={() => onTabClick?.(tab.value)}
            className={cn(
              'relative inline-flex items-center px-3 text-sm font-medium whitespace-nowrap',
              'text-muted-foreground hover:text-foreground',
              'border-r-border border-r last:border-r-0',
              'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
              'data-[state=active]:bg-background data-[state=active]:text-foreground',
              'data-[state=active]:shadow-[inset_0_2px_0_0_var(--color-primary)]',
              'transition-colors duration-[var(--duration-fast)]',
            )}
          >
            {tab.label}
            {tab.count}
          </TabsPrimitive.Trigger>
        ))}
      </TabsPrimitive.List>
      <button
        type="button"
        data-testid={`${testIdPrefix}-collapse`}
        aria-label={collapseLabel}
        aria-expanded={!collapsed}
        title={collapseLabel}
        onClick={onToggle}
        className={cn(
          'border-l-border inline-flex w-8 shrink-0 items-center justify-center border-l',
          'text-muted-foreground hover:text-foreground hover:bg-muted/60',
          'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
        )}
      >
        <svg
          aria-hidden="true"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="h-4 w-4"
        >
          {collapsed ? <path d="M7 14l5-5 5 5" /> : <path d="M7 10l5 5 5-5" />}
        </svg>
      </button>
    </div>
  );
}
