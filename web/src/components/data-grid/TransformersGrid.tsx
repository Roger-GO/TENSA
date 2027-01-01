/** The Transformers tab of the System bar (`BranchGrid`). */
import { BranchGrid } from './BranchGrid';

export function TransformersGrid({ className }: { className?: string }) {
  return <BranchGrid kind="transformer" className={className} />;
}
