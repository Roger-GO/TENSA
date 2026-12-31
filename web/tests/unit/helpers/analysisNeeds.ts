/** What an analysis waits for, as `GET /sessions/{id}/analyses?routine=` lists it. */
import type { AnalysisMissing, FillPlace } from '@/api/analysisTypes';

export function place(key: string, field: string, more: Partial<FillPlace> = {}): FillPlace {
  return {
    key,
    kind: 'generator',
    name: key,
    field,
    label: field,
    unit: '',
    sheet: 'Generators',
    column: field,
    why: '',
    suggestion: null,
    now: null,
    choice: null,
    ...more,
  };
}

export function need(
  id: string,
  places: FillPlace[],
  more: Partial<AnalysisMissing> = {},
): AnalysisMissing {
  return {
    need: id,
    detail: `The case has no ${id}.`,
    id,
    enough: 'all',
    values: places.length,
    engines: [],
    when: '',
    settled_by: '',
    count: places.length,
    places,
    ...more,
  };
}
