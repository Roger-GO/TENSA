import { useEffect, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import {
  Tooltip,
  TooltipContent,
  TooltipPortal,
  TooltipProvider,
  TooltipTrigger,
} from '@/components/ui/tooltip';
import { DynamicContentBadge } from './DynamicContentBadge';
import { DynamicFileSelect } from './DynamicFileSelect';
import { AddElementButton } from '@/components/elements/AddElementButton';
import { useCaseStore } from '@/store/case';
import { useSessionStore } from '@/store/session';
import { usePflowStore } from '@/store/pflow';
import { useLayoutStore } from '@/store/layout';
import { useExampleCasesStore } from '@/store/exampleCases';
import { useDeleteSession, useListWorkspaceFiles } from '@/api/queries';
import { cn } from '@/lib/cn';
import { pairedDynamics, useOpenCase } from '@/lib/openCase';
import { baseName } from '@/lib/paths';
import { requestResetRun } from '@/lib/resetRunRequest';
import { useAddComponent } from '@/lib/useAddComponent';
import type { CaseSelection } from '@/store/case';
import type { TopologySummary } from '@/api/types';
import { LazyMount } from '@/components/ui/Lazy';
import { lazyNamed } from '@/lib/lazyNamed';

const ChangeCaseConfirmDialog = lazyNamed(
  () => import('@/components/case/ChangeCaseConfirmDialog'),
  'ChangeCaseConfirmDialog',
  'overlay',
);

/**
 * CaseNav. Left-rail container for case management. Two states:
 *
 * - **No case loaded** (`case.selection === null`): renders the
 *   `WorkspaceFilePicker`. The picker creates a session lazily and
 *   wires the case-load mutation.
 * - **Case loaded** (`case.selection !== null`): renders a summary card
 *   with the case name, how many buses it has, its dynamic data, topology state
 *   badge, a "Change case" button and an "Add element" button. Change case opens
 *   `ChangeCaseConfirmDialog` (R18: this is the appropriate use of a
 *   modal — destructive confirmation). Add element opens the Add element
 *   panel; while nothing can be added, it is greyed out and the card says
 *   why under it. After Save system as wrote a copy, the card says which
 *   file is still being edited and has a button that opens the copy; and
 *   whenever another case is opened the card is scrolled back into view,
 *   since the row that opened it may be far down the list under it.
 *
 * "Change case" is disabled while `pflow.isRunning === true` (avoids
 * tearing down a session mid-RPC). A tooltip explains the disabled
 * cause.
 */

interface SummaryCardProps {
  selection: CaseSelection;
  topology: TopologySummary | null;
  pflowRunning: boolean;
  onChangeCase: () => void;
}

function SummaryCard({ selection, topology, pflowRunning, onChangeCase }: SummaryCardProps) {
  const stateLabel = topology?.state ?? 'pre-setup';
  // Phase-1 polish: bump the non-committed badge contrast — the previous
  // bg-muted / muted-foreground combo washed out against the rail. Use
  // warning-toned tints for pre-setup so the state actually catches the
  // eye, and keep the success tint for committed. The dot adds a
  // pre-attentive cue so the badge reads as a status, not a tag.
  const isCommitted = stateLabel === 'committed';
  const stateBadgeClass = isCommitted
    ? 'bg-success/15 text-foreground border-success/40'
    : 'bg-warning/20 text-foreground border-warning/50';
  const stateDotClass = isCommitted ? 'bg-success' : 'bg-warning';

  // Outline button reads as a real secondary action, not a footnote.
  const changeCaseButton = (
    <Button
      type="button"
      variant="outline"
      size="sm"
      disabled={pflowRunning}
      onClick={onChangeCase}
      aria-describedby={pflowRunning ? 'change-case-disabled-reason' : undefined}
      className="self-start text-xs"
    >
      {selection.blank ? 'Discard system' : 'Change case'}
    </Button>
  );

  // Why nothing can be added now (a run has locked the system, say), or null.
  const { blockedReason: addBlockedReason, lockedByRun } = useAddComponent();

  const isBlank = selection.blank === true;
  const openName = isBlank || !selection.primaryPath ? null : baseName(selection.primaryPath);
  // The copy Save system as wrote, while this is still the case it was made of.
  const savedCopy = useCaseStore((s) => s.savedCopy);
  const { openCase, isPending: opening } = useOpenCase();
  const filesQuery = useListWorkspaceFiles();
  // A case opened from a row far down the Project tab leaves this card, which
  // is the one place that names the loaded case, scrolled out of view.
  const header = useRef<HTMLDivElement>(null);
  useEffect(() => {
    header.current?.scrollIntoView?.({ block: 'nearest' });
  }, [selection.primaryPath, isBlank]);
  return (
    <div className={cn('flex flex-col gap-3 p-3')}>
      <div ref={header} className="flex flex-col gap-1.5">
        <p className="text-muted-foreground text-[10px] font-semibold tracking-wider uppercase">
          {isBlank ? 'New system' : 'Loaded case'}
        </p>
        <p
          className="text-foreground truncate font-mono text-sm font-medium"
          data-testid="case-nav-loaded-name"
        >
          {isBlank ? 'Blank system' : (openName ?? '')}
        </p>
        {/* How big it is, as the example cases say before it is opened: the buses are the
            count a first look at a case wants (the generators are counted twice once a case has
            machines, a static one and a dynamic one, so they are left out). */}
        {topology !== null && !isBlank ? (
          <p className="text-muted-foreground text-xs" data-testid="case-nav-loaded-size">
            {topology.buses.length} {topology.buses.length === 1 ? 'bus' : 'buses'}
          </p>
        ) : null}
        {savedCopy !== null ? (
          <div
            role="status"
            data-testid="case-nav-saved-copy"
            className="border-border bg-muted/30 flex flex-col items-start gap-1.5 rounded-[var(--radius-sm)] border p-2"
          >
            <p className="text-foreground text-[11px] leading-snug">
              A copy was saved as <span className="font-mono">{baseName(savedCopy)}</span>. You are
              still editing{' '}
              {openName === null ? (
                'the system you built here'
              ) : (
                <span className="font-mono">{openName}</span>
              )}
              .
            </p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={opening}
              onClick={() =>
                openCase(
                  savedCopy,
                  pairedDynamics(
                    savedCopy,
                    (filesQuery.data?.files ?? []).map((f) => f.name),
                  ),
                )
              }
              data-testid="case-nav-open-saved-copy"
              className="h-6 max-w-full px-2 text-[11px]"
            >
              <span className="truncate">Open {baseName(savedCopy)}</span>
            </Button>
          </div>
        ) : null}
        {selection.addfiles.length > 1 ? (
          <div className="flex flex-col gap-0.5">
            <p className="text-muted-foreground text-xs">Dynamic data</p>
            <ul className="text-foreground flex flex-col gap-0.5 font-mono text-xs">
              {selection.addfiles.map((p) => (
                <li key={p} className="truncate">
                  {baseName(p)}
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <DynamicFileSelect selection={selection} disabled={pflowRunning} />
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <span
          className={cn(
            'inline-flex items-center gap-1.5 rounded-[var(--radius-sm)] border px-2 py-0.5',
            'font-mono text-xs',
            stateBadgeClass,
          )}
        >
          <span aria-hidden className={cn('h-1.5 w-1.5 rounded-full', stateDotClass)} />
          {stateLabel}
        </span>
        {/* R18: does the case carry dynamic-model data (TDS/EIG enabler)? */}
        <DynamicContentBadge />
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {pflowRunning ? (
          <TooltipProvider delayDuration={150}>
            <Tooltip>
              <TooltipTrigger asChild>
                {/* Wrap the disabled button in a span so hover/focus still
                    reaches the trigger — disabled buttons don't fire pointer
                    events, but the wrapping span does. */}
                <span tabIndex={0} className="block">
                  {changeCaseButton}
                </span>
              </TooltipTrigger>
              <TooltipPortal>
                <TooltipContent id="change-case-disabled-reason">
                  Wait for power flow to finish.
                </TooltipContent>
              </TooltipPortal>
            </Tooltip>
          </TooltipProvider>
        ) : (
          changeCaseButton
        )}
        <AddElementButton blockedReason={addBlockedReason} describedBy="add-element-blocked" />
      </div>
      {addBlockedReason !== null ? (
        <div className="flex flex-col items-start gap-1.5">
          <p
            id="add-element-blocked"
            data-testid="add-element-blocked"
            className="text-muted-foreground text-[11px] leading-snug"
          >
            {addBlockedReason}
          </p>
          {/* The way out of a run's lock, where the lock is said. */}
          {lockedByRun ? (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void requestResetRun()}
              data-testid="case-nav-reset-run"
              className="h-6 px-2 text-[11px]"
            >
              Reset run
            </Button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

export interface CaseNavProps {
  className?: string;
}

export function CaseNav({ className }: CaseNavProps) {
  const selection = useCaseStore((s) => s.selection);
  const loadingPath = useCaseStore((s) => s.loadingPath);
  const topology = useCaseStore((s) => s.topology);
  const clearCase = useCaseStore((s) => s.clearCase);
  const sessionId = useSessionStore((s) => s.sessionId);
  const pflowRunning = usePflowStore((s) => s.isRunning);
  const clearPflow = usePflowStore((s) => s.clearPflow);
  const showLeftSidebarTab = useLayoutStore((s) => s.showLeftSidebarTab);
  const openExampleCases = useExampleCasesStore((s) => s.openDialog);

  const deleteSession = useDeleteSession();

  const [confirmOpen, setConfirmOpen] = useState<boolean>(false);

  const isConfirming = deleteSession.isPending;

  // v0.2 polish Unit 1 — session re-creation after DELETE is owned by the
  // App-level ``useSessionRecovery`` driver (single source of truth for
  // ``useCreateSession``). CaseNav previously called ``createSession.mutate``
  // here too, racing the picker's own ``useEnsureSession`` instance — both
  // would fire ``POST /sessions`` and only one ``setSessionId`` won. The
  // picker would then render against the loser and the next Load click
  // would 404. Now CaseNav just clears state + deletes the session; the
  // App-level driver notices ``sessionId === null`` and mints a fresh one.
  const onConfirmChangeCase = () => {
    const proceed = () => {
      // Clear the case + pflow slices regardless of DELETE outcome — the
      // user has chosen to discard, and the session_id may already be
      // dead (404). The store cascade in store/index.ts also fires off
      // the session clear when sessionId transitions to null.
      clearCase();
      clearPflow();
      // Close the dialog. The App-level useSessionRecovery driver will
      // notice ``sessionId === null`` and fire a fresh ``POST /sessions``
      // automatically.
      setConfirmOpen(false);
    };

    if (sessionId) {
      deleteSession.mutate(sessionId, {
        onSuccess: () => {
          proceed();
        },
        onError: () => {
          // Session was probably already gone (404). Continue anyway —
          // the user wanted to discard.
          proceed();
        },
      });
    } else {
      proceed();
    }
  };

  return (
    <div className={cn('flex h-full min-h-0 flex-col', className)}>
      {selection === null ? (
        // v3 LeftSidebar mounts SavedCasesList in a sibling section, so
        // the full WorkspaceFilePicker UI here would duplicate the file
        // list. Render a brief inline hint instead — the user finds the
        // canonical loader in the Saved Cases section below, the palette that
        // starts a blank system on the sidebar's other tab, and the dialog of
        // example cases to add; the hint has a button for each of the last two.
        <div
          data-testid="case-nav-empty"
          aria-busy={loadingPath !== null ? 'true' : undefined}
          className="text-muted-foreground p-3 text-xs"
        >
          {loadingPath !== null ? (
            <>
              Loading <span className="text-foreground font-mono font-medium">{loadingPath}</span>…
              The first load of a case can take a while.
            </>
          ) : (
            <>
              <p>
                No case loaded. Pick a file from <span className="font-medium">Saved cases</span>{' '}
                below, drop a case file anywhere in this window, start a system of your own with{' '}
                <span className="font-medium">New system</span> or a component from the{' '}
                <button
                  type="button"
                  onClick={() => showLeftSidebarTab('components')}
                  data-testid="case-nav-open-components"
                  className={cn(
                    'text-foreground underline underline-offset-2',
                    'hover:text-primary focus-visible:outline-none',
                    'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)]',
                    'rounded-[var(--radius-sm)]',
                  )}
                >
                  Components tab
                </button>
                , or look through the{' '}
                <button
                  type="button"
                  onClick={openExampleCases}
                  data-testid="case-nav-open-examples"
                  className={cn(
                    'text-foreground underline underline-offset-2',
                    'hover:text-primary focus-visible:outline-none',
                    'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)]',
                    'rounded-[var(--radius-sm)]',
                  )}
                >
                  example cases
                </button>
                .
              </p>
            </>
          )}
        </div>
      ) : (
        <SummaryCard
          selection={selection}
          topology={topology}
          pflowRunning={pflowRunning}
          onChangeCase={() => setConfirmOpen(true)}
        />
      )}

      <LazyMount when={confirmOpen} onLoadFailed={() => setConfirmOpen(false)}>
        <ChangeCaseConfirmDialog
          open={confirmOpen}
          onCancel={() => {
            if (!isConfirming) setConfirmOpen(false);
          }}
          onConfirm={onConfirmChangeCase}
          isConfirming={isConfirming}
        />
      </LazyMount>
    </div>
  );
}
