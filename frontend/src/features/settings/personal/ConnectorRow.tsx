import { ChevronDown, Download, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/shared/lib/cn";
import { Button, Tag } from "@/shared/ui";
import type { Connector } from "./connections";

interface Props {
  connector: Connector;
  icon: LucideIcon;
  open: boolean;
  onToggle: () => void;
  onAction: () => void;
  children: ReactNode;
}

/** One connection: what it does, whether it's working, and the one button that fixes it; details open below. */
export function ConnectorRow({ connector: c, icon: Icon, open, onToggle, onAction, children }: Props) {
  const id = `connector-${c.key}`;
  return (
    <li data-tour={id} className="border-b border-line-subtle last:border-0">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3">
        <span className={cn("grid size-8 shrink-0 place-items-center rounded-md", c.ready ? "bg-success-soft text-success" : "bg-surface-raised text-fg-muted")}>
          <Icon aria-hidden className="size-4" />
        </span>
        <button type="button" onClick={onToggle} aria-expanded={open} aria-controls={id} className="min-w-0 flex-1 basis-48 text-left">
          <span className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium text-fg">{c.title}</span>
            <Tag color={c.tone}>{c.label}</Tag>
          </span>
          <span className="mt-0.5 block text-xs text-fg-muted">{c.does}</span>
        </button>
        <button type="button" onClick={onToggle} aria-label={open ? `Hide ${c.title} details` : `Show ${c.title} details`} className="rounded p-1 text-fg-muted hover:bg-surface-hover sm:order-3">
          <ChevronDown aria-hidden className={cn("size-4 transition-transform", open && "rotate-180")} />
        </button>
        {c.action?.kind === "download" ? (
          <Button asChild size="sm" variant="primary" className="sm:order-2 max-sm:ml-11">
            <a href={c.action.href} rel="noreferrer" aria-label={c.action.label}>
              <Download aria-hidden /> {c.action.short}
            </a>
          </Button>
        ) : c.action ? (
          // Beside the text on a wide screen; under it, lined up with the text, on a phone.
          <Button size="sm" variant={c.action.kind === "google" ? "primary" : "secondary"} onClick={onAction} className="sm:order-2 max-sm:ml-11">
            {c.action.label}
          </Button>
        ) : null}
      </div>
      {open ? (
        <div id={id} className="px-4 pb-4 pl-15">
          {children}
        </div>
      ) : null}
    </li>
  );
}
