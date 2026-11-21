import { ArrowLeft } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { cn } from "@/shared/lib/cn";
import { Select } from "@/shared/ui";
import { inRailOrder, type DetailSection } from "./sections";

/** The channel detail page's frame: a prominent Back, the header, a section rail on the left and ONE section open on the right (a dropdown on a narrow screen). Light grey page, so each section's white card stands out. Knows nothing about fields. */
export function DetailShell({ backTo = "/marketing/workflows", header, actions, banner, footer, sections, initial }: { backTo?: string; header: ReactNode; actions?: ReactNode; banner?: ReactNode; footer?: ReactNode; sections: DetailSection[]; initial?: string }) {
  const ordered = inRailOrder(sections);
  const [open, setOpen] = useState(initial ?? ordered[0]?.id ?? "");
  useEffect(() => { if (initial) setOpen(initial); }, [initial]); // a link elsewhere on the page (the Summary's lists) can open a section
  useEffect(() => { if (!ordered.some((s) => s.id === open) && ordered[0]) setOpen(ordered[0].id); }, [ordered, open]);
  const current = ordered.find((s) => s.id === open) ?? ordered[0];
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
        <div className="md:hidden">
          <Select aria-label="Section" value={current?.id ?? ""} onChange={(e) => setOpen(e.target.value)}>{ordered.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}</Select>
        </div>
        <nav aria-label="Sections" className="hidden w-56 shrink-0 md:block">
          <ul className="sticky top-4 flex flex-col gap-0.5 rounded-lg border border-line-subtle bg-surface p-1.5">
            {ordered.map((s) => (
              <li key={s.id}>
                <button type="button" aria-current={s.id === current?.id ? "page" : undefined} onClick={() => setOpen(s.id)} className={cn("w-full rounded-md px-2.5 py-1.5 text-left text-sm break-words focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none", s.id === current?.id ? "bg-surface-overlay font-medium text-fg" : "text-fg-muted hover:bg-surface-hover hover:text-fg")}>{s.label}</button>
              </li>
            ))}
          </ul>
        </nav>
        <div className="flex min-w-0 max-w-[1280px] flex-1 flex-col gap-3">
          {banner}
          {current?.node}
        </div>
      </div>
      {footer ? <div className="sticky bottom-0 z-10 flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-line bg-surface px-4 py-3 md:px-6">{footer}</div> : null}
    </div>
  );
}
