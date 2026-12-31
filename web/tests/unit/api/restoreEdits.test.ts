import { QueryClient, QueryObserver } from '@tanstack/react-query';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

const replayJournal = vi.hoisted(() => vi.fn());
vi.mock('@/api/replayJournal', async (original) => ({
  ...(await original<typeof import('@/api/replayJournal')>()),
  replayJournal,
}));

import { replayEditsInto } from '@/api/restoreEdits';
import type { SessionId } from '@/api/types';

const SESSION = 'here' as SessionId;
let client: QueryClient;

beforeEach(() => {
  client = new QueryClient();
  replayJournal.mockReset();
});
afterEach(() => client.clear());

it('a read that began before the edits were back is made again, and its answer is not kept', async () => {
  let edits = 0;
  const answers: ((v: string) => void)[] = [];
  const read = vi.fn(() => {
    const seen = `a case with ${edits} edits`;
    return new Promise<string>((resolve) => answers.push(() => resolve(seen)));
  });
  const observer = new QueryObserver(client, { queryKey: ['needs', SESSION], queryFn: read });
  const stop = observer.subscribe(() => {});
  expect(read).toHaveBeenCalledTimes(1);

  replayJournal.mockImplementation(() => {
    edits = 2;
    return Promise.resolve({ applied: 2, appliedThroughRev: 2, error: null });
  });
  await replayEditsInto(SESSION, client, []);
  await vi.waitFor(() => expect(read).toHaveBeenCalledTimes(2));
  answers.forEach((answer) => answer(''));
  await vi.waitFor(() => expect(observer.getCurrentResult().data).toBe('a case with 2 edits'));
  stop();
});
