/**
 * The diagram of a case whose models are on no list of common ones: each
 * generating unit is one symbol with the chips of what acts on it, a motor is
 * drawn as a load that says it is a motor, and the figure for a paper has the
 * same symbols.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';

vi.mock('@xyflow/react', async () => {
  const actual = await vi.importActual<typeof import('@xyflow/react')>('@xyflow/react');
  return {
    ...actual,
    Handle: () => null,
    useStore: (selector: (s: { transform: [number, number, number] }) => unknown) =>
      selector({ transform: [0, 0, 1] }),
  };
});

import { buildGraph } from '@/components/sld/graph';
import { GeneratorNode } from '@/components/sld/nodes/GeneratorNode';
import { iconForModel, iconOfGroup } from '@/icons/iec60617/manifest';
import { OTHER_MODELS } from '../../helpers/otherModels';

const { nodes } = buildGraph(OTHER_MODELS, { A: { x: 0, y: 0 }, B: { x: 300, y: 0 } });

afterEach(cleanup);

describe('the diagram of models of any name', () => {
  it('draws one node for each unit and each load, and no badge for what acts on a unit', () => {
    expect(nodes.map((n) => n.id).sort()).toEqual([
      'A',
      'B',
      'generator-2',
      'generator-3',
      'generator-North',
      'load-M1',
      'load-P1',
    ]);
  });

  it('shows a GENSAL with its ESAC6A, PSS2A, limiter and HYGOV2 as one machine with chips', () => {
    const node = nodes.find((n) => n.id === 'generator-North')!;
    render(
      <GeneratorNode
        {...({ id: node.id, data: node.data, type: 'generator', selected: false } as Parameters<
          typeof GeneratorNode
        >[0])}
      />,
    );
    const chips = screen.getAllByTestId(/^unit-chip-/).map((c) => c.textContent);
    expect(chips).toEqual(expect.arrayContaining(['SG', 'AVR', 'PSS']));
    expect(node.data.symbolGroup).toBe('SynGen');
    expect(iconForModel(String(node.data.symbolKind), node.data.symbolGroup as string)).toBe(
      iconOfGroup.SynGen,
    );
  });

  it('gives a motor no row of the power flow, and a load its own', () => {
    const data = (id: string) => nodes.find((n) => n.id === id)!.data;
    expect(data('load-M1')).toMatchObject({ group: 'Motor', pflowIdx: null });
    expect(data('load-P1').pflowIdx).toBe('P1');
  });
});
