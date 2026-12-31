/** The switch that leaves out what an engine lacks, in a form of its own of an analysis. */
import { afterEach, describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { LeaveOutUnsupported } from '@/components/analyses/LeaveOutUnsupported';
import { useAnalysesStore } from '@/store/analyses';
import { analysis, engineOf, option } from '../../helpers/analyses';
import { need } from '../../helpers/analysisNeeds';
import { chooseEngines, engineEntry, forgetEngines } from '../../helpers/engines';

const LEAVE_OUT = option('leave_out_unsupported', 'Leave out models full lacks', 'flag');
const LACKS = need('models-lacking', [], {
  detail: 'full has no model for ESST3A (4 devices).',
  engines: ['full'],
  settled_by: 'leave_out_unsupported',
});
const label = () => screen.queryByLabelText('Leave out models full lacks');

function show(engine: string, conditional: (typeof LACKS)[]): void {
  chooseEngines('eig', [engine], engineEntry('plain'), engineEntry('full'));
  useAnalysesStore.setState({
    listed: [
      analysis(
        'eig',
        'Eigenvalues',
        'Dynamics',
        [engineOf('plain'), engineOf('full', { options: [LEAVE_OUT] })],
        { conditional },
      ),
    ],
  });
  render(<LeaveOutUnsupported routine="eig" />);
}

afterEach(forgetEngines);

describe('LeaveOutUnsupported', () => {
  it('is offered for an engine that has the option', () => {
    show('full', []);
    expect(label()).toBeInTheDocument();
  });

  it('is nothing for an engine that has no such option', () => {
    show('plain', []);
    expect(label()).toBeNull();
  });

  it('is left to the sentence that says what the engine lacks, which has the switch beside it', () => {
    show('full', [LACKS]);
    expect(label()).toBeNull();
  });
});
