import type { ReactNode } from "react";

import type { AccountSummary } from "@/shared/api/generated/model";
import { cn } from "@/shared/lib/cn";
import { formatNumber } from "@/shared/lib/format";
import { Skeleton, Tooltip } from "@/shared/ui";
import type { AccountListState } from "./useAccountListState";

interface Stat {
  key: "outreach_late" | "outreach_on_time" | "outreach_none" | "intent_high" | "never_touched" | "unresolved_domains";
  label: string;
  hint: string;
  warn?: boolean;
  isActive: (state: AccountListState) => boolean;
  apply: Partial<AccountListState>;
  clear: Partial<AccountListState>;
}

const OUTREACH_STATS: Stat[] = [
  { key: "outreach_late", label: "late", warn: true, hint: "A campaign step more than a working day past due and not done", isActive: (s) => s.outreach === "late", apply: { outreach: "late" }, clear: { outreach: "" } },
  { key: "outreach_on_time", label: "on time", hint: "In a campaign, with nothing overdue", isActive: (s) => s.outreach === "on_time", apply: { outreach: "on_time" }, clear: { outreach: "" } },
  { key: "outreach_none", label: "no campaign", hint: "Nobody here is in a campaign", isActive: (s) => s.outreach === "none", apply: { outreach: "none" }, clear: { outreach: "" } },
];

const STATS: Stat[] = [
  ...OUTREACH_STATS,
  {
    key: "intent_high",
    label: "high intent",
    hint: "Intent 1's latest score is 6 or more",
    isActive: (s) => s.agent_intent.join() === "high",
    apply: { agent_intent: ["high"] },
    clear: { agent_intent: [] },
  },
  {
    key: "never_touched",
    label: "never touched",
    hint: "Nobody has called, emailed or messaged anyone there yet",
    isActive: (s) => s.touched === "never",
    apply: { touched: "never" },
    clear: { touched: "" },
  },
  {
    key: "unresolved_domains",
    label: "no real domain",
    hint: "Still on a placeholder domain: add the real website so prospect matching works",
    isActive: (s) => s.unresolved === "true",
    apply: { unresolved: "true" },
    clear: { unresolved: "" },
  },
];

interface Props {
  summary: AccountSummary | undefined;
  state: AccountListState;
  update: (patch: Partial<AccountListState>) => void;
  /** Controls at the right end of the line: columns and sort. */
  actions?: ReactNode;
}

/** One quiet line of counts over the whole filtered list. A count shows when it has something to say, and filters to itself on click. */
export function AccountStats({ summary, state, update, actions }: Props) {
  return (
    <div data-tour="accounts-count-line" className="flex flex-wrap items-center gap-x-1 gap-y-1 border-b border-line px-4 py-1.5 text-sm md:px-6">
      {summary ? (
        <span className="mr-1 text-fg-muted tabular-nums">
          <span className="font-medium text-fg">{formatNumber(summary.total)}</span> accounts · <span className="font-medium text-fg">{formatNumber(summary.prospects)}</span> <span title="Everyone at these accounts, not only the people who answered or were reached.">people at these accounts</span>
        </span>
      ) : (
        <Skeleton className="inline-block h-4 w-40 align-middle" />
      )}
      {STATS.map((stat) => {
        const active = stat.isActive(state);
        const value = summary?.[stat.key];
        if (!active && !value) return null;
        return (
          <Tooltip key={stat.key} content={stat.hint}>
            <button
              type="button"
              aria-pressed={active}
              onClick={() => update(active ? stat.clear : stat.apply)}
              className={cn("inline-flex h-6 items-center gap-1 rounded-md px-1.5 tabular-nums transition-colors", active ? "bg-ink text-ink-fg" : "text-fg-muted hover:bg-surface-overlay hover:text-fg")}
            >
              <span aria-hidden>·</span>
              <span className={cn("font-medium", !active && (stat.warn ? "text-warning" : "text-fg"))}>{value === undefined ? "–" : formatNumber(value)}</span> {stat.label}
            </button>
          </Tooltip>
        );
      })}
      {actions ? <div className="ml-auto">{actions}</div> : null}
    </div>
  );
}
