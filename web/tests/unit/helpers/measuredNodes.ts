/**
 * What a stand-in for React Flow has to do for the canvas to keep the routes it makes:
 * report the size of every device as React Flow does a moment after it has drawn
 * it, and again when it is drawn in another size. The size is the one the node is given to start with, so a picture made after the
 * report is the one made before it. A size a test reports by itself later stands.
 */
import { useEffect, useRef } from 'react';

interface MeasuredNode {
  id: string;
  type?: string;
  initialWidth?: number;
  initialHeight?: number;
}

const sizeOf = (n: MeasuredNode): string => `${n.initialWidth}x${n.initialHeight}`;

export function useMeasuredNodes(
  nodes: readonly unknown[],
  onNodesChange: ((changes: never[]) => void) | undefined,
): void {
  const reported = useRef(new Map<string, string>());
  useEffect(() => {
    const fresh = (nodes as readonly MeasuredNode[]).filter(
      (n) => (n.type ?? 'bus') !== 'bus' && reported.current.get(n.id) !== sizeOf(n),
    );
    if (fresh.length === 0) return;
    for (const n of fresh) reported.current.set(n.id, sizeOf(n));
    onNodesChange?.(
      fresh.map((n) => ({
        id: n.id,
        type: 'dimensions',
        dimensions: { width: n.initialWidth ?? 40, height: n.initialHeight ?? 40 },
      })) as never[],
    );
  }, [nodes, onNodesChange]);
}
