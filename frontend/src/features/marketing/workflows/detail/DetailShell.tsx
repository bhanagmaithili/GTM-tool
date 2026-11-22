import { ArrowLeft } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { cn } from "@/shared/lib/cn";
import { Select } from "@/shared/ui";
import { inRailOrder, type DetailSection } from "./sections";
import { domIdOf, useSectionSpy } from "./useSectionSpy";

/** The channel detail page's frame: a prominent Back, the header, and every section stacked on one free-scrolling page in rail order. The rail on the left follows the scroll (the section in view is highlighted) and a click jumps to a section; on a narrow screen the rail is a compact dropdown that does the same. Light grey page, so each section's white card stands out. Knows nothing about fields. */
export function DetailShell({ backTo = "/marketing/workflows", header, actions, banner, footer, sections, initial }: { backTo?: string; header: ReactNode; actions?: ReactNode; banner?: ReactNode; footer?: ReactNode; sections: DetailSection[]; initial?: string }) {
  const ordered = inRailOrder(sections);
  const { active, jump } = useSectionSpy(ordered.map((s) => s.id), initial);
  return (
    <div className="flex min-h-full flex-col bg-surface-raised font-ui text-sm text-fg">
      <div className="flex flex-col gap-3 border-b border-line bg-surface px-4 py-3 md:px-6">
        <Link to={backTo} className="inline-flex w-fit items-center gap-2 rounded-md border-2 border-accent px-3.5 py-1.5 text-sm font-semibold text-accent hover:bg-surface-overlay focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"><ArrowLeft className="size-4" /> Back to Channels</Link>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0 flex-1">{header}</div>
          {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
        </div>
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-4 p-4 md:flex-row md:p-6">
        <div className="sticky top-0 z-10 -mx-4 bg-surface-raised px-4 py-2 md:hidden">
          <Select aria-label="Section" value={active} onChange={(e) => jump(e.target.value)}>{ordered.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}</Select>
        </div>
        <nav aria-label="Sections" className="hidden w-56 shrink-0 md:block">
          <ul className="sticky top-4 flex flex-col gap-0.5 rounded-lg border border-line-subtle bg-surface p-1.5">
            {ordered.map((s) => (
              <li key={s.id}>
                <button type="button" aria-current={s.id === active ? "true" : undefined} onClick={() => jump(s.id)} className={cn("w-full rounded-md px-2.5 py-1.5 text-left text-sm break-words focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none", s.id === active ? "bg-surface-overlay font-medium text-fg" : "text-fg-muted hover:bg-surface-hover hover:text-fg")}>{s.label}</button>
              </li>
            ))}
          </ul>
        </nav>
        <div className="flex min-w-0 max-w-[1280px] flex-1 flex-col gap-4 pb-24">
          {banner}
          {ordered.map((sec) => <section key={sec.id} id={domIdOf(sec.id)} data-section={sec.id} className="scroll-mt-16 md:scroll-mt-4">{sec.node}</section>)}
        </div>
      </div>
      {footer ? <div className="sticky bottom-0 z-10 flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-line bg-surface px-4 py-3 md:px-6">{footer}</div> : null}
    </div>
  );
}
