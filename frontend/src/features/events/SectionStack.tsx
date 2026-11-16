import { useState, type ReactNode } from "react";

import { Button } from "@/shared/ui";
import { CollapsibleSection } from "./logistics/Section";

export interface StackSection {
  id: string;
  title: string;
  /** Short text such as "3 requests". */
  count?: string;
  /** Short text such as "1 of 3 decided". */
  done?: string;
  tour?: string;
  render: () => ReactNode;
}

function readCollapsed(store: string): string[] {
  try {
    const parsed: unknown = JSON.parse(window.localStorage.getItem(store) ?? "[]");
    return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}

export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/**
 * A screen of several sections: one column, a jump bar over them, each section able to fold away (and remembered).
 * Add an entry to `sections` and it gets its jump link, header, count and fold control with no other change.
 */
export function SectionStack({ label, prefix, store, tour, sections }: { label: string; prefix: string; store: string; tour?: string; sections: StackSection[] }) {
  const [collapsed, setCollapsed] = useState<string[]>(() => readCollapsed(store));
  const remember = (next: string[]) => {
    setCollapsed(next);
    try { window.localStorage.setItem(store, JSON.stringify(next)); } catch { /* private window: the fold just isn't remembered */ }
  };
  const toggle = (id: string) => remember(collapsed.includes(id) ? collapsed.filter((x) => x !== id) : [...collapsed, id]);
  const jump = (id: string) => {
    if (collapsed.includes(id)) remember(collapsed.filter((x) => x !== id));
    document.getElementById(`${prefix}-${id}`)?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  };
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <nav aria-label={label} data-tour={tour} className="z-10 -mx-1 flex flex-wrap gap-1 bg-surface/95 px-1 py-2 backdrop-blur md:sticky md:top-0">
        {sections.map((section) => <Button key={section.id} size="sm" variant="ghost" className="shrink-0" onClick={() => jump(section.id)}>{section.title}</Button>)}
      </nav>
      {sections.map((section) => (
        <CollapsibleSection key={section.id} id={section.id} idPrefix={prefix} headerTour={`${prefix}-section-header`} title={section.title} count={section.count} done={section.done} tour={section.tour} open={!collapsed.includes(section.id)} onToggle={() => toggle(section.id)}>
          {section.render()}
        </CollapsibleSection>
      ))}
    </div>
  );
}
