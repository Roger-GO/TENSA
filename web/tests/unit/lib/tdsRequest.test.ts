/** What a time-domain run is asked: only what the engine chosen for it takes. */
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { tdsArgsNow } from '@/lib/tdsRequest';
import { useAnalysesStore } from '@/store/analyses';
import { useUiStore } from '@/store/ui';
import { chooseEngines, engineEntry, forgetEngines } from '../helpers/engines';

const tds = (options: Record<string, unknown>) => ({ routine_options: { tds: options } });
const FULL = engineEntry(
  'full',
  tds({
    fields: ['integrator', 'vars', 'dae_vars', 'controllers', 'tds_config_overrides'],
    options: { load_model: ['impedance'] },
  }),
);
const PLAIN = engineEntry('plain', tds({ options: { load_model: ['power'] } }));
const before = useUiStore.getState();

beforeEach(() => {
  useUiStore.setState({
    tdsConfig: {
      ...before.tdsConfig,
      tf: 5,
      h: 0.01,
      vars: ['bus_v'],
      daeVars: ['omega GENROU 1'],
      controllers: [{ id: 'c', record: [], spec: { kind: 'droop', device: 'ESD1_1' } }] as never,
    },
    tdsIntegrator: 'qndf-manual',
    tdsToleranceOverrides: { rtol: 1e-4, atol: 1e-5, maxStep: 0.1, minStep: 0.001 },
    tdsConfigOverrides: { rtol: 1e-3 },
    tdsLoadModel: 'power',
  });
});
afterEach(() => {
  forgetEngines();
  useUiStore.setState(before);
  useAnalysesStore.setState({ forms: {} });
});

describe('tdsArgsNow', () => {
  it('sends an engine that takes them all every setting, and no load model it lacks', () => {
    chooseEngines('tds', ['full'], FULL, PLAIN);
    expect(tdsArgsNow()).toMatchObject({
      engine: 'full',
      tf: 5,
      h: 0.01,
      vars: ['bus_v'],
      integrator: 'qndf',
      controllers: [{ kind: 'droop', device: 'ESD1_1' }],
      tdsConfigOverrides: { rtol: 1e-3, atol: 1e-5, max_step: 0.1, min_step: 0.001 },
    });
    expect(tdsArgsNow().daeVars?.[0]).toBe('omega GENROU 1');
    expect(tdsArgsNow()).not.toHaveProperty('loadModel');
  });

  it('leaves out what the engine of the run does not take', () => {
    chooseEngines('tds', ['plain'], FULL, PLAIN);
    expect(tdsArgsNow()).toEqual({ engine: 'plain', tf: 5, h: 0.01, loadModel: 'power' });
  });

  it('goes without the models the engine lacks only where that was chosen for it', () => {
    chooseEngines('tds', ['plain'], FULL, PLAIN);
    useAnalysesStore.getState().setForm('tds', {
      engineOptions: { full: { leave_out_unsupported: true } },
    });
    expect(tdsArgsNow()).not.toHaveProperty('leaveOutUnsupported');
    useAnalysesStore.getState().setForm('tds', {
      engineOptions: { plain: { leave_out_unsupported: true } },
    });
    expect(tdsArgsNow().leaveOutUnsupported).toBe(true);
  });
});
