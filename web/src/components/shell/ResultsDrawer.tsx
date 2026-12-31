import { useMemo } from 'react';
import * as TabsPrimitive from '@radix-ui/react-tabs';
import { cn } from '@/lib/cn';
import { RESULTS_TABS, useLayoutStore, type ResultsTab } from '@/store/layout';
import { usePflowStore } from '@/store/pflow';
import { useViolationReport } from '@/lib/useViolationReport';
import { countByLevel } from '@/lib/messages';
import { useMessagesStore } from '@/store/messages';
import { LazyGrid } from '@/components/data-grid/LazyGrid';
import { LazyMount, LoadingPanel } from '@/components/ui/Lazy';
import { lazyNamed } from '@/lib/lazyNamed';
import type { ResultRoutine } from '@/store/staleResults';
import { DrawerStrip } from './DrawerStrip';
import { StaleResultsNote } from './StaleResultsNote';

const PlotPanelContent = lazyNamed(
  () => import('@/components/plots/PlotPanelContent'),
  'PlotPanelContent',
);
const PflowResults = lazyNamed(() => import('@/components/pflow/PflowPanel'), 'PflowResults');
const EigResults = lazyNamed(() => import('@/components/analyze/AnalyzePanel'), 'EigResults');
const CpfResults = lazyNamed(() => import('@/components/analyze/AnalyzePanel'), 'CpfResults');
const SeResults = lazyNamed(() => import('@/components/analyze/AnalyzePanel'), 'SeResults');
const AnalysisResultsPanel = lazyNamed(
  () => import('@/components/analyses/AnalysisResultsPanel'),
  'AnalysisResultsPanel',
);
const ActivityPanel = lazyNamed(() => import('@/components/shell/ActivityPanel'), 'ActivityPanel');
const MessagesPanel = lazyNamed(
  () => import('@/components/messages/MessagesPanel'),
  'MessagesPanel',
);

const LABELS: Record<ResultsTab, string> = {
  plot: 'Plot',
  pf: 'Power flow',
  eig: 'Eigenvalues',
  cpf: 'CPF',
  se: 'State estimation',
  engines: 'Analyses',
  violations: 'Violations',
  activity: 'Activity',
  messages: 'Messages',
};

