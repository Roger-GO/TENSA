import { beforeEach, describe, expect, it } from 'vitest';
import { elementsByKey, selectKeyedElement } from '@/lib/elementKeys';
import { useCaseStore } from '@/store/case';
import { useSldStore } from '@/store/sld';
import { RING } from '../helpers/analyses';

describe('elementsByKey', () => {
  beforeEach(() => {
    useSldStore.getState().setSelectedNodeId(null);
    useCaseStore.getState().setSelectedElement(null);
  });

  it('has every element of the case, with the name only where it says more than the idx', () => {
    const elements = elementsByKey(RING);
    expect(elements.get('bus:1')).toMatchObject({ name: 'North', bucket: 'Buses', nodeId: '1' });
    expect(elements.get('bus:3')?.name).toBe('');
    expect(elements.get('branch:1-3-1')).toMatchObject({
      bucket: 'Transformers',
      nodeId: 'transformer-Line_3',
    });
    expect(elements.get('gen:1-1')?.target).toEqual({
      kind: 'generator',
      idx: '1',
      modelClass: 'Slack',
    });
    expect(elements.get('gen:1-1/exciter')?.target).toMatchObject({
      kind: 'controller',
      subKind: 'exciter',
    });
  });

  it('answers for a unit of which the case has the machine alone', () => {
    expect(elementsByKey(RING).get('gen:2-1')).toMatchObject({ idx: 'GENROU_2' });
  });

  it('is empty with no case', () => {
    expect(elementsByKey(null).size).toBe(0);
  });

  it('selects an element as its own table does', () => {
    const element = elementsByKey(RING).get('load:3-1');
    selectKeyedElement(element!);
    expect(useSldStore.getState().selectedNodeId).toBe('load-PQ_1');
    expect(useCaseStore.getState().selectedElement).toEqual({ kind: 'load', idx: 'PQ_1' });
  });
});
