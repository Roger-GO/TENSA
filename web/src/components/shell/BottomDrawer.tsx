/** The System bar: the tables of the elements of the open case. */
import * as TabsPrimitive from '@radix-ui/react-tabs';
import { cn } from '@/lib/cn';
import { BOTTOM_DRAWER_TABS, useLayoutStore, type BottomDrawerTab } from '@/store/layout';
import { LazyGrid } from '@/components/data-grid/LazyGrid';
import { DrawerStrip } from './DrawerStrip';

const TAB_LABELS: Record<BottomDrawerTab, string> = {
  buses: 'Buses',
  lines: 'Lines',
  transformers: 'Transformers',
  generators: 'Generators',
  loads: 'Loads',
  shunts: 'Shunts',
  machines: 'Machines',
  exciters: 'Exciters',
  governors: 'Governors',
  others: 'Other models',
};

export interface BottomDrawerProps {
  className?: string;
}

export function BottomDrawer({ className }: BottomDrawerProps) {
  const collapsed = useLayoutStore((s) => s.bottomDrawerCollapsed);
  const activeTab = useLayoutStore((s) => s.activeBottomDrawerTab);
  const setActiveTab = useLayoutStore((s) => s.setActiveBottomDrawerTab);
  const setCollapsed = useLayoutStore((s) => s.setBottomDrawerCollapsed);

  return (
    <TabsPrimitive.Root
      value={activeTab}
      onValueChange={(next) => {
        if (BOTTOM_DRAWER_TABS.includes(next as BottomDrawerTab)) {
          setActiveTab(next as BottomDrawerTab);
          if (collapsed) setCollapsed(false);
        }
      }}
      data-testid="bottom-drawer"
      data-collapsed={collapsed ? 'true' : 'false'}
      className={cn('flex h-full min-h-0 flex-col', className)}
    >
      <DrawerStrip
        name="System"
        ariaLabel="System bar tabs"
        testIdPrefix="bottom-drawer"
        collapsed={collapsed}
        onToggle={() => setCollapsed(!collapsed)}
        onTabClick={() => {
          if (collapsed) setCollapsed(false);
        }}
        tabs={BOTTOM_DRAWER_TABS.map((tab) => ({ value: tab, label: TAB_LABELS[tab] }))}
      />
      {collapsed ? null : (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
          {BOTTOM_DRAWER_TABS.map((tab) => (
            <TabsPrimitive.Content
              key={tab}
              value={tab}
              data-testid={`bottom-drawer-tab-content-${tab}`}
              className="flex min-h-0 flex-1 flex-col"
            >
              <LazyGrid tab={tab} />
            </TabsPrimitive.Content>
          ))}
        </div>
      )}
    </TabsPrimitive.Root>
  );
}
