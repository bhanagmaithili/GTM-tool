import type { ReactNode } from "react";

/** The card one section sits in: white on the grey page, hairline border, text wraps, a long body scrolls inside the card, never the page sideways. */
export function SectionFrame({ title, note, muted, children }: { title: string; note?: ReactNode; muted?: boolean; children: ReactNode }) {
  return (
    <section aria-label={title} className={"flex min-w-0 flex-col gap-3 rounded-lg border border-line-subtle bg-surface p-4 break-words " + (muted ? "text-fg-muted" : "")}>
      <h2 className="text-sm font-semibold text-fg">{title}</h2>
      {note ? <p className="text-xs text-fg-muted">{note}</p> : null}
      <div className="flex min-w-0 flex-col gap-3 overflow-x-auto">{children}</div>
    </section>
  );
}
