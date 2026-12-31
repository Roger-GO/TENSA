/** What is in the way of an analysis: its first sentence, and the rest behind More. */
import type { ReactNode } from 'react';
import { ClampedText } from '@/components/ui/ClampedText';
import { inShort } from './inShort';

export function ShortText({
  text,
  lead,
  after = '',
  className,
  testId,
  moreLabel,
}: {
  text: string;
  /** What stands before it in the same paragraph. */
  lead?: ReactNode;
  /** What stands after it whatever its length: what can be done about it. */
  after?: string;
  className?: string;
  testId?: string;
  moreLabel?: string;
}) {
  const short = inShort(text);
  return (
    <ClampedText
      lead={lead}
      text={after === '' ? short.text : `${short.text} ${after}`}
      {...(short.rest.length > 0 ? { more: short.rest } : {})}
      {...(className === undefined ? {} : { className })}
      {...(testId === undefined ? {} : { testId })}
      {...(moreLabel === undefined ? {} : { moreLabel })}
    />
  );
}
