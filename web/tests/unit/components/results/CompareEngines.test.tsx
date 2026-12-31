import { afterEach, beforeEach, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { RunAnalysisRequest, RunAnalysisResponse } from '@/api/analysisTypes';
import { CompareEngines } from '@/components/results/CompareEngines';
import { useAnalysesStore } from '@/store/analyses';
import { useLayoutStore } from '@/store/layout';

const ran = (routine: string, engines: string[]) =>
  useAnalysesStore
    .getState()
    .setRun(
      { routine, engines } as unknown as RunAnalysisRequest,
      { routine, outcomes: [], comparisons: [] } as unknown as RunAnalysisResponse,
    );

beforeEach(() => {
  useAnalysesStore.getState().clear();
  useLayoutStore.getState().showResultsTab('pf');
});
afterEach(cleanup);

it('opens what differs between the engines of the run, for the analysis on screen', async () => {
  ran('pflow', ['andes', 'pandapower']);
  ran('eig', ['andes', 'veragrid']);
  render(<CompareEngines routine="pflow" />);
  await userEvent.click(screen.getByRole('button', { name: 'Compare the engines' }));
  expect(useAnalysesStore.getState().shown).toBe('pflow');
  expect(useLayoutStore.getState().activeResultsTab).toBe('engines');
});

it('is not there where one engine was asked, or none', () => {
  ran('pflow', ['andes']);
  render(
    <>
      <CompareEngines routine="pflow" />
      <CompareEngines routine="tds" />
    </>,
  );
  expect(screen.queryByRole('button')).toBeNull();
});
