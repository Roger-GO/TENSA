/**
 * What a time-domain run is asked, from the settings as they stand: the engine chosen for
 * it, and of the settings the ones that engine takes. One that only another engine takes
 * stays in the form for when that one is chosen again, and is not sent, since the server
 * refuses it.
 */
import { runEngineNow } from '@/lib/chosenEngines';
import { engineTakesTdsField, takenLoadModel, type TdsField } from '@/lib/engines';
import { leavesOutUnsupportedNow } from '@/lib/leaveOutUnsupported';
import { runDaeVars } from '@/lib/runDaeVars';
import { startingPowerFlow } from '@/lib/startingPowerFlow';
import { useSessionStore } from '@/store/session';
import { MAX_TDS_DAE_VARS, useUiStore, type TdsIntegrator } from '@/store/ui';
import type { TdsArgs, TdsIntegratorWire, VarGroup } from '@/streaming/RunStream';

/** The integrator of a preset: how its tolerances are set is the form's own business. */
function wireIntegrator(preset: TdsIntegrator): TdsIntegratorWire {
  if (preset === 'trapezoidal' || preset === 'backeuler') return preset;
  return preset === 'trap_adapt-auto' || preset === 'trap_adapt-manual' ? 'trap_adapt' : 'qndf';
}

/**
 * What goes to `tds_config_overrides`: the tolerances of an integrator that chooses its own
 * steps, under what was written in the free table, which wins on a key of both. Manual mode
 * adds `min_step` only above 0, which is "not set" and leaves the case its own floor.
 */
function configOverrides(): Record<string, number> | undefined {
  const { tdsIntegrator, tdsToleranceOverrides, tdsConfigOverrides } = useUiStore.getState();
  const fixed = tdsIntegrator === 'trapezoidal' || tdsIntegrator === 'backeuler';
  const manual = tdsIntegrator === 'trap_adapt-manual' || tdsIntegrator === 'qndf-manual';
  const { rtol, atol, maxStep, minStep } = tdsToleranceOverrides;
  const overrides = {
    ...(fixed ? {} : { rtol, atol, max_step: maxStep }),
    ...(manual && minStep > 0 ? { min_step: minStep } : {}),
    ...tdsConfigOverrides,
  };
  return Object.keys(overrides).length === 0 ? undefined : overrides;
}

/** The request of a time-domain run as the page is set to run one; `over` is for tests. */
export function tdsArgsNow(
  over: { tf?: number; h?: number; vars?: readonly VarGroup[] } = {},
): TdsArgs {
  const engine = runEngineNow('tds');
  const engines = useSessionStore.getState().engines;
  const { tdsConfig, tdsIntegrator, tdsLoadModel } = useUiStore.getState();
  const takes = (field: TdsField) => engineTakesTdsField(engines, engine, field);
  const { controllers } = tdsConfig;
  // The variables that show each controller at work on its device go with the run, after the
  // user's own picks.
  const daeVars = runDaeVars(tdsConfig.daeVars, controllers, MAX_TDS_DAE_VARS);
  // Null is no step of the user's own: the engine's.
  const h = over.h ?? tdsConfig.h;
  const overrides = configOverrides();
  const loadModel = takenLoadModel(engines, engine, tdsLoadModel);
  return {
    tf: over.tf ?? tdsConfig.tf,
    ...(engine === null ? {} : { engine }),
    ...(leavesOutUnsupportedNow('tds', engine) ? { leaveOutUnsupported: true } : {}),
    ...(h === null ? {} : { h }),
    ...(takes('vars') ? { vars: over.vars ?? tdsConfig.vars } : {}),
    ...(takes('dae_vars') && daeVars.length > 0 ? { daeVars } : {}),
    ...(takes('controllers') && controllers.length > 0
      ? { controllers: controllers.map((entry) => entry.spec) }
      : {}),
    ...(takes('integrator') ? { integrator: wireIntegrator(tdsIntegrator) } : {}),
    ...(takes('tds_config_overrides') && overrides !== undefined
      ? { tdsConfigOverrides: overrides }
      : {}),
    ...(loadModel === null ? {} : { loadModel }),
    ...startingPowerFlow('tds', engine),
  };
}
