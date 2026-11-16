/* eslint-disable react-refresh/only-export-components */
import { ChevronDown } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";

import { cn } from "@/shared/lib/cn";
import { formatRelative } from "@/shared/lib/format";
import { money } from "./labels";

/** "6 days ago (Nov 10, 10:00 AM UTC)": a time a person can place, with the zone it is shown in. */
export function when(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  const exact = date.toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZoneName: "short" });
  return `${formatRelative(date)} (${exact})`;
}

/** An amount in its own currency, or plain words when none was given (a bare "USD" reads like an amount). */
export function amountText(cents: number | null | undefined, currency: string): string {
  return cents == null ? "No amount" : money(cents, currency);
}

/** The options of the currency dropdown: the usual ones, and the request's own when it is none of them, so the select is never blank. */
export function currencyChoices(current: string): string[] {
  const usual = ["USD", "GBP", "INR", "EUR"];
  return current && !usual.includes(current) ? [...usual, current] : usual;
}

interface SectionProps {
  id: string;
  title: string;
  /** Short text kept in view when the section is folded, such as "3 documents". */
  count?: string;
  tour?: string;
  open: boolean;
  onToggle: () => void;
  children: ReactNode;
}

/** A section of the request page: a header with chevron, title and count that stays when the body is folded away. */
export function FoldSection({ id, title, count, tour, open, onToggle, children }: SectionProps) {
  const body = `${id}-body`;
  return (
    <section id={id} data-tour={tour} className="min-w-0 scroll-mt-14 rounded-lg border border-line bg-surface">
      <h2>
        <button type="button" aria-expanded={open} aria-controls={body} onClick={onToggle} className="flex min-h-10 w-full flex-wrap items-center gap-x-3 gap-y-0.5 px-4 py-2 text-left text-sm font-medium text-fg">
          <ChevronDown aria-hidden className={cn("size-4 shrink-0 text-fg-muted transition-transform", !open && "-rotate-90")} />
          <span>{title}</span>
          {count ? <span className="ml-auto text-xs font-normal text-fg-muted">{count}</span> : null}
        </button>
      </h2>
      <div id={body} hidden={!open} className="min-w-0 space-y-3 border-t border-line-subtle px-4 py-3 text-sm">
        {children}
      </div>
    </section>
  );
}

/** Buttons that need a reason stay solid. Pressed with an empty box they send nothing, focus the box and say why (same behaviour as the event page's approvals). */
export function useNeedsReason(id: string, text: string) {
  const [needed, setNeeded] = useState<string | null>(null);
  const box = useRef<HTMLTextAreaElement & HTMLInputElement>(null);
  const trimmed = text.trim();
  const guard = (key: string, send: () => void) => () => {
    if (!trimmed) {
      setNeeded(key);
      box.current?.focus();
      return;
    }
    send();
  };
  const hintId = (key: string) => `${id}-need-${key}`;
  const hint = (key: string) => (needed === key && !trimmed ? <p id={hintId(key)} role="alert" className="text-xs font-medium text-danger">Add a reason to use this</p> : null);
  const aria = (key: string, required: boolean) => (required ? { "aria-disabled": !trimmed, "aria-describedby": needed === key && !trimmed ? hintId(key) : undefined } : {});
  return { box, guard, hint, aria, clear: () => setNeeded(null) };
}
