/**
 * A small system with an element of every kind a disturbance can act on, keyed as the server
 * keys them, for the tests of the disturbance forms and words. The bus with idx 7 is named
 * "3", the generator of unit 1-1 has a machine of its own model and an exciter, and the unit
 * at 2-1 is a machine with no static generator.
 */
import type { TopologySummary } from '@/api/types';

export const DISTURBED_SYSTEM: TopologySummary = {
  state: 'pre-setup',
  base_mva: 100,
  buses: [
    { idx: 1, name: '1', kind: 'Bus', group: 'ACNode', key: 'bus:1', params: {} },
    { idx: 7, name: '3', kind: 'Bus', group: 'ACNode', key: 'bus:7', params: {} },
  ],
  lines: [
    { idx: 'L4', name: 'North', kind: 'Line', group: 'ACLine', key: 'branch:1-7-1', params: {} },
    { idx: 'L5', name: 'L5', kind: 'Line', group: 'ACLine', key: 'branch:1-7-2', params: {} },
  ],
  transformers: [
    { idx: 'T1', name: 'T1', kind: 'Line', group: 'ACLine', key: 'branch:7-9-1', params: {} },
  ],
  generators: [
    { idx: 11, name: 'Hydro', kind: 'PV', group: 'StaticGen', key: 'gen:1-1', params: {} },
    {
      idx: 'M1',
      name: 'M1',
      kind: 'GENSAL',
      group: 'SynGen',
      key: 'gen:1-1/machine',
      params: { gen: 11 },
    },
    { idx: 'M2', name: 'M2', kind: 'GENCLS', group: 'SynGen', key: 'gen:2-1', params: {} },
  ],
  loads: [
    {
      idx: 'PQ_1',
      name: 'Town',
      kind: 'PQ',
      group: 'StaticLoad',
      key: 'load:7-1',
      params: {},
      fields: { p_mw: 80, q_mvar: 20 },
    },
    { idx: 'MO', name: 'Pump', kind: 'CIM5BL', group: 'Motor', key: 'cim5bl:1', params: {} },
  ],
  shunts: [
    { idx: 'S1', name: 'S1', kind: 'Shunt', group: 'StaticShunt', key: 'shunt:7-1', params: {} },
  ],
  controllers: [
    {
      idx: 'E1',
      name: 'E1',
      kind: 'ESAC6A',
      group: 'Exciter',
      key: 'gen:1-1/exciter',
      params: { syn: 'M1' },
    },
  ],
  others: [{ idx: 'A1', name: 'A1', kind: 'Area', group: 'Collection', key: 'area:1', params: {} }],
};
