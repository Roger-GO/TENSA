import { useCallback, useEffect, useRef, useState } from 'react';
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
  /** Opens and shuts the bar. A bar that is always open leaves this out. */
  onToggle?: () => void;
  onTabClick?: (tab: string) => void;
  testIdPrefix: string;
  ariaLabel: string;
  /** Gives the bar the whole window. A bar that has it already leaves this out. */
  onMaximize?: () => void;
}

/** Which ends of a scrolling row have more behind them. A pixel is what rounding can leave. */
function hiddenEnds(list: HTMLElement): { left: boolean; right: boolean } {
  return {
    left: list.scrollLeft > 1,
    right: list.scrollLeft + list.clientWidth < list.scrollWidth - 1,
  };
}

function ScrollTabsButton({
  side,
  name,
  disabled,
  onClick,
  testId,
}: {
  side: 'left' | 'right';
  name: string;
  disabled: boolean;
  onClick: () => void;
  testId: string;
}) {
  const label = side === 'left' ? `Earlier ${name} tabs` : `More ${name} tabs`;
  return (
    <button
      type="button"
      data-testid={testId}
      // The arrow keys already walk through the tabs, so these are for the pointer.
      tabIndex={-1}
      aria-label={label}
      title={label}
      disabled={disabled}
      onClick={onClick}
      className={cn(
        'border-border inline-flex w-6 shrink-0 items-center justify-center border-l',
        'text-muted-foreground hover:text-foreground hover:bg-muted/60 disabled:opacity-30',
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
        className="h-3.5 w-3.5"
      >
        <path d={side === 'left' ? 'M14 7l-5 5 5 5' : 'M10 7l5 5-5 5'} />
      </svg>
    </button>
  );
}

/**
 * The shared tab strip and collapse button of the System and Results bars. The strip is one
 * row whatever the width of the window, since the height a shut bar keeps is counted on it
 * (`drawerSizes.ts`). Where the tabs do not fit, the row scrolls: two buttons after it bring
 * the hidden tabs into view, and a tab that is chosen or focused is always brought into view.
 */
export function DrawerStrip({
  name,
  tabs,
  collapsed,
  onToggle,
  onTabClick,
  testIdPrefix,
  ariaLabel,
  onMaximize,
}: DrawerStripProps) {
  const collapseLabel = collapsed ? `Open the ${name} bar` : `Collapse the ${name} bar to its tabs`;
  const listRef = useRef<HTMLDivElement>(null);
  const [hidden, setHidden] = useState({ left: false, right: false });
  const readHidden = useCallback(() => {
    const list = listRef.current;
    if (list === null) return;
    const next = hiddenEnds(list);
    setHidden((now) => (now.left === next.left && now.right === next.right ? now : next));
  }, []);

  useEffect(() => {
    const list = listRef.current;
    if (list === null) return undefined;
    // The row changes with the window, and a tab with the count it carries.
    const sizes = new ResizeObserver(readHidden);
    sizes.observe(list);
    for (const tab of list.children) sizes.observe(tab);
    // The active tab can be chosen from elsewhere: a run that ends opens its own.
    const showActive = () => {
      const active = list.querySelector<HTMLElement>('[role="tab"][data-state="active"]');
      active?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' });
    };
    showActive();
    const chosen = new MutationObserver(showActive);
    chosen.observe(list, { subtree: true, attributeFilter: ['data-state'] });
    return () => {
      sizes.disconnect();
      chosen.disconnect();
    };
  }, [readHidden]);

  const scrollTabs = (direction: 1 | -1) => {
    const list = listRef.current;
    if (list === null) return;
    list.scrollBy({ left: direction * Math.max(80, list.clientWidth * 0.7) });
  };
  const overflows = hidden.left || hidden.right;
  return (
    <div className="border-border bg-muted/30 flex h-8 shrink-0 items-stretch border-b">
      <span
        data-testid={`${testIdPrefix}-name`}
        className="text-muted-foreground flex shrink-0 items-center px-2 text-[10px] font-semibold tracking-[0.12em] uppercase"
      >
        {name}
      </span>
      <TabsPrimitive.List
        ref={listRef}
        aria-label={ariaLabel}
        onScroll={readHidden}
        className="flex min-w-0 flex-1 [scrollbar-width:none] items-stretch overflow-x-auto"
      >
        {tabs.map((tab) => (
          <TabsPrimitive.Trigger
            key={tab.value}
            value={tab.value}
            title={tab.title}
            data-testid={`${testIdPrefix}-tab-${tab.value}`}
            onClick={() => onTabClick?.(tab.value)}
            className={cn(
              'relative inline-flex shrink-0 items-center px-3 text-sm font-medium whitespace-nowrap',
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
      {overflows ? (
        <>
          <ScrollTabsButton
            side="left"
            name={name}
            disabled={!hidden.left}
            onClick={() => scrollTabs(-1)}
            testId={`${testIdPrefix}-tabs-earlier`}
          />
          <ScrollTabsButton
            side="right"
            name={name}
            disabled={!hidden.right}
            onClick={() => scrollTabs(1)}
            testId={`${testIdPrefix}-tabs-more`}
          />
        </>
      ) : null}
      {onMaximize === undefined ? null : (
        <button
          type="button"
          data-testid={`${testIdPrefix}-maximize`}
          aria-label={`Give the ${name} bar the whole window`}
          title={`Give the ${name} bar the whole window`}
          onClick={onMaximize}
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
            className="h-3.5 w-3.5"
          >
            <path d="M3 9V3h6M21 9V3h-6M3 15v6h6M21 15v6h-6" />
          </svg>
        </button>
      )}
      {onToggle === undefined ? null : (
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
      )}
    </div>
  );
}
