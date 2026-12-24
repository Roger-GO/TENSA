import { useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { cn } from '@/lib/cn';
import { RunFooter } from '@/components/analyses/RunFooter';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/Input';
import {
  Tooltip,
  TooltipContent,
  TooltipPortal,
  TooltipProvider,
  TooltipTrigger,
} from '@/components/ui/tooltip';
import { TdsConfigPanel } from '@/components/tds/TdsConfigPanel';
import { AnalyzeSubModePicker } from './AnalyzeSubModePicker';
import { CPFCurveChart } from './CPFCurveChart';
import { CpfConfigPanel, type CpfRunHandle } from './CpfConfigPanel';
import { CpfGeneratorPanel } from './CpfGeneratorPanel';
import { CpfQLimitsSwitch } from './CpfQLimitsSwitch';
import { CpfQvCurvePanel } from './CpfQvCurvePanel';
import { CpfStepLimitNote } from './CpfStepLimitNote';
import { RunReadinessNote } from './RunReadinessNote';
import { EigSweepResults, EigSweepSetup } from './EigSweepPanel';
import { EIGScatter } from './EIGScatter';
import { EIGParticipationTable } from './EIGParticipationTable';
import { EIGDampingChart } from './EIGDampingChart';
import { SEResidualChart } from './SEResidualChart';
import { useAnalyzeStore } from '@/store/analyze';
import type { SeRunOptionsSnapshot } from '@/store/analyze';
import { useUiStore } from '@/store/ui';
import {
  useCpfRun,
  useCurrentTopology,
  useEigRun,
  useSeGenerateMeasurements,
  useSeRun,
} from '@/api/queries';
import type { SeRunVars } from '@/api/queries';
import type { EigResult, SeResult } from '@/api/types';
import { formatSignificant } from '@/lib/series';
import { directionRows } from '@/lib/cpfOptions';
import { useSessionStore } from '@/store/session';
import { useCaseStore } from '@/store/case';
import { usePflowStore } from '@/store/pflow';
import { runReadinessNow, useRunReadiness, type RunRoutine } from '@/lib/useRunReadiness';
import { useRequestedRun } from '@/lib/useRequestedRun';
import { EIG_THEN_RELOAD, reloadAfterEigNote } from '@/lib/runLock';
import { useReloadDiscardsEdits } from '@/lib/useResetRunAction';
import { ProblemDetailsError } from '@/api/client';
import { ProblemDetailsErrorSurface } from '@/components/error/ProblemDetailsErrorSurface';
import type { RecoveryDescriptor } from '@/lib/recovery';

/**
 * AnalyzePanel — Unit 6's new right-dock tab. Hosts a sub-mode picker
 * (PF / TDS / EIG) plus the per-routine result view (per KTD-6).
 *
 * Each routine is split into its setup and its results. The sub-mode wrappers
 * keep the setup above the results until the shell places them separately.
 */

export interface AnalyzePanelProps {
  className?: string;
}

export function AnalyzePanel({ className }: AnalyzePanelProps) {
  const subMode = useAnalyzeStore((s) => s.subMode);

  return (
    <section
      data-testid="analyze-panel"
      aria-label="Analyze panel"
      className={cn('flex h-full min-h-0 flex-col', className)}
    >
      <header className="border-border flex items-center justify-between border-b p-2">
        <h2 className="text-foreground text-sm font-semibold">Analyze</h2>
        <AnalyzeSubModePicker />
      </header>

      <div className="flex min-h-0 flex-1 flex-col overflow-auto">
        {subMode === 'pflow' ? <AnalyzePflowSubMode /> : null}
        {subMode === 'tds' ? <TdsConfigPanel /> : null}
        {subMode === 'eig' ? <AnalyzeEigSubMode /> : null}
        {subMode === 'cpf' ? <AnalyzeCpfSubMode /> : null}
        {subMode === 'se' ? <AnalyzeSeSubMode /> : null}
      </div>
    </section>
  );
}

/**
 * AnalyzeRunButton — small wrapper around the per-routine run button so
 * EIG / CPF / SE share the same "Run-readiness hook + tooltip on
 * disabled" surface. Each sub-mode passes its own label, mutation
 * pending state, click handler, and routine id; the wrapper handles
 * the disabled merge (readiness + pending) and the tooltip wrap.
 */
export function AnalyzeRunButton({
  routine,
  label,
  pendingLabel,
  isPending,
  onClick,
  testId,
  disabledOverride,
  hint,
}: {
  routine: RunRoutine;
  label: string;
  pendingLabel: string;
  isPending: boolean;
  onClick: () => void;
  testId: string;
  /** What a press leaves behind, for a routine whose run changes later runs. */
  hint?: string;
  /** Sub-mode-specific extra disabled gate. */
  disabledOverride?: boolean;
}) {
  const readiness = useRunReadiness(routine);
  const disabled = !readiness.ready || isPending || disabledOverride === true;

  const button = (
    <Button
      type="button"
      variant="primary"
      size="sm"
      disabled={disabled}
      onClick={onClick}
      data-testid={testId}
      aria-describedby={
        readiness.disabledReason !== null && !isPending ? `${testId}-hint` : undefined
      }
      aria-description={hint}
    >
      {isPending ? pendingLabel : label}
    </Button>
  );

  if (readiness.disabledReason !== null && !isPending) {
    return (
      <TooltipProvider delayDuration={150}>
        <Tooltip>
          <TooltipTrigger asChild>
            <span tabIndex={0} className="inline-block">
              {button}
            </span>
          </TooltipTrigger>
          <TooltipPortal>
            <TooltipContent data-testid={`${testId}-disabled-reason`}>
              {readiness.disabledReason}
            </TooltipContent>
          </TooltipPortal>
        </Tooltip>
      </TooltipProvider>
    );
  }
  if (hint !== undefined && !disabled) {
    return (
      <TooltipProvider delayDuration={150}>
        <Tooltip>
          <TooltipTrigger asChild>{button}</TooltipTrigger>
          <TooltipPortal>
            <TooltipContent data-testid={`${testId}-press-hint`} className="max-w-xs">
              {hint}
            </TooltipContent>
          </TooltipPortal>
        </Tooltip>
      </TooltipProvider>
    );
  }
  return button;
}

/** The Generate Measurements button and its pre-click disabled reason. */
function SeGenerateButton({
  disabled,
  isPending,
  hasMeasurements,
  onClick,
  disabledReason,
}: {
  disabled: boolean;
  isPending: boolean;
  hasMeasurements: boolean;
  onClick: () => void;
  disabledReason: string | null;
}) {
  const button = (
    <Button
      type="button"
      variant={hasMeasurements ? 'outline' : 'primary'}
      size="sm"
      disabled={disabled}
      onClick={onClick}
      data-testid="analyze-se-generate-measurements"
      aria-describedby={disabledReason !== null ? 'analyze-se-run-hint' : undefined}
    >
      {isPending
        ? 'Generating…'
        : hasMeasurements
          ? 'Re-generate Measurements'
          : 'Generate Measurements'}
    </Button>
  );

  if (disabledReason === null) return button;

  return (
    <TooltipProvider delayDuration={150}>
      <Tooltip>
        <TooltipTrigger asChild>
          <span tabIndex={0} aria-disabled="true" className="inline-block">
            {button}
          </span>
        </TooltipTrigger>
        <TooltipPortal>
          <TooltipContent data-testid="analyze-se-generate-measurements-disabled-reason">
            {disabledReason}
          </TooltipContent>
        </TooltipPortal>
      </Tooltip>
    </TooltipProvider>
  );
}

/** The per-routine error surface for EIG / CPF / SE. */
export function AnalyzeRoutineError({
  routine,
  error,
  testIdPrefix,
}: {
  routine: RunRoutine;
  error: Error | null;
  testIdPrefix?: string;
}) {
  if (error === null) return null;

  const prefix = testIdPrefix ?? routine;
  const isPrerequisite = error instanceof ProblemDetailsError && error.status === 409;

  if (isPrerequisite) {
    const recovery: RecoveryDescriptor = error.recovery ?? {
      kind: 'run-pflow',
      label: 'Run power flow',
    };
    return (
      <ProblemDetailsErrorSurface
        variant="banner"
        tone="warning"
        testId={`${prefix}-prerequisite-error`}
        hideRawDisclosure
        error={{
          title: error.detail ?? 'Run the power flow first.',
          recovery,
        }}
      />
    );
  }

  const detail =
    error instanceof ProblemDetailsError ? (error.detail ?? error.title) : error.message;
  const recovery = error instanceof ProblemDetailsError ? error.recovery : null;
  return (
    <ProblemDetailsErrorSurface
      variant="banner"
      tone="danger"
      testId={`${prefix}-error`}
      hideRawDisclosure
      error={{ title: detail, recovery }}
    />
  );
}

function AnalyzePflowSubMode() {
  const lastRun = usePflowStore((s) => s.lastRun);
  return (
    <div
      data-testid="analyze-sub-mode-pflow-content"
      className="text-muted-foreground flex flex-col gap-2 p-3 text-xs"
    >
      <p>
        Power flow results show in the Results bar, and for the selected element in the Properties
        tab. Run PF in the Analysis tab solves the power flow again.
      </p>
      {lastRun !== null ? (
        <div className="border-border bg-muted/20 rounded border p-2 font-mono">
          <div>converged: {String(lastRun.converged)}</div>
          <div>iterations: {lastRun.iterations}</div>
          <div>mismatch: {lastRun.mismatch.toExponential(3)}</div>
        </div>
      ) : (
        <p className="italic">No PF result yet on this session.</p>
      )}
    </div>
  );
}

/** The EIG run control, readiness and error, and the form of a sweep, without any result view. */
export function EigSetup({ className }: { className?: string }) {
  const sessionId = useSessionStore((s) => s.sessionId);
  const casePath = useCaseStore((s) => s.selection?.primaryPath ?? null);
  const eigRun = useEigRun();

  const onRun = () => {
    if (!sessionId) return;
    const loadModel = useUiStore.getState().tdsLoadModel;
    eigRun.mutate(loadModel === null ? sessionId : { sessionId, loadModel });
  };
  useRequestedRun(['eig'], () => {
    if (!eigRun.isPending && runReadinessNow('eig').ready) onRun();
  });

  return (
    <div data-testid="eig-setup" className={cn('flex min-w-0 flex-col gap-3 p-3', className)}>
      <RunFooter>
        <div className="flex flex-wrap items-center gap-2">
          <AnalyzeRunButton
            routine="eig"
            label="Run EIG"
            pendingLabel="Running EIG…"
            isPending={eigRun.isPending}
            onClick={onRun}
            testId="analyze-run-eig"
            hint={EIG_THEN_RELOAD}
          />
        </div>
        <RunReadinessNote routine="eig" testId="analyze-run-eig" />
      </RunFooter>
      <AnalyzeRoutineError routine="eig" error={eigRun.error} />
      <EigSweepSetup key={casePath ?? 'no-case'} />
    </div>
  );
}

/** The EIG result notices, charts, participation table and sweep. */
export function EigResults({ className }: { className?: string }) {
  const lastPf = usePflowStore((s) => s.lastRun);
  const eigResult = useAnalyzeStore((s) => s.eigResult);
  const reloadDiscardsEdits = useReloadDiscardsEdits();

  useEffect(() => {
    if (lastPf === null && eigResult !== null) {
      useAnalyzeStore.getState().clearEigResult();
    }
  }, [lastPf, eigResult]);

  const eigDynamics =
    eigResult === null
      ? null
      : (eigResult as EigResult & { notes?: string[]; load_model?: string | null });

  return (
    <div
      data-testid="eig-results"
      className={cn('flex min-w-0 flex-col gap-3 p-3 pt-0', className)}
    >
      {eigResult !== null && eigResult.tds_initialized ? (
        <span
          role="status"
          data-testid="eig-info-tds-initialized"
          className={cn(
            'border-warning/40 bg-warning/10 text-foreground',
            'self-start rounded border px-2 py-1 text-[10px] leading-snug',
          )}
        >
          Running EIG initialised the dynamic state. To run power flow again, reload the case first
          (Reload case, beside Run PF in the Analysis tab).{' '}
          {reloadAfterEigNote(reloadDiscardsEdits)}
        </span>
      ) : null}

      {eigDynamics !== null &&
      ((eigDynamics.notes ?? []).length > 0 || (eigDynamics.load_model ?? null) !== null) ? (
        <div data-testid="eig-result-notes" className="flex flex-col gap-1">
          {(eigDynamics.load_model ?? null) !== null ? (
            <span
              data-testid="eig-result-load-model"
              className="text-muted-foreground text-[10px] leading-snug"
            >
              Load model: {eigDynamics.load_model}
            </span>
          ) : null}
          {(eigDynamics.notes ?? []).map((note, i) => (
            <span
              key={i}
              data-testid={`eig-result-note-${i}`}
              className="text-muted-foreground text-[10px] leading-snug"
            >
              {note}
            </span>
          ))}
        </div>
      ) : null}

      <EIGScatter className="min-h-[260px] flex-shrink-0" />
      <EIGParticipationTable className="min-h-[140px] flex-shrink-0" />
      <EIGDampingChart className="min-h-[140px] flex-shrink-0" />
      <EigSweepResults className="flex-shrink-0" />
    </div>
  );
}

export function AnalyzeEigSubMode() {
  return (
    <div className="flex flex-col">
      <EigSetup />
      <EigResults />
    </div>
  );
}

/** CPF home: the nose and QV variants share one setup/results split. */
export function AnalyzeCpfSubMode() {
  return (
    <div className="flex flex-col gap-3 p-3">
      <CpfSubModePicker />
      <CpfSetup runStatus={<CpfSummary />} />
      <CpfResults showSummary={false} />
    </div>
  );
}

/** Segmented control swapping the CPF nose / QV flow. */
export function CpfSubModePicker({ className }: { className?: string }) {
  const activeCpfSubMode = useAnalyzeStore((s) => s.activeCpfSubMode);
  const setActiveCpfSubMode = useAnalyzeStore((s) => s.setActiveCpfSubMode);
  const options: ReadonlyArray<{ value: 'nose' | 'qv'; label: string; hint: string }> = [
    {
      value: 'nose',
      label: 'Nose curve',
      hint: 'PV-curve sweep: loads, generation or a custom direction',
    },
    { value: 'qv', label: 'QV curve', hint: 'Single-bus reactive-margin curve' },
  ];
  return (
    <div
      role="radiogroup"
      aria-label="CPF sub-mode"
      data-testid="cpf-sub-mode-picker"
      className={cn(
        'inline-flex self-start overflow-hidden rounded-[var(--radius-md)]',
        'border-border border text-xs',
        className,
      )}
    >
      {options.map((opt, idx) => {
        const isActive = activeCpfSubMode === opt.value;
        return (
          <button
            key={opt.value}
            type="button"
            role="radio"
            aria-checked={isActive}
            data-testid={`cpf-sub-mode-${opt.value}`}
            title={opt.hint}
            onClick={() => setActiveCpfSubMode(opt.value)}
            className={cn(
              'px-3 py-1 transition-colors',
              idx > 0 && 'border-border border-l',
              isActive
                ? 'bg-primary/15 text-foreground'
                : 'text-muted-foreground hover:text-foreground',
              'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
            )}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}

/** The CPF options, Run button, readiness and error for the active variant. */
export function CpfSetup({
  className,
  runStatus = null,
}: {
  className?: string;
  /** The combined sub-mode keeps the summary beside the Run button. */
  runStatus?: ReactNode;
}) {
  const activeCpfSubMode = useAnalyzeStore((s) => s.activeCpfSubMode);
  const sessionId = useSessionStore((s) => s.sessionId);
  const lastPf = usePflowStore((s) => s.lastRun);
  const cpfRun = useCpfRun();
  const readiness = useRunReadiness('cpf');
  const topology = useCurrentTopology();
  const devices = useMemo(() => directionRows(topology, lastPf), [topology, lastPf]);
  const casePath = useCaseStore((s) => s.selection?.primaryPath ?? null);
  const cpfResult = useAnalyzeStore((s) => s.cpfResult);

  const [pfAtRun, setPfAtRun] = useState(lastPf);
  const refused = cpfRun.error instanceof ProblemDetailsError && cpfRun.error.status === 409;
  const cpfError = refused && lastPf !== pfAtRun ? null : cpfRun.error;

  const form = useRef<CpfRunHandle | null>(null);
  useRequestedRun(['cpf'], () => {
    if (!cpfRun.isPending && runReadinessNow('cpf').ready) form.current?.run();
  });

  if (activeCpfSubMode === 'qv') {
    return (
      <div data-testid="cpf-setup" className={cn('min-w-0', className)}>
        <CpfQvCurvePanel />
      </div>
    );
  }

  return (
    <div data-testid="cpf-setup" className={cn('flex min-w-0 flex-col gap-3', className)}>
      <CpfConfigPanel
        key={casePath ?? 'no-case'}
        handle={form}
        runLabel={cpfRun.isPending ? 'Running CPF…' : 'Run CPF'}
        runButtonTestId="analyze-run-cpf"
        runNote={<RunReadinessNote routine="cpf" testId="analyze-run-cpf" />}
        renderRunButton={({ onClick, disabled }) => (
          <AnalyzeRunButton
            routine="cpf"
            label="Run CPF"
            pendingLabel="Running CPF…"
            isPending={cpfRun.isPending}
            onClick={onClick}
            testId="analyze-run-cpf"
            disabledOverride={disabled}
          />
        )}
        runStatus={runStatus}
        renderRunFollowUp={({ runWithMaxSteps }) => (
          <CpfStepLimitNote
            result={cpfResult}
            onRunAgain={runWithMaxSteps}
            disabled={!readiness.ready || cpfRun.isPending}
          />
        )}
        loads={devices.loads}
        generators={devices.generators}
        limitsSwitch={
          <CpfQLimitsSwitch
            idPrefix="cpf-config"
            thenRun={{
              label: 'Run CPF (runs the power flow with Q limits first)',
              run: () => form.current?.run(),
            }}
          />
        }
        onRun={(overrides) => {
          if (!sessionId) return;
          setPfAtRun(lastPf);
          cpfRun.mutate({ sessionId, ...overrides });
        }}
      />
      <AnalyzeRoutineError routine="cpf" error={cpfError} />
    </div>
  );
}

/** The one-line outcome of the last CPF run. */
function CpfSummary() {
  const cpfResult = useAnalyzeStore((s) => s.cpfResult);
  if (cpfResult === null) return null;
  return (
    <span data-testid="cpf-summary" role="status" className="text-muted-foreground text-xs">
      {cpfResult.mode === 'qv' ? 'QV-curve' : 'PV-curve'}: {cpfResult.lambdas.length} steps, max{' '}
      {cpfResult.mode === 'qv' ? 'Q' : 'lambda'} = {cpfResult.max_lam.toFixed(4)}
    </span>
  );
}

/** The summary and curves of the last CPF run, nose or QV, without its Run button. */
export function CpfResults({
  className,
  showSummary = true,
}: {
  className?: string;
  showSummary?: boolean;
}) {
  const lastPf = usePflowStore((s) => s.lastRun);
  const cpfResult = useAnalyzeStore((s) => s.cpfResult);

  useEffect(() => {
    if (lastPf === null && cpfResult !== null) {
      useAnalyzeStore.getState().clearCpfResult();
    }
  }, [lastPf, cpfResult]);

  return (
    <div data-testid="cpf-results" className={cn('flex min-w-0 flex-col gap-3', className)}>
      {showSummary ? <CpfSummary /> : null}
      <CPFCurveChart className="min-h-[300px] flex-shrink-0" />
      <CpfGeneratorPanel className="flex-shrink-0" />
    </div>
  );
}

/** Validate the optional SE noise seed text input. */
function validateSeNoiseSeed(text: string): string | null {
  const trimmed = text.trim();
  if (trimmed.length === 0) return null;
  if (!/^\+?\d+$/.test(trimmed)) {
    return 'Enter a non-negative whole number (integer) seed, or leave blank.';
  }
  if (!Number.isSafeInteger(Number(trimmed))) {
    return 'Seed is too large. Use a smaller integer.';
  }
  return null;
}

/** Validate the optional SE tolerance text input. */
function validateSeTol(text: string): string | null {
  const trimmed = text.trim();
  if (trimmed.length === 0) return null;
  const value = Number(trimmed);
  if (!Number.isFinite(value) || value <= 0) {
    return 'Enter a tolerance above 0, or leave blank.';
  }
  return null;
}

/** Validate the optional SE iteration-limit text input. */
function validateSeMaxIter(text: string): string | null {
  const trimmed = text.trim();
  if (trimmed.length === 0) return null;
  if (!/^\+?\d+$/.test(trimmed) || Number(trimmed) < 1 || !Number.isSafeInteger(Number(trimmed))) {
    return 'Enter a whole number of at least 1, or leave blank.';
  }
  return null;
}

type SeRunOptions = Omit<SeRunVars, 'sessionId'>;

function seRunOptionsOf(
  algorithm: 'wls' | 'lav',
  tolText: string,
  maxIterText: string,
  runNoiseSeedText: string,
): SeRunOptions | null {
  if (
    validateSeTol(tolText) !== null ||
    validateSeMaxIter(maxIterText) !== null ||
    validateSeNoiseSeed(runNoiseSeedText) !== null
  ) {
    return null;
  }
  const tol = tolText.trim();
  const maxIter = maxIterText.trim();
  const seed = runNoiseSeedText.trim();
  return {
    ...(algorithm === 'wls' ? {} : { algorithm }),
    ...(tol.length === 0 ? {} : { tol: Number(tol) }),
    ...(maxIter.length === 0 ? {} : { maxIter: Number(maxIter) }),
    ...(seed.length === 0 ? {} : { noiseSeed: Number(seed) }),
  };
}

function sameSeRunOptions(a: SeRunOptionsSnapshot, b: SeRunOptionsSnapshot): boolean {
  return (
    a.algorithm === b.algorithm &&
    a.tol === b.tol &&
    a.maxIter === b.maxIter &&
    a.noiseSeed === b.noiseSeed
  );
}

/** The two-step SE form, its Run button, readiness and errors. */
export function SeSetup({ className }: { className?: string }) {
  const sessionId = useSessionStore((s) => s.sessionId);
  const lastPf = usePflowStore((s) => s.lastRun);
  const seMeasurementsCount = useAnalyzeStore((s) => s.seMeasurementsCount);
  const seGenerate = useSeGenerateMeasurements();
  const seRun = useSeRun();
  const form = useAnalyzeStore((s) => s.seForm);
  const setSeForm = useAnalyzeStore((s) => s.setSeForm);
  const resetSeForm = useAnalyzeStore((s) => s.resetSeForm);
  const casePath = useCaseStore((s) => s.selection?.primaryPath ?? null);

  const { noiseSeedText, algorithm, tolText, maxIterText, runNoiseSeedText } = form;
  const noiseSeedError = validateSeNoiseSeed(noiseSeedText);
  const tolError = validateSeTol(tolText);
  const maxIterError = validateSeMaxIter(maxIterText);
  const runNoiseSeedError = validateSeNoiseSeed(runNoiseSeedText);

  // Mounting a fresh setup starts the form over, as the old local state did.
  useEffect(() => {
    resetSeForm();
  }, [casePath, resetSeForm]);

  const onGenerate = () => {
    if (!sessionId) return;
    if (noiseSeedError !== null) return;
    const trimmed = noiseSeedText.trim();
    seGenerate.mutate({
      sessionId,
      ...(trimmed.length === 0 ? {} : { noiseSeed: Number(trimmed) }),
    });
  };
  const runOptions = seRunOptionsOf(algorithm, tolText, maxIterText, runNoiseSeedText);
  const onRun = () => {
    if (!sessionId || runOptions === null) return;
    useAnalyzeStore.getState().startSeRun(runOptions);
    seRun.mutate(
      { sessionId, ...runOptions },
      {
        onSuccess: () => useAnalyzeStore.getState().finishSeRun('success'),
        onError: () => useAnalyzeStore.getState().finishSeRun('error'),
      },
    );
  };
  useRequestedRun(['se'], () => {
    if (!seRun.isPending && !seGenerate.isPending && runReadinessNow('se').ready) onRun();
  });

  const activeError = seGenerate.error ?? seRun.error;
  const pfConverged = lastPf !== null && lastPf.converged;
  const generateDisabledReason = pfConverged
    ? null
    : 'Run the power flow first; SE requires a converged operating point.';
  const canGenerate =
    sessionId !== null && !seGenerate.isPending && noiseSeedError === null && pfConverged;
  const needsMeasurements =
    pfConverged && !(seMeasurementsCount !== null && seMeasurementsCount > 0);

  return (
    <div data-testid="se-setup" className={cn('flex min-w-0 flex-col gap-3 p-3', className)}>
      <RunFooter>
        <div className="flex flex-wrap items-center gap-2">
          <SeGenerateButton
            disabled={!canGenerate}
            isPending={seGenerate.isPending}
            hasMeasurements={seMeasurementsCount !== null}
            onClick={onGenerate}
            disabledReason={
              noiseSeedError !== null || seGenerate.isPending ? null : generateDisabledReason
            }
          />
          <AnalyzeRunButton
            routine="se"
            label="Run SE"
            pendingLabel="Running SE…"
            isPending={seRun.isPending}
            onClick={onRun}
            testId="analyze-se-run"
          />
          {seMeasurementsCount !== null ? (
            <span data-testid="se-measurements-count" className="text-muted-foreground text-[10px]">
              {seMeasurementsCount} measurements ready
            </span>
          ) : null}
        </div>
        <RunReadinessNote
          routine="se"
          testId="analyze-se-run"
          extra={
            needsMeasurements
              ? 'Generate Measurements builds the set from the solved power flow, so no measurement file is required. Then click Run SE.'
              : null
          }
        />
      </RunFooter>

      <SeAlgorithmPicker
        algorithm={algorithm}
        onChange={(next) => setSeForm({ algorithm: next })}
      />
      {algorithm === 'lav' ? (
        <span
          data-testid="se-lav-max-iter-hint"
          className="text-muted-foreground text-[10px] leading-snug"
        >
          LAV is for a measurement set that may hold a bad measurement: it weighs large residuals
          less than WLS does, so one bad value can pull the estimate less. It often needs more
          iterations; raise max_iter under Advanced if the run does not converge.
        </span>
      ) : null}

      <details className="group" data-testid="se-advanced">
        <summary
          className={cn(
            'text-muted-foreground hover:text-foreground cursor-pointer text-[11px] font-medium',
            'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
          )}
        >
          Advanced
        </summary>
        <div className="mt-2 flex flex-col gap-1">
          <label htmlFor="se-noise-seed" className="text-muted-foreground text-xs font-medium">
            Random seed of the noise (noise_seed, optional)
          </label>
          <Input
            id="se-noise-seed"
            data-testid="field-se-noise-seed"
            inputMode="numeric"
            value={noiseSeedText}
            onChange={(text) => setSeForm({ noiseSeedText: text })}
            placeholder="server default"
            aria-invalid={noiseSeedError ? true : undefined}
            aria-describedby={noiseSeedError ? 'se-noise-seed-error' : 'se-noise-seed-hint'}
            className="h-7 font-mono text-xs"
          />
          {noiseSeedError ? (
            <span
              id="se-noise-seed-error"
              role="alert"
              data-testid="error-se-noise-seed"
              className="text-danger text-[10px]"
            >
              {noiseSeedError}
            </span>
          ) : (
            <span
              id="se-noise-seed-hint"
              className="text-muted-foreground text-[10px] leading-snug"
            >
              Fix the noise draw for reproducible measurements. Leave blank to let the server
              choose.
            </span>
          )}
        </div>
        <div className="mt-2 flex flex-col gap-1">
          <label htmlFor="se-tol" className="text-muted-foreground text-xs font-medium">
            tol: convergence tolerance (optional)
          </label>
          <Input
            id="se-tol"
            data-testid="field-se-tol"
            value={tolText}
            onChange={(text) => setSeForm({ tolText: text })}
            placeholder="server default"
            aria-invalid={tolError ? true : undefined}
            aria-describedby={tolError ? 'se-tol-error' : 'se-tol-hint'}
            className="h-7 font-mono text-xs"
          />
          {tolError ? (
            <span
              id="se-tol-error"
              role="alert"
              data-testid="error-se-tol"
              className="text-danger text-[10px]"
            >
              {tolError}
            </span>
          ) : (
            <span id="se-tol-hint" className="text-muted-foreground text-[10px] leading-snug">
              Convergence tolerance on the state correction for this run. Leave blank to keep the
              case setting (ANDES default 1e-4).
            </span>
          )}
        </div>
        <div className="mt-2 flex flex-col gap-1">
          <label htmlFor="se-max-iter" className="text-muted-foreground text-xs font-medium">
            max_iter: iteration limit (optional)
          </label>
          <Input
            id="se-max-iter"
            data-testid="field-se-max-iter"
            inputMode="numeric"
            value={maxIterText}
            onChange={(text) => setSeForm({ maxIterText: text })}
            placeholder="server default"
            aria-invalid={maxIterError ? true : undefined}
            aria-describedby={maxIterError ? 'se-max-iter-error' : 'se-max-iter-hint'}
            className="h-7 font-mono text-xs"
          />
          {maxIterError ? (
            <span
              id="se-max-iter-error"
              role="alert"
              data-testid="error-se-max-iter"
              className="text-danger text-[10px]"
            >
              {maxIterError}
            </span>
          ) : (
            <span id="se-max-iter-hint" className="text-muted-foreground text-[10px] leading-snug">
              Maximum iterations for this run. Leave blank to keep the case setting (ANDES default
              100).
            </span>
          )}
        </div>
        <div className="mt-2 flex flex-col gap-1">
          <label htmlFor="se-run-noise-seed" className="text-muted-foreground text-xs font-medium">
            noise_seed for this run only (optional)
          </label>
          <Input
            id="se-run-noise-seed"
            data-testid="field-se-run-noise-seed"
            inputMode="numeric"
            value={runNoiseSeedText}
            onChange={(text) => setSeForm({ runNoiseSeedText: text })}
            placeholder="generated measurements"
            aria-invalid={runNoiseSeedError ? true : undefined}
            aria-describedby={
              runNoiseSeedError ? 'se-run-noise-seed-error' : 'se-run-noise-seed-hint'
            }
            className="h-7 font-mono text-xs"
          />
          {runNoiseSeedError ? (
            <span
              id="se-run-noise-seed-error"
              role="alert"
              data-testid="error-se-run-noise-seed"
              className="text-danger text-[10px]"
            >
              {runNoiseSeedError}
            </span>
          ) : (
            <span
              id="se-run-noise-seed-hint"
              className="text-muted-foreground text-[10px] leading-snug"
            >
              Draws new measurement noise for this run only, with this seed; the same seed gives the
              same run. The measurements Generate Measurements made (with the noise_seed above) are
              kept, and a run with this left blank uses them.
            </span>
          )}
        </div>
      </details>

      <AnalyzeRoutineError routine="se" error={activeError ?? null} />
    </div>
  );
}

/** The bad-data test and residual chart of the last SE run. */
export function SeResults({ className }: { className?: string }) {
  const lastPf = usePflowStore((s) => s.lastRun);
  const seResult = useAnalyzeStore((s) => s.seResult);
  const seMeasurementsCount = useAnalyzeStore((s) => s.seMeasurementsCount);
  const form = useAnalyzeStore((s) => s.seForm);
  const runStatus = useAnalyzeStore((s) => s.seRunStatus);
  const lastRunOptions = useAnalyzeStore((s) => s.seLastRunOptions);

  useEffect(() => {
    if (lastPf === null && (seResult !== null || seMeasurementsCount !== null)) {
      useAnalyzeStore.getState().clearSeResult();
    }
  }, [lastPf, seResult, seMeasurementsCount]);

  const runOptions = seRunOptionsOf(
    form.algorithm,
    form.tolText,
    form.maxIterText,
    form.runNoiseSeedText,
  );
  const optionsChanged =
    lastRunOptions !== null &&
    (runOptions === null || !sameSeRunOptions(runOptions, lastRunOptions));
  const showBadDataTest =
    seResult !== null && runStatus !== 'pending' && runStatus !== 'error' && !optionsChanged;

  return (
    <div data-testid="se-results" className={cn('flex min-w-0 flex-col gap-3 p-3 pt-0', className)}>
      {showBadDataTest && seResult !== null ? <SeBadDataTest result={seResult} /> : null}
      <SEResidualChart className="min-h-[260px] flex-shrink-0" />
    </div>
  );
}

export function AnalyzeSeSubMode() {
  return (
    <div className="flex flex-col">
      <SeSetup />
      <SeResults />
    </div>
  );
}

/** The chi-squared bad-data test of one SE result. */
function SeBadDataTest({ result }: { result: SeResult }) {
  const test = result.chi_squared;
  return (
    <div data-testid="se-chi-squared" className="text-muted-foreground text-xs">
      {test != null ? (
        <div className="flex flex-col gap-1">
          <span
            data-testid="se-chi-squared-verdict"
            className={test.passed ? undefined : 'text-danger'}
          >
            Bad-data test (chi-squared, {formatSignificant(test.confidence * 100, 3)}% confidence):{' '}
            {test.passed ? 'passed' : 'failed'}
          </span>
          <span data-testid="se-chi-squared-meaning">
            {test.passed
              ? 'No bad data detected at this confidence. That does not show every measurement is good.'
              : 'The residuals are larger than measurement noise alone explains at this confidence, so at least one measurement is suspect.'}
          </span>
          <span data-testid="se-chi-squared-numbers">
            J = {formatSignificant(test.J, 3)}, threshold {formatSignificant(test.threshold, 3)},{' '}
            {test.dof} degrees of freedom
          </span>
        </div>
      ) : (
        <span data-testid="se-chi-squared-none">
          No bad-data test: it needs weighted least squares and more measurements than states.
        </span>
      )}
    </div>
  );
}

/** The WLS / LAV estimator segmented control. */
function SeAlgorithmPicker({
  algorithm,
  onChange,
}: {
  algorithm: 'wls' | 'lav';
  onChange: (next: 'wls' | 'lav') => void;
}) {
  const options: ReadonlyArray<{ value: 'wls' | 'lav'; label: string; hint: string }> = [
    { value: 'wls', label: 'WLS', hint: 'Weighted least squares (Gauss-Newton)' },
    {
      value: 'lav',
      label: 'LAV',
      hint: 'Least absolute value: weighs a bad measurement less than WLS does',
    },
  ];
  return (
    <div
      role="radiogroup"
      aria-label="SE estimator"
      data-testid="se-algorithm-picker"
      className={cn(
        'inline-flex self-start overflow-hidden rounded-[var(--radius-md)]',
        'border-border border text-xs',
      )}
    >
      {options.map((opt, idx) => {
        const isActive = algorithm === opt.value;
        return (
          <button
            key={opt.value}
            type="button"
            role="radio"
            aria-checked={isActive}
            data-testid={`se-algorithm-${opt.value}`}
            title={opt.hint}
            onClick={() => onChange(opt.value)}
            className={cn(
              'px-3 py-1 transition-colors',
              idx > 0 && 'border-border border-l',
              isActive
                ? 'bg-primary/15 text-foreground'
                : 'text-muted-foreground hover:text-foreground',
              'focus-visible:ring-2 focus-visible:ring-[var(--color-ring)] focus-visible:outline-none',
            )}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}
