import { useEffect, useLayoutEffect, useRef } from 'react';
import type { ReactNode } from 'react';
import * as TabsPrimitive from '@radix-ui/react-tabs';
import { cn } from '@/lib/cn';
import { useCaseStore } from '@/store/case';
import { useSldStore } from '@/store/sld';
import { RIGHT_SIDEBAR_TABS, useLayoutStore, type RightSidebarTab } from '@/store/layout';
import { LazyMount, LoadingPanel } from '@/components/ui/Lazy';
import { lazyNamed } from '@/lib/lazyNamed';

const AnalysisPanel = lazyNamed(
  () => import('@/components/analyses/AnalysisPanel'),
  'AnalysisPanel',
);
const RightInspector = lazyNamed(
  () => import('@/components/inspector/RightInspector'),
  'RightInspector',
);

const LABELS: Record<RightSidebarTab, string> = { analysis: 'Analysis', properties: 'Properties' };
const TITLES: Record<RightSidebarTab, string> = {
  analysis: 'Choose the analysis and the engines, then run it',
  properties: 'The properties of the selected element or draft',
};

export interface RightSidebarProps {
  className?: string;
  rightInspector?: ReactNode;
}

/** Analysis setup and Properties, with both panels kept alive after first use. */
export function RightSidebar({ className, rightInspector }: RightSidebarProps) {
  const tab = useLayoutStore((s) => s.rightSidebarTab);
  const setTab = useLayoutStore((s) => s.setRightSidebarTab);
  const selectedElement = useCaseStore((s) => s.selectedElement);
  const selectedNodeId = useSldStore((s) => s.selectedNodeId);
  const hasSelection = selectedElement !== null || selectedNodeId !== null;

  const rootRef = useRef<HTMLDivElement>(null);
  const tabListRef = useRef<HTMLDivElement>(null);
  const byTabStripRef = useRef(false);
  const hadSelectionRef = useRef(false);
  const returnTabRef = useRef<RightSidebarTab>('analysis');

  useEffect(() => {
    const hadSelection = hadSelectionRef.current;
    if (hasSelection && !hadSelection) {
      returnTabRef.current = useLayoutStore.getState().rightSidebarTab;
      useLayoutStore.getState().showRightSidebarTab('properties');
    } else if (!hasSelection && hadSelection) {
      useLayoutStore.getState().showRightSidebarTab(returnTabRef.current);
    }
    hadSelectionRef.current = hasSelection;
  }, [hasSelection]);

  useLayoutEffect(() => {
    const byTabStrip = byTabStripRef.current;
    byTabStripRef.current = false;
    if (byTabStrip) return;
    const held = document.activeElement;
    if (held === null || rootRef.current?.contains(held) !== true) return;
    if (held.closest('[hidden]') === null) return;
    tabListRef.current?.querySelector<HTMLElement>('[aria-selected="true"]')?.focus();
  }, [tab]);

  return (
    <TabsPrimitive.Root
      ref={rootRef}
      value={tab}
      onValueChange={(next) => {
        if (next !== 'analysis' && next !== 'properties') return;
        byTabStripRef.current = true;
        setTab(next);
      }}
      data-testid="right-sidebar"
      className={cn('bg-background flex h-full min-h-0 flex-col', className)}
    >
      <TabsPrimitive.List
        ref={tabListRef}
        aria-label="Right sidebar tabs"
        className="border-border bg-muted/30 flex h-8 shrink-0 items-stretch border-b"
      >
        {RIGHT_SIDEBAR_TABS.map((value) => (
          <TabsPrimitive.Trigger
            key={value}
            value={value}
            title={TITLES[value]}
            data-testid={`right-sidebar-tab-${value}`}
            className={cn(
              'relative inline-flex min-w-0 flex-auto items-center justify-center px-2',
              'text-sm font-medium whitespace-nowrap',
              'text-muted-foreground hover:text-foreground',
              'border-r-border border-r last:border-r-0',
              'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none focus-visible:ring-inset',
              'data-[state=active]:bg-background data-[state=active]:text-foreground',
              'data-[state=active]:shadow-[inset_0_2px_0_0_var(--color-primary)]',
            )}
          >
            {LABELS[value]}
          </TabsPrimitive.Trigger>
        ))}
      </TabsPrimitive.List>
      <TabsPrimitive.Content
        value="analysis"
        forceMount
        hidden={tab !== 'analysis'}
        data-testid="right-sidebar-tab-content-analysis"
        className="min-h-0 flex-1 overflow-y-auto"
      >
        <LazyMount when={tab === 'analysis'} fallback={<LoadingPanel />}>
          <AnalysisPanel />
        </LazyMount>
      </TabsPrimitive.Content>
      <TabsPrimitive.Content
        value="properties"
        forceMount
        hidden={tab !== 'properties'}
        data-testid="right-sidebar-tab-content-properties"
        className="min-h-0 flex-1 overflow-y-auto"
      >
        <LazyMount when={tab === 'properties'} fallback={<LoadingPanel />}>
          {rightInspector ?? <RightInspector />}
        </LazyMount>
      </TabsPrimitive.Content>
    </TabsPrimitive.Root>
  );
}
