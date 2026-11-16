import { ChevronDown } from "lucide-react";
import { createContext, useContext, type ReactNode } from "react";

import { cn } from "@/shared/lib/cn";
import { Card, CardBody, CardHeader } from "@/shared/ui";
import { optionsWith } from "./shared";

/** True inside a collapsible section: the section header already carries the title, so a panel draws only its body. */
const InSection = createContext(false);

/** The options of a status dropdown, with the current value always present (see optionsWith). */
export function StatusOptions({ value, map }: { value: string | null | undefined; map: Record<string, string> }) {
  return <>{optionsWith(value, map).map((o) => <option key={o.value} value={o.value} disabled={o.disabled}>{o.label}</option>)}</>;
}

/** A logistics panel: a card with its own title on its own, or just the body (and a small summary line) inside a section. */
export function Panel({ title, summary, tour, bodyClass, children }: { title: string; summary?: ReactNode; tour?: string; bodyClass?: string; children: ReactNode }) {
  if (useContext(InSection)) {
    return (
      <div className={cn("flex flex-col gap-2", bodyClass)}>
        {summary ? <p className="text-xs text-fg-muted">{summary}</p> : null}
        {children}
      </div>
    );
  }
  return (
    <Card data-tour={tour}>
      <CardHeader title={title} actions={summary ? <span className="text-xs text-fg-muted">{summary}</span> : undefined} />
      <CardBody className={cn("flex flex-col gap-2", bodyClass)}>{children}</CardBody>
    </Card>
  );
}

export interface SectionProps {
  id: string;
  title: string;
  /** How many it holds, and (for sections with a done notion) how many are done, as short text such as "3 items" and "1 of 3 decided". */
  count?: string;
  done?: string;
  tour?: string;
  /** Start of the element ids ("logistics" by default); the Overview uses its own so the two never clash. */
  prefix?: string;
  /** The tour target on the header button. */
  headerTour?: string;
  open: boolean;
  onToggle: () => void;
  children: ReactNode;
}

/** A section of the Logistics tab: a header with a chevron, title, count and done count, over a body that can be folded away. */
export function CollapsibleSection({ id, title, count, done, tour, prefix = "logistics", headerTour = "logistics-section-header", open, onToggle, children }: SectionProps) {
  const body = `${prefix}-${id}-body`;
  return (
    <section id={`${prefix}-${id}`} data-tour={tour} className="scroll-mt-16 rounded-lg border border-line bg-surface">
      <h2>
        <button type="button" aria-expanded={open} aria-controls={body} data-tour={headerTour} onClick={onToggle} className="flex min-h-10 w-full flex-wrap items-center gap-x-3 gap-y-0.5 px-4 py-2 text-left text-sm font-medium text-fg">
          <ChevronDown aria-hidden className={cn("size-4 shrink-0 text-fg-muted transition-transform", !open && "-rotate-90")} />
          <span>{title}</span>
          <span className="ml-auto flex flex-wrap gap-x-3 text-xs font-normal text-fg-muted">
            {count ? <span>{count}</span> : null}
            {done ? <span>{done}</span> : null}
          </span>
        </button>
      </h2>
      <div id={body} hidden={!open} className="border-t border-line-subtle px-4 py-3">
        <InSection.Provider value>{children}</InSection.Provider>
      </div>
    </section>
  );
}
