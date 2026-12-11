import type { ReactNode } from "react";

// SplitPane (docs/03 §12): two-column workbench layout — primary list/table on
// the left, provenance or detail inspector on the right without modal sprawl.

export interface SplitPaneProps {
  left: ReactNode;
  right?: ReactNode;
  className?: string;
}

export function SplitPane({ left, right, className = "" }: SplitPaneProps) {
  return (
    <div className={`grid grid-cols-1 gap-4 lg:grid-cols-12 ${className}`}>
      <div className={right ? "lg:col-span-7 xl:col-span-8 min-w-0" : "lg:col-span-12 min-w-0"}>
        {left}
      </div>
      {right ? (
        <aside className="lg:col-span-5 xl:col-span-4 min-w-0 rounded-md border border-line bg-surface p-4">
          {right}
        </aside>
      ) : null}
    </div>
  );
}
