/**
 * The group the server gives with an element of the model `kind`, for a test
 * that makes its own topology: what a model is comes from its group, so an
 * entry without one is not what the server sends. A model the schema does not
 * list has to be given its group by the test.
 */
import { TOPOLOGY_SCHEMA } from './topologySchema';

export function modelGroup(kind: string): string | null {
  return TOPOLOGY_SCHEMA.kinds?.[kind]?.group ?? null;
}
