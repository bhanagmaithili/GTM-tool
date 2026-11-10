import { ChevronRight } from "lucide-react";
import { useState, type ReactNode } from "react";

import { cn } from "@/shared/lib/cn";

interface Props {
  label: string;
  /** Below xl the block folds to this one line. */
  summary: string;
  tour?: string;
  /** What the section bar jumps to. */
  id?: string;
  children: ReactNode;
}

/** A quiet block in the rail: a label and what's under it, no box. Narrower than xl, one line until it's tapped. */
export function RailBlock({ label, summary, tour, id, children }: Props) {
  const [open, setOpen] = useState(false);
  return (
    <section id={id} data-tour={tour} aria-label={label} className="flex min-w-0 scroll-mt-14 flex-col gap-2">
      <h2 className="text-xs font-medium tracking-wide text-fg-subtle uppercase max-xl:hidden">{label}</h2>
      <button type="button" aria-expanded={open} onClick={() => setOpen((current) => !current)} className="flex min-w-0 items-center gap-1.5 text-left text-sm text-fg-muted xl:hidden">
        <ChevronRight aria-hidden className={cn("size-3.5 shrink-0 transition-transform", open && "rotate-90")} />
        <span className="shrink-0 font-medium text-fg">{label}</span>
        <span className="min-w-0 truncate">{summary}</span>
      </button>
      <div className={cn("min-w-0 flex-col gap-2", open ? "flex" : "hidden xl:flex")}>{children}</div>
    </section>
  );
}
