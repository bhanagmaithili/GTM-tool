import { ChevronDown, ChevronRight } from "lucide-react";
import { useState, type ReactNode } from "react";

import { Card, Tag } from "@/shared/ui";
import { cn } from "@/shared/lib/cn";

/** Past this many rows a card starts closed, so a long list doesn't push the table out of reach (Annie, 5 Nov 2026). Opening it is remembered. */
export const OPEN_UP_TO = 5;

function remembered(key: string): boolean | null {
  try {
    const value = window.localStorage.getItem(key);
    return value === null ? null : value === "open";
  } catch {
    return null;
  }
}

/** A backlog card whose heading opens and closes it. The count stays on the heading when it is closed. */
export function CollapsibleCard({ title, icon, count, storageKey, className, children }: { title: string; icon: ReactNode; count: number; storageKey: string; className?: string; children: ReactNode }) {
  const [open, setOpen] = useState(() => remembered(storageKey) ?? count <= OPEN_UP_TO);
  const toggle = () => {
    setOpen(!open);
    try {
      window.localStorage.setItem(storageKey, open ? "closed" : "open");
    } catch {
      /* Private window: it still opens and closes. */
    }
  };
  const Chevron = open ? ChevronDown : ChevronRight;
  return (
    <Card className={cn("mx-4 mt-3 md:mx-6", className)}>
      <h2 className={cn("text-sm font-medium text-fg", open && "border-b border-line-subtle")}>
        <button type="button" aria-expanded={open} onClick={toggle} className="flex w-full items-center gap-2 px-4 py-2.5 text-left hover:bg-surface-hover">
          <Chevron aria-hidden className="size-4 shrink-0 text-fg-muted" />
          {icon} {title} <Tag className="tabular-nums">{count}</Tag>
        </button>
      </h2>
      {open ? children : null}
    </Card>
  );
}
