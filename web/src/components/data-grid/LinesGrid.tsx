/** The Lines tab of the System bar (`BranchGrid`). */
import { BranchGrid } from './BranchGrid';

export function LinesGrid({ className }: { className?: string }) {
  return <BranchGrid kind="line" className={className} />;
}
