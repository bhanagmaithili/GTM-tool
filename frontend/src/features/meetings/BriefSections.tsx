import type { ReactNode } from "react";

import { cn } from "@/shared/lib/cn";
import { bodyLines, type Section } from "./briefText";

/** A section body: bullets stay bullets, other lines are paragraphs. */
export function Prose({ text, className }: { text: string; className?: string }) {
  const lines = bodyLines(text);
  const bullets = lines.filter((line) => line.bullet);
  return (
    <div className={cn("flex flex-col gap-1.5 text-sm leading-relaxed text-fg", className)}>
      {lines
        .filter((line) => !line.bullet)
        .map((line, index) => (
          <p key={`p${index}`}>{line.text}</p>
        ))}
      {bullets.length ? (
        <ul className="ml-4 list-disc space-y-1 marker:text-fg-subtle">
          {bullets.map((line, index) => (
            <li key={`b${index}`}>{line.text}</li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

/** Titled cards in a grid, one per section. */
export function SectionCards({ sections, columns = 2 }: { sections: Section[]; columns?: 1 | 2 }) {
  return (
    <div className={cn("grid gap-2.5", columns === 2 && "md:grid-cols-2")}>
      {sections.map((section, index) => (
        <article key={`${section.title}-${index}`} className="rounded-lg border border-line bg-surface p-3">
          <h4 className="mb-1.5 text-xs font-semibold tracking-wide text-fg-muted uppercase">{section.title}</h4>
          <Prose text={section.body} />
        </article>
      ))}
    </div>
  );
}

/** A titled block on the meeting page, with an optional action on the right. */
export function Block({ title, action, children, hint }: { title: string; action?: ReactNode; children: ReactNode; hint?: string }) {
  return (
    <section className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold text-fg">{title}</h3>
        {hint ? <span className="text-xs text-fg-subtle">{hint}</span> : null}
        {action ? <div className="ml-auto flex items-center gap-1.5">{action}</div> : null}
      </div>
      {children}
    </section>
  );
}
