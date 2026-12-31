import type { ParamValue } from '@/api/types';
import { useCaseStore } from '@/store/case';
import { useSldStore } from '@/store/sld';
import { addedElement, addedNodeId } from './drafts';

/**
 * Select an element that was just added, as a click on it would: in the Inspector, and on the
 * diagram where it has a symbol. A branch has none of its own, so the node that was picked
 * before it is let go.
 */
export function selectAdded(
  model: string,
  group: string | null,
  params: Readonly<Record<string, ParamValue>>,
): void {
  const element = addedElement(model, group, params);
  if (element === null) return;
  useCaseStore.getState().setSelectedElement(element);
  const nodeId = addedNodeId(group, element.idx);
  if (nodeId === null) useSldStore.getState().clearSelectedNodeId();
  else useSldStore.getState().setSelectedNodeId(nodeId, 'diagram');
}
