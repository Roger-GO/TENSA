/**
 * The tabs of a bar in a window too narrow for them. jsdom lays nothing out, so the
 * widths are given to it; `web/tests/e2e` and a browser hold what they are in truth.
 */
import * as TabsPrimitive from '@radix-ui/react-tabs';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DrawerStrip } from '@/components/shell/DrawerStrip';

const TABS = ['one', 'two', 'three'].map((value) => ({ value, label: value }));
const scrolledTo = vi.fn();
let row = { client: 300, scroll: 300 };

function Strip({ value }: { value: string }) {
  return (
    <TabsPrimitive.Root value={value}>
      <DrawerStrip
        name="Results"
        tabs={TABS}
        collapsed={false}
        onToggle={() => {}}
        testIdPrefix="strip"
        ariaLabel="Results bar tabs"
      />
    </TabsPrimitive.Root>
  );
}

beforeEach(() => {
  // What a browser does first with every element it is asked to watch.
  vi.stubGlobal(
    'ResizeObserver',
    class {
      readonly seen: () => void;
      constructor(seen: () => void) {
        this.seen = seen;
      }
      observe() {
        this.seen();
      }
      unobserve() {}
      disconnect() {}
    },
  );
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(() => row.client);
  vi.spyOn(HTMLElement.prototype, 'scrollWidth', 'get').mockImplementation(() => row.scroll);
  HTMLElement.prototype.scrollIntoView = function scrollIntoView(this: HTMLElement) {
    scrolledTo(this.textContent);
  };
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  scrolledTo.mockReset();
  row = { client: 300, scroll: 300 };
});

describe('DrawerStrip', () => {
  it('has no arrows while every tab shows', () => {
    render(<Strip value="one" />);
    expect(screen.queryByTestId('strip-tabs-more')).toBeNull();
  });

  it('reaches the tabs that do not fit by its arrows', () => {
    row = { client: 200, scroll: 300 };
    render(<Strip value="one" />);
    const more = screen.getByRole('button', { name: 'More Results tabs' });
    const earlier = screen.getByRole('button', { name: 'Earlier Results tabs' });
    expect(earlier).toBeDisabled();
    const list = screen.getByRole('tablist');
    const scrollBy = vi.fn();
    list.scrollBy = scrollBy as never;
    fireEvent.click(more);
    expect(scrollBy.mock.calls[0]![0].left).toBeGreaterThan(0);
    list.scrollLeft = 100;
    fireEvent.scroll(list);
    expect(more).toBeDisabled();
    expect(earlier).toBeEnabled();
  });

  it('brings a tab that was chosen from elsewhere into view', async () => {
    row = { client: 200, scroll: 300 };
    const { rerender } = render(<Strip value="one" />);
    scrolledTo.mockReset();
    rerender(<Strip value="three" />);
    await vi.waitFor(() => expect(scrolledTo).toHaveBeenCalledWith('three'));
  });
});
