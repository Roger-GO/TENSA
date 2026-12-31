/**
 * `<ModifiedFromOriginalDot />` is the mark beside a parameter that was changed since the
 * case was opened. It says so to a reader that sees no dot, and how the change is taken back.
 */
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';

import { ModifiedFromOriginalDot } from '@/components/inspector/ModifiedFromOriginalDot';

describe('<ModifiedFromOriginalDot />', () => {
  it('names itself, and says what was changed and how to take it back', () => {
    render(<ModifiedFromOriginalDot param="Vrmax" />);
    expect(screen.getByRole('img', { name: 'changed since the case was opened' })).toHaveAttribute(
      'title',
      'Vrmax was changed since the case was opened. Undo (Ctrl+Z or Edit > Undo) takes the change back.',
    );
  });
});
