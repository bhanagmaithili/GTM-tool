import type { ReactNode } from "react";

import { cn } from "@/shared/lib/cn";

/** One block of the gallery: a heading, a line on when to use it, then rows of examples. */
export function Section({ id, title, description, children }: { id: string; title: string; description?: ReactNode; children: ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="scroll-mt-16 border-b border-line py-10 last:border-b-0">
      <h2 id={`${id}-title`} className="text-base font-semibold tracking-tight text-fg">
        {title}
      </h2>
      {description ? <p className="mt-1 max-w-prose text-sm text-fg-muted">{description}</p> : null}
      <div className="mt-6 flex flex-col gap-7">{children}</div>
    </section>
  );
}

/** A labelled line of examples: one component in its variants or states. */
export function Row({ label, hint, children, className }: { label: string; hint?: string; children: ReactNode; className?: string }) {
  return (
    <div className="grid gap-2.5 md:grid-cols-[9.5rem_minmax(0,1fr)] md:items-start md:gap-6">
      <div className="md:pt-1">
        <div className="text-xs font-medium text-fg">{label}</div>
        {hint ? <div className="mt-0.5 text-2xs text-fg-subtle">{hint}</div> : null}
      </div>
      <div className={cn("flex min-w-0 flex-wrap items-center gap-2", className)}>{children}</div>
    </div>
  );
}

/** A bordered stage for examples that need room: tables, cards, empty states. */
export function Stage({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("w-full min-w-0 overflow-hidden rounded-lg border border-line bg-surface", className)}>{children}</div>;
}
