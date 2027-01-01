/**
 * The job labels the Activity panel, the in-flight chip and the screen-reader
 * announcer print for a job's kind.
 */
import { describe, expect, it } from 'vitest';

import { kindLabel, shortKindLabel } from '@/components/shell/jobLabels';

describe('kindLabel', () => {
  it('calls the undo and redo of an add, an edit or a delete a change, whichever it was', () => {
    expect(kindLabel('element-undo')).toBe('Undo change');
    expect(kindLabel('element-redo')).toBe('Redo change');
  });

  it('names a run on chosen engines, in the list and in the chip', () => {
    expect(kindLabel('analysis')).toBe('Analysis on chosen engines');
    expect(shortKindLabel('analysis')).toBe('an analysis');
  });

  it('falls back to a title-cased kind for one it has no name for', () => {
    expect(kindLabel('some-new-kind' as never)).toBe('Some New Kind');
  });
});