function ViolationsCount() {
  const converged = usePflowStore((s) => s.lastSolved?.converged === true);
  return converged ? <ViolationsCountBadge /> : null;
}
function ViolationsCountBadge() {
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

function MessagesCount() {
  const messages = useMessagesStore((s) => s.messages);
  const counts = useMemo(() => countByLevel(messages), [messages]);
  const total = counts.error + counts.warning;
  if (total === 0) return null;
  const errors = counts.error > 0;
  const title = [
    counts.error > 0 ? `${counts.error} error${counts.error === 1 ? '' : 's'}` : null,
    counts.warning > 0 ? `${counts.warning} warning${counts.warning === 1 ? '' : 's'}` : null,
  ]
    .filter((part) => part !== null)
    .join(', ');
  return (
    <span
      data-testid="messages-tab-count"
      data-severity={errors ? 'error' : 'warning'}
      title={title}
      className={cn(
        'ml-1.5 inline-flex min-w-4 items-center justify-center rounded-full px-1',
        'text-[10px] leading-4 font-semibold',
        errors ? 'bg-danger text-danger-foreground' : 'bg-warning text-warning-foreground',
      )}
    >
      {total}
    </span>
  );
}

export interface ResultsDrawerProps {
  className?: string;
  /** The whole-window Results view has no collapse button state of its own. */
  alwaysOpen?: boolean;
}

export function ResultsDrawer({ className, alwaysOpen = false }: ResultsDrawerProps) {
  const storedCollapsed = useLayoutStore((s) => s.resultsCollapsed);
  const collapsed = alwaysOpen ? false : storedCollapsed;
  const activeTab = useLayoutStore((s) => s.activeResultsTab);
  const setActiveTab = useLayoutStore((s) => s.setActiveResultsTab);
  const setCollapsed = useLayoutStore((s) => s.setResultsCollapsed);
  const setResultsViewActive = useLayoutStore((s) => s.setResultsViewActive);
  const showResultsTab = useLayoutStore((s) => s.showResultsTab);

  const select = (next: string) => {
    if (!RESULTS_TABS.includes(next as ResultsTab)) return;
    if (alwaysOpen) setActiveTab(next as ResultsTab);
    else showResultsTab(next as ResultsTab);
  };

  return (
    <TabsPrimitive.Root
      value={activeTab}
      onValueChange={select}
      data-testid="results-drawer"
      data-collapsed={collapsed ? 'true' : 'false'}
      className={cn('flex h-full min-h-0 flex-col', className)}
    >
      <DrawerStrip
        name="Results"
        ariaLabel="Results bar tabs"
        testIdPrefix="results-drawer"
        collapsed={collapsed}
        onToggle={alwaysOpen ? undefined : () => setCollapsed(!storedCollapsed)}
        onMaximize={alwaysOpen ? undefined : () => setResultsViewActive(true)}
        onTabClick={() => {
          if (storedCollapsed && !alwaysOpen) setCollapsed(false);
        }}
        tabs={RESULTS_TABS.map((tab) => ({
          value: tab,
          label: LABELS[tab],
          count:
            tab === 'violations' ? (
              <ViolationsCount />
            ) : tab === 'messages' ? (
              <MessagesCount />
            ) : undefined,
        }))}
      />
      {collapsed ? null : (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
          <ResultContent tab="plot" active={activeTab} testId="plot" routine="tds">
            <PlotPanelContent />
          </ResultContent>
          <ResultContent tab="pf" active={activeTab} testId="pf" routine="pflow" scrolls>
            <PflowResults className="p-3" />
          </ResultContent>
          <ResultContent tab="eig" active={activeTab} testId="eig" routine="eig" scrolls>
            <EigResults className="pt-3" />
          </ResultContent>
          <ResultContent tab="cpf" active={activeTab} testId="cpf" routine="cpf" scrolls>
            <CpfResults className="p-3" />
          </ResultContent>
          <ResultContent tab="se" active={activeTab} testId="se" routine="se" scrolls>
            <SeResults className="pt-3" />
          </ResultContent>
          <ResultContent tab="engines" active={activeTab} testId="engines">
            <AnalysisResultsPanel />
          </ResultContent>
          <TabsPrimitive.Content
            value="violations"
            forceMount
            hidden={activeTab !== 'violations'}
            data-testid="results-drawer-tab-content-violations"
            className="flex min-h-0 flex-1 flex-col"
          >
            <LazyMount when={activeTab === 'violations'} fallback={<LoadingPanel />}>
              <LazyGrid tab="violations" />
            </LazyMount>
          </TabsPrimitive.Content>
          <ResultContent tab="activity" active={activeTab} testId="activity">
            <ActivityPanel />
          </ResultContent>
          <ResultContent tab="messages" active={activeTab} testId="messages">
            <MessagesPanel />
          </ResultContent>
        </div>
      )}
    </TabsPrimitive.Root>
  );
}

function ResultContent({
  tab,
  active,
  testId,
  scrolls = false,
  routine,
  children,
}: {
  tab: ResultsTab;
  active: ResultsTab;
  testId: string;
  /** For a result laid out at its own height, taller than the bar. The others scroll inside. */
  scrolls?: boolean;
  /** The routine the result is of, for the line that says the case has changed since. */
  routine?: ResultRoutine;
  children: React.ReactNode;
}) {
  return (
    <TabsPrimitive.Content
      value={tab}
      forceMount
      hidden={active !== tab}
      data-testid={`results-drawer-tab-content-${testId}`}
      className={cn('flex min-h-0 flex-1 flex-col', scrolls && 'overflow-auto')}
    >
      {routine === undefined || active !== tab ? null : <StaleResultsNote routine={routine} />}
      <LazyMount when={active === tab} fallback={<LoadingPanel />}>
        {children}
      </LazyMount>
    </TabsPrimitive.Content>
  );
}
