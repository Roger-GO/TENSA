/**
 * What a model is comes from its group and never from its name: the helpers
 * the page asks, on a case whose models are on no list of common ones.
 */
import { describe, expect, it } from 'vitest';
import { groupOf, groupOfKind, isMachine, isStaticGenerator, motorsOf } from '@/lib/modelGroups';
import { deviceLabel, subKindForControllerClass, summarizeControllers } from '@/lib/controllers';
import {
  generatingUnits,
  unitChipLabel,
  unitOfSelection,
  unitRoleLabel,
} from '@/lib/generatingUnits';
import { devicesReferredTo, findTopologyEntry, generatorRowKey, selectionOf } from '@/lib/topology';
import { elementNamesOf } from '@/lib/elementNames';
import { staticGenerators } from '@/components/elements/genLink';
import { categoryOfNode } from '@/components/sld/searchCategories';
import { symbolForModel } from '@/components/sld/figure/symbols';
import { ELEMENT_KINDS } from '@/components/elements/elementKinds';
import { iconForModel, iconOfGroup } from '@/icons/iec60617/manifest';
import { TOPOLOGY_SCHEMA } from '../helpers/topologySchema';
import { OTHER_MODELS } from '../helpers/otherModels';

const gensal = OTHER_MODELS.generators[3]!;
const motor = OTHER_MODELS.loads[1]!;

describe('the group of a model', () => {
  it('is the one the server gives with the element, whatever the model is called', () => {
    expect(groupOf({ kind: 'CGEN1', group: 'SynGen' })).toBe('SynGen');
    // The element's own group is taken before anything its name suggests.
    expect(groupOf({ kind: 'GENROU', group: 'StaticGen' })).toBe('StaticGen');
    expect(groupOf({ kind: 'CGEN1' })).toBeNull();
  });

  it('is read from the schema for a name alone, and known before it only for the common kinds', () => {
    expect(groupOfKind('HYGOV2', TOPOLOGY_SCHEMA)).toBe('TurbineGov');
    expect(groupOfKind('HYGOV2')).toBeNull();
    expect(groupOfKind('NoSuchModel', TOPOLOGY_SCHEMA)).toBeNull();
    for (const { submitModel } of ELEMENT_KINDS) {
      expect(groupOfKind(submitModel), submitModel).toBe(
        TOPOLOGY_SCHEMA.kinds?.[submitModel]?.group,
      );
    }
  });

  it('says which are machines, generators of the power flow and motors', () => {
    expect(OTHER_MODELS.generators.filter(isMachine).map((g) => g.kind)).toEqual([
      'GENSAL',
      'CGEN1',
    ]);
    expect(OTHER_MODELS.generators.filter(isStaticGenerator).map((g) => g.idx)).toEqual([
      'North',
      2,
      3,
    ]);
    expect(motorsOf(OTHER_MODELS)).toEqual([motor]);
    expect(motorsOf(null)).toEqual([]);
  });
});

describe('a controller by its group', () => {
  it('has the sub-kind and the words of what it is', () => {
    const words = [...OTHER_MODELS.controllers!, ...OTHER_MODELS.others!].map((c) =>
      deviceLabel(subKindForControllerClass(c.kind, c.group), c.group),
    );
    expect(words).toEqual([
      'Exciter',
      'PSS',
      'Governor',
      'Renewable',
      'Overexcitation limiter',
      'Renewable',
    ]);
    expect(subKindForControllerClass('ESAC6A')).toBe('other');
    expect(summarizeControllers(OTHER_MODELS.controllers!).bySubKind).toMatchObject({
      exciter: 1,
      pss: 1,
      governor: 1,
      renewable: 1,
      other: 0,
    });
  });
});

describe('the generating units of such a case', () => {
  const { units, loose } = generatingUnits(OTHER_MODELS);

  it('holds each machine with what acts on it, one out of service and one with unnamed constants too', () => {
    expect(
      units.map((u) => [u.idx, ...u.members.map((m) => `${m.kind} ${m.role} ${m.depth}`)]),
    ).toEqual([
      [
        'North',
        'PV generator 0',
        'GENSAL machine 1',
        'ESAC6A exciter 2',
        'PSS2A pss 3',
        'MAXEX1 other 3',
        'HYGOV2 governor 2',
      ],
      ['2', 'PV generator 0', 'CGEN1 machine 1'],
      ['3', 'Slack generator 0', 'WT3G1 renewable 1', 'WT3T1 renewable 2'],
    ]);
    expect(loose).toEqual([]);
  });

  it('names its chips and roles by what each is', () => {
    expect(units[0]!.members.map(unitChipLabel)).toEqual(['GEN', 'SG', 'AVR', 'PSS', 'OEL', 'GOV']);
    expect(units[0]!.members.map(unitRoleLabel)).toEqual([
      'Generator',
      'Machine',
      'Exciter',
      'PSS',
      'Overexcitation limiter',
      'Governor',
    ]);
  });

  it('is found from any model of it', () => {
    const of = (kind: string, idx: string) => {
      const selected = selectionOf({ kind, idx }, OTHER_MODELS);
      return selected === null ? null : unitOfSelection(units, selected)?.idx;
    };
    expect(of('GENSAL', 'Hydro 1')).toBe('North');
    expect(of('PSS2A', 'S1')).toBe('North');
    expect(of('MAXEX1', 'O1')).toBe('North');
    expect(of('PQ', 'P1')).toBeUndefined();
  });
});

