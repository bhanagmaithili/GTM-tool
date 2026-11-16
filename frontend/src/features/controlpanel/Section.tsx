import { ChevronDown } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/shared/lib/cn";

export const sectionDomId = (id: string) => `cp-${id}`;

/** A collapsible section of a motion page: title with a chevron, a count, a body that folds away. Jump chips and Collapse all drive ``open``. */
export function Section({ id, title, count, subtitle, open, onToggle, actions, children }: {
  id: string; title: string; count?: string; subtitle?: string; open: boolean; onToggle: () => void; actions?: ReactNode; children: ReactNode;
}) {
  const body = `${sectionDomId(id)}-body`;
  return (
    <section id={sectionDomId(id)} className="scroll-mt-28 rounded-lg border border-line bg-surface">
      <h2>
        <button type="button" aria-expanded={open} aria-controls={body} onClick={onToggle} className="flex min-h-11 w-full flex-wrap items-center gap-x-3 gap-y-0.5 px-4 py-2 text-left text-sm font-medium text-fg">
          <ChevronDown aria-hidden className={cn("size-4 shrink-0 text-fg-muted transition-transform", !open && "-rotate-90")} />
          <span>{title}</span>
          {count ? <span className="ml-auto text-xs font-normal text-fg-muted">{count}</span> : null}
        </button>
      </h2>
      <div id={body} hidden={!open} className="flex flex-col gap-3 border-t border-line-subtle px-4 py-3">
        {subtitle || actions ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            {subtitle ? <p className="text-xs text-fg-muted">{subtitle}</p> : <span />}
            {actions}
          </div>
        ) : null}
        {children}
      </div>
    </section>
  );
}
