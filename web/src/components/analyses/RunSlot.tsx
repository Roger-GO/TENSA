import { useEffect, useState } from 'react';
import { useRunSlotStore } from '@/store/runSlot';

/** The element the one run control of the page is drawn in (`store/runSlot.ts`). */
export function RunSlot({ mode }: { mode: 'pf' | 'tds' }) {
  const [element, setElement] = useState<HTMLElement | null>(null);
  const setSlot = useRunSlotStore((s) => s.setSlot);
  useEffect(() => {
    if (element === null) return;
    setSlot(element, mode);
    return () => {
      if (useRunSlotStore.getState().element === element) setSlot(null, null);
    };
  }, [element, mode, setSlot]);
  return <div ref={setElement} data-testid={`run-slot-${mode}`} />;
}
