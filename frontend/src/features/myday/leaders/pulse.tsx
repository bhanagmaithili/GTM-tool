import type { ReactNode } from "react";
import { Link } from "react-router-dom";

/** One block of a leader's home: a title, where its numbers come from, and the page with the rest. */
export function PulseSection({ title, meta, to, more, children }: { title: string; meta?: string; to: string; more: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="flex flex-col gap-2.5">
      <h2 className="flex flex-wrap items-baseline gap-x-2 text-sm font-semibold text-fg">
        {title}
        {meta ? <span className="text-xs font-normal text-fg-muted">{meta}</span> : null}
        <Link to={to} className="ml-auto text-xs font-normal text-accent hover:underline">
          {more}
        </Link>
      </h2>
      {children}
    </section>
  );
}
