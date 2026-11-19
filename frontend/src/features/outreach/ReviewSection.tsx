import type { ReactNode } from "react";

import { formatNumber } from "@/shared/lib/format";
import { NAV_TARGET, Tag } from "@/shared/ui";

/**
 * One list on Review & send: its title and count, then the list. ``shown`` is the count to show when a filter has narrowed it (``count`` still says there is something here),
 * ``controls`` sit after the title, ``end`` at the far right.
 */
export function Section({ id, title, count, shown, hint, tour, action, controls, end, children }: { id: string; title: string; count: number; shown?: number; hint?: string; tour?: string; action?: ReactNode; controls?: ReactNode; end?: ReactNode; children: ReactNode }) {
  if (!count) return null;
  return (
    <section id={id} aria-label={title} className={`flex flex-col gap-2 ${NAV_TARGET}`} data-tour={tour}>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="flex flex-wrap items-center gap-2 text-sm font-semibold text-fg">
          {title} <Tag className="tabular-nums">{formatNumber(shown ?? count)}</Tag>
          {hint ? <span className="text-xs font-normal text-fg-muted">{hint}</span> : null}
          {action}
        </h2>
        {controls}{end ? <span className="ml-auto">{end}</span> : null}
      </div>
      <ul className="divide-y divide-line-subtle rounded-lg border border-line">{children}</ul>
    </section>
  );
}
