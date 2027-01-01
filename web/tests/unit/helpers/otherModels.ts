/**
 * A case of models that no list of common names has: machines, exciters,
 * stabilisers and governors ANDES runs as another model or leaves out, a wind
 * turbine and a motor. Each entry carries the group the server gives it, which
 * is all the page has to tell what it is.
 *
 *  - Generator `North` (on bus `A`): a GENSAL that names an ESAC6A, a PSS2A on
 *    that exciter, an overexcitation limiter on it too, and a HYGOV2.
 *  - Generator `2` (on bus `B`), out of service: a machine of the PSS/E file
 *    whose constants have no names (`CGEN1`).
 *  - Generator `3` (on bus `B`): a converter WT3G1 with its drive train WT3T1.
 *  - Two loads on bus `B`: a PQ and a CIM5BL motor.
 */
import type { TopologyEntry, TopologySummary } from '@/api/types';

const entry = (
  idx: string | number,
  kind: string,
  group: string,
  params: TopologyEntry['params'],
): TopologyEntry => ({ idx, name: `${kind} ${idx}`, kind, group, params });

export const OTHER_MODELS: TopologySummary = {
  state: 'pre-setup',
  base_mva: 100,
  buses: [entry('A', 'Bus', 'ACNode', { Vn: 13.8 }), entry('B', 'Bus', 'ACNode', { Vn: 13.8 })],
  lines: [entry('L', 'Line', 'ACLine', { bus1: 'A', bus2: 'B', r: 0.01, x: 0.1 })],
  transformers: [],
  generators: [
    entry('North', 'PV', 'StaticGen', { bus: 'A', p0: 0.5 }),
    entry(2, 'PV', 'StaticGen', { bus: 'B', p0: 0.2, u: 0 }),
    entry(3, 'Slack', 'StaticGen', { bus: 'B' }),
    entry('Hydro 1', 'GENSAL', 'SynGen', { bus: 'A', gen: 'North', H: 4 }),
    entry('C1', 'CGEN1', 'SynGen', { bus: 'B', gen: 2, u: 0, constants: '6.5; 0.06; 0.2' }),
  ],
  loads: [
    entry('P1', 'PQ', 'StaticLoad', { bus: 'B', p0: 0.4, q0: 0.1 }),
    entry('M1', 'CIM5BL', 'Motor', { bus: 'B', constants: '1; 0.1; 0.2' }),
  ],
  shunts: [],
  controllers: [
    entry('E1', 'ESAC6A', 'Exciter', { syn: 'Hydro 1', Ka: 200 }),
    entry('S1', 'PSS2A', 'PSS', { avr: 'E1' }),
    entry('H1', 'HYGOV2', 'TurbineGov', { syn: 'Hydro 1' }),
    entry('W1', 'WT3G1', 'RenGen', { bus: 'B', gen: 3, constants: '1; 0.8' }),
  ],
  others: [
    entry('O1', 'MAXEX1', 'OverexcitationLimiter', { avr: 'E1', constants: '1.05; 60' }),
    entry('T1', 'WT3T1', 'RenMechanical', { reg: 'W1', constants: '4.3' }),
  ],
};
