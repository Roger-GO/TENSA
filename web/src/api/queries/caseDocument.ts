/** What the open case itself gives, read from its case document. */
import { useQuery } from '@tanstack/react-query';
import { andesClient, TIMEOUTS } from '@/api/client';
import type { CaseDocument } from '@/api/types';
import { ALL_GIVEN, notGivenIn, type NotGiven } from '@/lib/notGiven';
import { BUSY_READ } from './busyRead';
import { useCaseReady, useReadableSession } from './caseReady';
import { useTopology } from './topology';

/**
 * Which values of the elements on screen the case does not give
 * (`GET /sessions/{id}/case/neutral`, read again after every read of the topology, which
 * follows every change). Until it is there nothing counts as left out, and after a change
 * the last answer stands for what has not changed.
 */
export function useNotGiven(): NotGiven {
  const sessionId = useReadableSession();
  const ready = useCaseReady();
  const { data: topology, dataUpdatedAt } = useTopology(sessionId);
  const { data } = useQuery({
    // By the read of the topology and not by the edits: the document is then asked for
    // when a change of several edits is over, and never between two of them.
    queryKey: ['not-given', sessionId, dataUpdatedAt],
    enabled: ready && sessionId !== null && topology !== undefined,
    queryFn: async () => {
      if (sessionId === null || topology === undefined) throw new Error('no case to read');
      const document = await andesClient.get<CaseDocument>(
        `/sessions/${encodeURIComponent(sessionId)}/case/neutral`,
        { timeoutMs: TIMEOUTS.topology },
      );
      return { of: notGivenIn(document, topology) };
    },
    placeholderData: (last, query) => (query?.queryKey[1] === sessionId ? last : undefined),
    gcTime: 30_000,
    staleTime: Infinity,
    ...BUSY_READ,
  });
  return data?.of ?? ALL_GIVEN;
}