describe('an element named by its model and idx', () => {
  it('is selected as what the topology lists it as', () => {
    expect(selectionOf({ kind: 'GENSAL', idx: 'Hydro 1' }, OTHER_MODELS)).toEqual({
      kind: 'generator',
      idx: 'Hydro 1',
      modelClass: 'GENSAL',
    });
    expect(selectionOf({ kind: 'CIM5BL', idx: 'M1' }, OTHER_MODELS)).toEqual({
      kind: 'load',
      idx: 'M1',
      modelClass: 'CIM5BL',
    });
    expect(selectionOf({ kind: 'ESAC6A', idx: 'E1' }, OTHER_MODELS)).toEqual({
      kind: 'controller',
      subKind: 'exciter',
      modelClass: 'ESAC6A',
      idx: 'E1',
    });
  });

  it('is selected by its group when the topology has it no more, and not at all without one', () => {
    expect(selectionOf({ kind: 'GENSAL', idx: 'gone', group: 'SynGen' }, OTHER_MODELS)).toEqual({
      kind: 'generator',
      idx: 'gone',
      modelClass: 'GENSAL',
    });
    expect(selectionOf({ kind: 'CGEN1', idx: 'gone' }, null)).toBeNull();
  });

  it('is found again from that selection', () => {
    for (const list of [
      OTHER_MODELS.generators,
      OTHER_MODELS.loads,
      OTHER_MODELS.controllers!,
      OTHER_MODELS.others!,
    ]) {
      for (const one of list) {
        expect(findTopologyEntry(OTHER_MODELS, selectionOf(one, OTHER_MODELS)!)).toBe(one);
      }
    }
  });
});

describe('what else asks what a model is', () => {
  it('reads the row of the power flow a machine of any model has: the one of its generator', () => {
    expect(generatorRowKey(gensal)).toBe('North');
    expect(generatorRowKey(OTHER_MODELS.generators[0]!)).toBe('North');
  });

  it('offers a stabiliser the exciters of the case', () => {
    expect(devicesReferredTo(OTHER_MODELS, 'Exciter').map((e) => e.idx)).toEqual(['E1']);
    expect(devicesReferredTo(OTHER_MODELS, 'SynGen').map((e) => e.idx)).toEqual(['Hydro 1', 'C1']);
  });

  it('knows the generators that are taken by a machine or a converter', () => {
    const taken = staticGenerators(OTHER_MODELS).map((g) => [g.idx, g.takenBy.length]);
    expect(taken).toEqual([
      ['North', 1],
      ['2', 1],
      ['3', 1],
    ]);
  });

  it('draws the symbol of the group: a machine, and a motor that stands for a load', () => {
    const machine = iconOfGroup.SynGen;
    expect(iconForModel('GENSAL', 'SynGen')).toBe(machine);
    expect(iconForModel('CGEN1', 'SynGen')).toBe(machine);
    expect(iconForModel('CIM5BL', 'Motor')).toBe(iconForModel('PQ', 'StaticLoad'));
    expect(machine).not.toBe(iconForModel('PQ', 'StaticLoad'));
    expect(symbolForModel('GENSAL', 'SynGen')).toEqual(symbolForModel('GENROU', 'SynGen'));
    expect(symbolForModel('CIM5BL', 'Motor')).toEqual(symbolForModel('PQ', 'StaticLoad'));
  });

  it('names a generator of the power flow by its own name, not by that of its machine', () => {
    expect(Object.keys(elementNamesOf(OTHER_MODELS).generators).sort()).toEqual([
      '2',
      '3',
      'North',
    ]);
  });

  it('is searched for as what it is', () => {
    expect(categoryOfNode('generator', 'GENSAL', 'SynGen')).toBe('machine');
    expect(categoryOfNode('controller', 'PSS2A', 'PSS')).toBe('pss');
    expect(categoryOfNode('load', 'CIM5BL', 'Motor')).toBe('motor');
    expect(categoryOfNode('load', 'PQ', 'StaticLoad')).toBe('load');
  });
});
