import type { ReactNode } from "react";

export function OverviewSection({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section>
      <div className="mb-1.5 flex items-baseline justify-between gap-2">
        <h3 className="text-xs font-medium text-fg-muted">{title}</h3>
        {action}
      </div>
      {children}
    </section>
  );
}
